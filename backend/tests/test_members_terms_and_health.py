"""Letting someone into part of a business, special terms for one client, notices that name their record, and knowing
when our own engine is unwell."""

from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import text, update

from projectx.kernel.errors import QuotaExceeded
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine import platform_health as health
from projectx.spine.billing.plans import entitlements, remaining, require_feature
from projectx.spine.decisions.models import Decision
from projectx.spine.identity.models import User
from projectx.spine.ledger.models import LedgerHead
from projectx.spine.ledger.service import verify_chain
from projectx.spine.notifications.service import notify, subject_of
from projectx.spine.policy.actions import all_actions
from projectx.spine.tenancy import areas
from projectx.spine.tenancy.models import Business, Membership
from tests.conftest import sign_up


def b(business: dict[str, Any], path: str = "") -> str:
    return f"/api/v1/b/{business['id']}{path}"


async def _join(services: Services, client: httpx.AsyncClient, business: dict[str, Any], **member: Any) -> Any:
    person = await sign_up(client)
    async with services.db.session() as s:
        s.add(Membership(user_id=uuid.UUID(person.user["id"]), business_id=uuid.UUID(business["id"]), **member))
    return person


@pytest.fixture
async def another_client(app: Any) -> Any:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


# ---------------------------------------------------------------- part of a business


def test_every_address_of_a_business_has_a_decision(app: Any) -> None:
    firsts = {
        path.partition("/b/{business_id}")[2].strip("/").split("/", 1)[0]
        for path in app.openapi()["paths"]
        if "/b/{business_id}" in path
    }
    known = set(areas.OF_ADDRESS) | areas.SHARED | areas.WHOLE
    assert sorted(firsts - known) == [], "add each to spine/tenancy/areas.py"
    assert not set(areas.OF_ADDRESS) & areas.WHOLE and not areas.SHARED & areas.WHOLE


def test_every_action_belongs_to_a_department_or_to_the_whole_business() -> None:
    for action in all_actions():
        assert areas.of_action(action.key) in {None, *areas.AREAS}, action.key


async def test_what_people_are_paid_is_for_the_owner_and_admins(
    services: Services, founder: Any, business: dict[str, Any], another_client: Any
) -> None:
    editor = await _join(services, another_client, business, role="editor")
    assert "monthly_payroll_minor" in (await founder.get(b(business, "/cockpit"))).json()["numbers"]
    theirs = (await editor.get(b(business, "/cockpit"))).json()["numbers"]
    assert "monthly_payroll_minor" not in theirs and "headcount" in theirs

    async with services.db.tenant(uuid.UUID(business["id"])) as session:
        d = Decision(
            business_id=uuid.UUID(business["id"]),
            action_type="people.approve_payroll",
            kind="approval",
            level=1,
            title="Approve 2026-12 payroll for 2 people",
            summary="INR 90,000 to pay out.",
            payload={},
            requested_by="test",
        )
        session.add(d)
        await session.flush()
        did = str(d.id)
    admin = await _join(services, httpx.AsyncClient(transport=another_client._transport, base_url="http://test"),
                        business, role="admin")  # fmt: skip
    for who, sees in ((founder, True), (admin, True), (editor, False)):
        shown = [x["id"] for x in (await who.get(b(business, "/decisions?status=pending"))).json()["items"]]
        assert (did in shown) is sees
        assert (await who.get(b(business, f"/decisions/{did}"))).status_code == (200 if sees else 404)
    assert (await editor.post(b(business, f"/decisions/{did}/approve"), json={})).status_code == 404
    counts = [(await w.get(b(business, "/decisions/count"))).json()["pending"] for w in (founder, editor)]
    assert counts[0] == counts[1] + 1


async def test_a_limited_member_sees_only_their_part(
    services: Services, founder: Any, business: dict[str, Any], another_client: httpx.AsyncClient
) -> None:
    bid = uuid.UUID(business["id"])
    accountant = await _join(services, another_client, business, role="editor", areas=["finance"])
    assert (await accountant.get(b(business, "/finance/invoices"))).status_code == 200
    for closed in ("/people/employees", "/gtm/contacts", "/ledger", "/members", "/export", "/twin/deadlines"):
        answer = await accountant.get(b(business, closed))
        assert answer.status_code == 403 and answer.json()["code"] == "area_closed", closed
    me = (await accountant.get("/api/v1/auth/me")).json()
    assert me["businesses"][0]["areas"] == ["finance"]

    money = next(a.key for a in all_actions() if a.module == "finance")
    other = next(a.key for a in all_actions() if a.module == "gtm")
    async with services.db.tenant(bid) as s:
        for key in (money, other):
            s.add(
                Decision(business_id=bid, action_type=key, kind="approval", status="pending", level=1, title=key,
                         summary="", payload={}, requested_by="test", expires_at=utcnow() + timedelta(days=1))
            )  # fmt: skip
        await notify(s, bid, kind="finance.note", title="About money")
        await notify(s, bid, kind="people.hiring", title="About hiring")
        await notify(s, bid, kind="people.hiring", title="For you", user_id=uuid.UUID(accountant.user["id"]))
    seen = (await accountant.get(b(business, "/decisions?status=pending"))).json()["items"]
    assert [d["action_type"] for d in seen] == [money]
    everything = (await founder.get(b(business, "/decisions?status=pending"))).json()["items"]
    hidden = next(d for d in everything if d["action_type"] == other)
    assert (await accountant.get(b(business, f"/decisions/{hidden['id']}"))).status_code == 404
    answer = await accountant.post(b(business, f"/decisions/{hidden['id']}/approve"), json={})
    assert answer.status_code == 404  # they can't say yes to what they can't see
    notices = (await accountant.get(b(business, "/notifications"))).json()
    titles = {n["title"] for n in notices["items"]}
    assert {"About money", "For you"} <= titles and "About hiring" not in titles
    home = (await accountant.get(b(business, "/cockpit"))).json()
    assert home["three_numbers"] is None and home["areas"] == ["finance"] and home["decisions"]["count"] == 1
    assert {i["module"] for i in home["briefing"]} <= {"finance"}


async def test_the_owner_opens_and_closes_parts(
    services: Services, founder: Any, business: dict[str, Any], another_client: httpx.AsyncClient
) -> None:
    person = await _join(services, another_client, business, role="editor", areas=None)
    member = b(business, f"/members/{person.user['id']}")
    assert (await person.get(b(business, "/gtm/contacts"))).status_code == 200  # as before: everything
    changed = await founder.patch(member, json={"areas": ["people", "legal"]})
    assert changed.status_code == 200 and changed.json() == {
        "user_id": person.user["id"],
        "role": "editor",
        "areas": ["people", "legal"],
    }
    assert (await person.get(b(business, "/finance/invoices"))).status_code == 403
    assert (await person.get(b(business, "/legal/contracts"))).status_code == 200
    assert (await founder.patch(member, json={"areas": ["kitchen"]})).status_code == 422
    assert (await person.get(b(business, "/people/employees"))).status_code == 403  # pay and staff need an admin
    assert (await founder.patch(member, json={"role": "admin"})).status_code == 200  # who runs hiring, and only that
    assert (await person.get(b(business, "/people/employees"))).status_code == 200
    assert (await person.get(b(business, "/finance/invoices"))).status_code == 403
    renamed = await person.patch(b(business), json={"name": "Mine now"})
    assert renamed.status_code == 403 and renamed.json()["code"] == "area_closed"
    assert (await founder.patch(member, json={"areas": []})).json()["areas"] is None
    assert (await person.get(b(business, "/finance/invoices"))).status_code == 200
    listed = (await founder.get(b(business, "/members"))).json()
    assert {m["user_id"]: m["areas"] for m in listed}[person.user["id"]] is None
    assert {"key": "finance", "title": "Money and books"} in (await founder.get("/api/v1/member-areas")).json()


async def test_an_invitation_can_be_for_part_of_the_business(
    services: Services, founder: Any, business: dict[str, Any], another_client: httpx.AsyncClient
) -> None:
    email = f"book-{uuid.uuid4().hex[:6]}@example.com"
    sent = await founder.post(
        b(business, "/members/invite"), json={"email": email, "role": "editor", "areas": ["finance"]}
    )
    assert sent.status_code == 202
    async with services.db.session() as s:
        payload = await s.scalar(
            text("SELECT payload FROM jobs WHERE kind = 'spine.send_email' AND payload->>'to' = :e"), {"e": email}
        )
    token = re.search(r"token=([\w-]+)", payload["text"])
    assert token is not None
    person = await sign_up(another_client)
    assert (await person.post("/api/v1/auth/invites/accept", json={"token": token[1]})).status_code == 200
    assert (await person.get(b(business, "/finance/invoices"))).status_code == 200
    assert (await person.get(b(business, "/gtm/contacts"))).status_code == 403


# ---------------------------------------------------------------- special terms


async def test_one_client_can_have_terms_of_their_own(
    services: Services, business: dict[str, Any], founder: Any
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        row = await s.get_one(Business, bid)
        row.plan = "free"
        with pytest.raises(QuotaExceeded):
            require_feature(row, "ads")
        assert entitlements(row).limits["seats"] == 1
        row.terms = {"price_usd_month": 79, "limits": {"seats": 40}, "features": ["ads"]}
        require_feature(row, "ads")
        assert entitlements(row).price_usd_month == 79 and entitlements(row).limits["contacts"] == 250
        assert (await remaining(s, row, "seats")) == 39
    # The founder can't write their own terms.
    await founder.patch(
        b(business), json={"settings": {"terms": {"price_usd_month": 0}}, "terms": {"price_usd_month": 0}}
    )
    async with services.db.tenant(bid) as s:
        assert entitlements(await s.get_one(Business, bid)).price_usd_month == 79


# ---------------------------------------------------------------- notices


async def test_a_notice_names_the_record_it_is_about(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    rid = uuid.uuid4()
    assert subject_of(f"/gtm/contacts/{rid}") == ("contact", rid)
    assert subject_of(f"/inbox?item={rid}") == ("inbox_item", rid)
    assert subject_of("/channels") is None and subject_of(f"/somewhere/{rid}") is None and subject_of(None) is None
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        await notify(s, uuid.UUID(business["id"]), kind="x", title="A", link=f"/decisions/{rid}")
        await notify(s, uuid.UUID(business["id"]), kind="x", title="B", link="/work", subject=("invoice", rid))
    items = {n["title"]: n["subject"] for n in (await founder.get(b(business, "/notifications"))).json()["items"]}
    assert items["A"] == {"kind": "decision", "id": str(rid)} and items["B"] == {"kind": "invoice", "id": str(rid)}


# ---------------------------------------------------------------- the permanent record


async def test_the_record_is_checked_from_where_it_was_left(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    full = (await founder.get(b(business, "/ledger/verify?everything=true"))).json()
    assert full["ok"] and full["checked"] == full["head_seq"] > 1 and full["from_seq"] == 1
    again = (await founder.get(b(business, "/ledger/verify"))).json()
    assert again["ok"] and again["checked"] == 0 and again["from_seq"] == full["head_seq"] + 1
    async with services.db.tenant(bid) as s:  # the mark no longer fits the event it stands on
        await s.execute(update(LedgerHead).where(LedgerHead.business_id == bid).values(checked_hash=b"x" * 32))
    async with services.db.tenant(bid) as s:
        report = await verify_chain(s, bid, from_start=False)
    assert not report.ok and report.first_broken_seq == full["head_seq"]
    await health.record_chain(services, bid, report.problem)
    found = {c.key: c for c in await health.checks(services)}
    assert found["records"].state == "bad"
    await health.record_chain(services, bid, None)
    assert {c.key: c.state for c in await health.checks(services)}["records"] == "good"


# ---------------------------------------------------------------- our own engine


async def test_staff_hear_when_something_of_ours_breaks(
    services: Services, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = utcnow()
    await health.heartbeat(services, now)
    async with services.db.session() as s:
        await s.execute(text("DELETE FROM jobs WHERE status = 'queued' AND run_at < now() - interval '9 minutes'"))
        await s.execute(text("DELETE FROM platform_cursors WHERE name = 'platform-health'"))
    assert {c.key: c.state for c in await health.checks(services)}["scheduler"] == "good"
    assert (await client.get("/healthz/deep")).status_code == 200
    monkeypatch.setattr(services.settings, "ops_email", "ops@example.com")
    job = uuid.uuid4()
    async with services.db.session() as s:
        await s.execute(
            text(
                "INSERT INTO jobs (id, kind, status, run_at) "
                "VALUES (:i, 'test.stuck', 'queued', now() - interval '1 hour')"
            ),
            {"i": job},
        )

    async def mails() -> list[str]:
        async with services.db.session() as s:
            rows = await s.scalars(
                text(
                    "SELECT payload->>'subject' FROM jobs WHERE payload->>'to' = 'ops@example.com' ORDER BY created_at"
                )
            )
            return list(rows)

    assert (await client.get("/healthz/deep")).json() == {"status": "bad"}
    await health.watch(services, utcnow())
    assert await mails() == []  # once may be a hiccup
    await health.watch(services, utcnow())
    await health.watch(services, utcnow())
    assert await mails() == ["Broken: Work waiting to be done"]  # said once, not every five minutes
    async with services.db.session() as s:
        await s.execute(text("DELETE FROM jobs WHERE id = :i"), {"i": job})
    await health.watch(services, utcnow())
    assert (await mails())[-1] == "Working again: Work waiting to be done"


async def test_only_staff_see_the_health_page(services: Services, founder: Any) -> None:
    assert (await founder.get("/api/v1/platform/health")).status_code == 403
    async with services.db.session() as s:
        await s.execute(update(User).where(User.id == uuid.UUID(founder.user["id"])).values(is_staff=True))
    page = (await founder.get("/api/v1/platform/health")).json()
    assert page["state"] in {"good", "warning", "bad"} and {c["key"] for c in page["checks"]} >= {"scheduler", "ending"}


def test_versions_that_end_are_announced_in_time(services: Services) -> None:
    settings = services.settings.model_copy(
        update={"linkedin_api_version": "202611", "google_ads_api_version": "v25", "secret_key": SecretStr("x" * 32)}
    )
    assert dict(health.ends(settings))["LinkedIn version 202611"] == date(2027, 11, 1)
    assert health._ending(settings, date(2026, 12, 26)).state == "good"
    assert health._ending(settings, date(2027, 6, 1)).state == "warning"
    assert health._ending(settings, date(2027, 7, 25)).state == "bad"
