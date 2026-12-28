"""The desk's screens for our own people: the businesses each person looks after (who sees what, and what is never
shown), the training sets a model is registered against, price tests that start from today's real price, what a
partner's skill may see and do before it is approved, and a Company Zero that has to be a real business."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, select, update

from projectx.kernel.time import utcnow
from projectx.modules.compliance.service import ComplianceItem
from projectx.modules.ops.models import Project, Ticket
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.billing import pricing_test as pt
from projectx.spine.billing.models import Subscription
from projectx.spine.gateway import own_models
from projectx.spine.stages import PlatformFact
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business
from tests.test_blueprint_gaps import b, other_user
from tests.test_human_help import _operator, _staff, _top_up
from tests.test_marketplace import _manifest

CLIENTS = "/api/v1/bench/clients"


async def _assign(staff: Any, business: dict[str, Any], op: Any, role: str = "primary") -> None:
    res = await staff.put(
        "/api/v1/bench/assignments", json={"business_id": business["id"], "operator_id": op.operator_id, "role": role}
    )
    assert res.status_code == 200, res.text


async def test_an_operator_sees_only_the_businesses_they_look_after(
    services: Services, app: Any, founder: Any, business: dict[str, Any], settings: Settings
) -> None:
    staff = await _staff(app, services)
    asha, dev, away = [await _operator(app, services, staff, n) for n in ("Asha", "Dev", "Noor")]
    other = await new_business(founder, name="Quiet Harbour Prints")
    await _assign(staff, business, asha)
    await _assign(staff, business, dev, "backup")
    await _assign(staff, other, away)

    mine = (await asha.get(CLIENTS)).json()
    assert [i["business_id"] for i in mine["items"]] == [business["id"]] and mine["staff"] is False
    row = mine["items"][0]
    assert row["my_role"] == "primary" and row["backup"] == {"name": "Dev", "away": False}  # no ids for operators
    assert (await dev.get(CLIENTS)).json()["items"][0]["my_role"] == "backup"

    # one that isn't theirs isn't there, whoever asks; a client's own login is not a desk login
    assert (await asha.get(f"{CLIENTS}/{business['id']}")).status_code == 200
    assert (await asha.get(f"{CLIENTS}/{other['id']}")).status_code == 404
    assert (await asha.get(f"{CLIENTS}/{uuid.uuid4()}")).status_code == 404
    assert (await founder.get(f"{CLIENTS}/{business['id']}")).status_code == 404
    assert (await founder.get(CLIENTS)).status_code == 403
    assert (
        await httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test").get(CLIENTS)
    ).status_code == 401

    # an operator who is away sees nothing until they are back
    res = await staff.put(
        "/api/v1/bench/operators", json={"user_id": away.user["id"], "display_name": "Noor", "status": "paused"}
    )
    assert res.status_code == 200
    assert (await away.get(CLIENTS)).status_code == 403
    assert (await away.get(f"{CLIENTS}/{other['id']}")).status_code == 404

    # staff see every business, who is on it by id, and can page, search and narrow
    first = (await staff.get(f"{CLIENTS}?limit=1")).json()
    assert len(first["items"]) == 1 and first["next_cursor"]
    seen, cursor = {first["items"][0]["business_id"]}, first["next_cursor"]
    while cursor:
        page = (await staff.get(f"{CLIENTS}?limit=200&cursor={cursor}")).json()
        assert not seen & {i["business_id"] for i in page["items"]}
        seen |= {i["business_id"] for i in page["items"]}
        cursor = page["next_cursor"]
    assert {business["id"], other["id"]} <= seen
    found = (await staff.get(f"{CLIENTS}?search=quiet harb")).json()["items"]
    assert [i["business_id"] for i in found] == [other["id"]]
    assert found[0]["primary"] == {"name": "Noor", "away": True, "operator_id": away.operator_id}
    assert (await staff.get(f"{CLIENTS}?search=%25")).json()["items"] == []  # a typed % is a character, not "any"
    nobody = await new_business(founder, name="New Arrival")
    unlooked = {i["business_id"] for i in (await staff.get(f"{CLIENTS}?show=nobody")).json()["items"]}
    assert nobody["id"] in unlooked and business["id"] not in unlooked
    assert (await staff.get(f"{CLIENTS}?show=rich")).status_code == 422

    # a closed business leaves everyone's round
    async with services.db.session() as s:
        await s.execute(update(Business).where(Business.id == uuid.UUID(business["id"])).values(status="deleted"))
    assert (await asha.get(CLIENTS)).json()["items"] == []
    assert (await asha.get(f"{CLIENTS}/{business['id']}")).status_code == 404
    assert (await staff.get(f"{CLIENTS}/{business['id']}")).status_code == 404


@pytest.mark.usefixtures("pays_per_check")
async def test_one_business_at_a_glance_holds_kinds_counts_and_days_and_no_words(
    services: Services, app: Any, founder: Any, business: dict[str, Any], settings: Settings
) -> None:
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)
    await _assign(staff, business, asha)
    bid = uuid.UUID(business["id"])
    empty = (await asha.get(f"{CLIENTS}/{bid}")).json()
    assert empty["waiting"] == [] and empty["dates"] == [] and empty["wallet"] == {"state": "empty"}

    await _top_up(services, settings, bid)
    for to, title in (("projectx", "Ring Priya Secretname"), ("projectx", "Post it to Priya"), ("me", "Pay Priya")):
        res = await founder.post(b(business, "/help"), json={"title": title, "details": "Priya, 98765", "to": to})
        assert res.status_code == 201, res.text
    now = utcnow()
    async with services.db.tenant(bid) as s:
        s.add(Ticket(business_id=bid, subject="Priya Secretname", body="x", sla_due_at=now - timedelta(hours=2)))
        s.add(
            Project(
                business_id=bid,
                name="Priya Secretname's kitchen",
                currency="USD",
                started_on=now.date(),
                due_on=now.date() + timedelta(days=9),
            )
        )
        s.add(
            ComplianceItem(
                business_id=bid,
                rule_key="r",
                title="Return",
                area="tax",
                kind="filing",
                period="p",
                due_date=now.date() + timedelta(days=3),
                status="due",
            )
        )
    listed = (await asha.get(f"{CLIENTS}?show=waiting")).json()["items"]
    assert [(i["waiting"], i["in_hand"]) for i in listed] == [(2, 0)]
    queue = (await asha.get("/api/v1/bench/queue")).json()["items"]
    item = next(i for i in queue if i["business_id"] == str(bid))  # the queue is every business's, not only this one's
    assert (await asha.post(f"/api/v1/bench/items/{bid}/{item['item_id']}/claim")).status_code == 200
    done = await asha.post(f"/api/v1/bench/items/{bid}/{item['item_id']}/done", json={"note": "Rang her"})
    assert done.status_code == 200, done.text

    seen = await asha.get(f"{CLIENTS}/{bid}")
    one = seen.json()
    assert {(w["for"], w["kind"], w["count"]) for w in one["waiting"]} == {
        ("projectx", "ask", 1),
        ("founder", "ask", 1),
    }
    assert one["done_lately"] == [{"by": "projectx", "kind": "ask", "work": None, "count": 1}]
    assert [(d["kind"], d["late"]) for d in one["dates"]] == [("reply", True), ("filing", False), ("project", False)]
    assert one["dates_total"] == 3 and one["last_activity_at"]
    # never the words, never the money: not even what the prepaid wallet holds
    assert "Priya" not in seen.text and "98765" not in seen.text and "Return" not in seen.text
    assert one["wallet"] == {"state": "enough"} and "minor" not in seen.text and "operator_id" not in seen.text

    # staff see the wallet, and change it only with a reason
    adjust = f"/api/v1/bench/wallets/{bid}/adjust"
    assert (await asha.post(adjust, json={"amount_minor": 500, "note": "A gift"})).status_code == 403
    assert (await staff.post(adjust, json={"amount_minor": 500, "note": ""})).status_code == 422
    before = (await staff.get(f"{CLIENTS}/{bid}")).json()["wallet"]
    assert (await staff.post(adjust, json={"amount_minor": 500, "note": "We made a mistake"})).status_code == 200
    after = (await staff.get(f"{CLIENTS}/{bid}")).json()["wallet"]
    assert after["balance_minor"] == before["balance_minor"] + 500
    assert after["entries"][0]["note"] == "We made a mistake" and after["entries"][0]["kind"] == "refund"


async def test_company_zero_has_to_be_a_business_on_the_platform(
    services: Services, app: Any, business: dict[str, Any]
) -> None:
    staff = await _staff(app, services)
    for wrong in ("our own shop", str(uuid.uuid4())):
        res = await staff.put("/api/v1/platform/facts/company_zero", json={"value": wrong})
        assert res.status_code == 422, wrong
    assert (await staff.get("/api/v1/platform/stages")).status_code == 200  # still readable
    ok = await staff.put("/api/v1/platform/facts/company_zero", json={"value": business["id"]})
    assert ok.status_code == 200
    async with services.db.session() as s:  # platform-wide: other tests start without one
        await s.execute(delete(PlatformFact))


async def test_a_training_set_can_be_found_again_to_register_the_model_it_taught(
    services: Services, app: Any, founder: Any
) -> None:
    staff = await _staff(app, services)
    where = "/api/v1/platform/models"
    assert (await founder.get(f"{where}/training-sets")).status_code == 403
    task = f"test.{uuid.uuid4().hex[:8]}"
    async with services.db.session() as s:
        s.add(
            own_models.TrainingSet(
                task=task,
                train_key="t",
                holdout_key="h",
                train_count=90,
                holdout_count=10,
                businesses=2,
                built_by=uuid.UUID(staff.user["id"]),
            )
        )
    row = next(i for i in (await staff.get(f"{where}/training-sets")).json()["items"] if i["task"] == task)
    assert row["train_count"] == 90 and row["built_at"]
    listed = (await staff.get(where)).json()
    assert 0 < listed["pass_rate_needed"] <= 1 and "offline" in listed["providers"]
    made = await staff.post(
        where, json={"task": task, "provider": "offline", "model": "tiny", "training_set_id": row["id"]}
    )
    assert made.status_code == 201, made.text


async def test_the_next_price_test_starts_from_the_price_people_pay_today(services: Services, app: Any) -> None:
    staff = await _staff(app, services)
    where = "/api/v1/pricing-tests"

    def body(today: int) -> dict[str, Any]:
        return {
            "plan": "autopilot",
            "arms": [{"name": "Now", "price_usd_month": today}, {"name": "New", "price_usd_month": 45}],
            "min_per_arm": 20,
        }

    plans = {p["key"]: p for p in (await staff.get(where)).json()["plans"]}
    assert "free" not in plans and plans["autopilot"]["price_usd_month"] == 29
    async with services.db.session() as s:  # an earlier test's winner is in force
        won = pt.PlanPriceTest(
            plan_key="autopilot",
            arms=[{"name": "a", "price_usd_month": 29}, {"name": "w", "price_usd_month": 39, "product_id": "pdt_39"}],
            status="concluded",
            winner="w",
            applied=True,
            concluded_at=utcnow(),
        )
        s.add(won)
    plans = {p["key"]: p for p in (await staff.get(where)).json()["plans"]}
    assert plans["autopilot"]["price_usd_month"] == 39
    assert (await staff.post(where, json=body(29))).status_code == 422
    started = await staff.post(where, json=body(39))
    assert started.status_code == 201, started.text
    assert started.json()["arms"][0]["charges_this_price"] is True and started.json()["started_at"]
    async with services.db.session() as s:
        row = await s.scalar(
            select(pt.PlanPriceTest).where(pt.PlanPriceTest.id == uuid.UUID(started.json()["test_id"]))
        )
        assert row is not None and row.arms[0]["product_id"] == "pdt_39"  # still charged what people see
        await s.execute(delete(pt.PlanPriceTest))  # platform-wide: other tests start from the plan's own price


async def test_practice_businesses_are_not_counted_as_paying_for_a_plan(
    services: Services, app: Any, business: dict[str, Any]
) -> None:
    staff = await _staff(app, services)
    bid = uuid.UUID(business["id"])

    async def paying() -> int:
        plans = (await staff.get("/api/v1/pricing-tests")).json()["plans"]
        return int(next(p["paying_now"] for p in plans if p["key"] == "growth"))

    before = await paying()
    async with services.db.session() as s:
        await s.merge(Subscription(business_id=bid, plan="growth", status="active"))
    assert await paying() == before + 1
    async with services.db.session() as s:
        await s.execute(update(Business).where(Business.id == bid).values(practice_mode=True))
    assert await paying() == before


async def test_staff_read_what_a_skill_may_see_and_do_before_they_approve_it(services: Services, app: Any) -> None:
    from projectx.spine.packs.registry import LOOPS

    staff = await _staff(app, services)
    maker = await other_user(app, "Skill maker")
    where = "/api/v1/marketplace"
    partner = (await maker.post(f"{where}/partners", json={"name": f"Bright {uuid.uuid4().hex[:6]}"})).json()
    kit = (await maker.get(f"{where}/kit")).json()
    assert {d["key"] for d in kit["departments"]} == set(kit["modules"])
    saved = await maker.post(
        f"{where}/listings",
        json={"manifest": _manifest(partner["slug"], loop=next(iter(LOOPS))), "price_minor": 900},
    )
    assert saved.status_code == 201, saved.text
    mine = (await maker.get(f"{where}/partners/me")).json()["listings"][0]
    assert mine["manifest"]["playbook"] and mine["versions"][0]["ok"]  # so they can go on writing it
    assert (await maker.post(f"{where}/listings/{saved.json()['id']}/submit")).status_code == 200
    assert (await maker.get(f"{where}/review")).status_code == 403
    items = (await staff.get(f"{where}/review")).json()["items"]
    mine = next(i for i in items if i["key"].startswith(partner["slug"]))
    assert mine["partner"] == partner["name"] and mine["price_minor"] == 900 and mine["live_version"] is None
    assert mine["id"] == saved.json()["version"]["id"]  # the version, which is what gets approved
    assert [s["key"] for s in mine["may_see"]] == ["ops.ticket.created"]
    assert [a["key"] for a in mine["may_do"]] == ["success.write_article"]

    # Once on offer, a new draft changes nothing a business sees until we have read that version too.
    listing = saved.json()["id"]
    yes = await staff.post(f"{where}/versions/{mine['id']}/review", json={"approve": True, "note": ""})
    assert yes.status_code == 200, yes.text
    again = {**_manifest(partner["slug"], loop=next(iter(LOOPS))), "title": "A louder name", "version": 2}
    assert (await maker.post(f"{where}/listings", json={"manifest": again, "price_minor": 99_000})).status_code == 201
    seen = (await maker.get(f"{where}/partners/me")).json()["listings"][0]
    assert seen["title"] != "A louder name" and seen["price_minor"] == 900
    assert seen["versions"][0]["price_minor"] == 99_000 and seen["manifest"]["title"] == "A louder name"
    assert (await maker.post(f"{where}/listings/{listing}/submit")).status_code == 200
    waiting = next(
        i for i in (await staff.get(f"{where}/review")).json()["items"] if i["key"].startswith(partner["slug"])
    )
    assert waiting["title"] == "A louder name" and waiting["price_minor"] == 99_000
    await staff.post(f"{where}/versions/{waiting['id']}/review", json={"approve": True, "note": ""})
    seen = (await maker.get(f"{where}/partners/me")).json()["listings"][0]
    assert seen["title"] == "A louder name" and seen["price_minor"] == 99_000 and seen["live_version"] == 2


async def test_a_deletion_receipt_shows_its_code_as_text(client: httpx.AsyncClient) -> None:
    page = await client.get("/privacy/deletion/<img src=x onerror=1>")
    assert page.status_code == 200 and "<img" not in page.text and "&lt;img" in page.text


async def test_checking_a_permission_says_whose_it_is(
    client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    signed = await founder.post(f"/api/v1/b/{business['id']}/network/mandates/intent", json={"days": 30})
    assert signed.status_code == 201, signed.text
    check = await client.post("/api/v1/public/mandates/verify", json={"token": signed.json()["token"]})
    assert check.status_code == 200 and check.json()["business"] == business["name"]


async def test_a_referral_link_of_a_business_with_no_website_opens_its_public_card(
    client: httpx.AsyncClient, services: Services, business: dict[str, Any]
) -> None:
    async with services.db.session() as s:
        await s.execute(update(Business).where(Business.id == uuid.UUID(business["id"])).values(website=None))
    hop = await client.get(f"/r/{business['slug']}/abc123", follow_redirects=False)
    assert hop.status_code == 302
    assert hop.headers["location"] == f"{services.settings.web_url}/business/{business['slug']}?ref=abc123"
    card = await client.get(f"/api/v1/public/visibility/{business['slug']}/organization.json")
    assert card.status_code == 200 and card.json()["name"] == business["name"]


async def test_staff_take_an_operator_off_a_business(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)
    await _assign(staff, business, asha)
    assert (await asha.get(f"{CLIENTS}/{business['id']}")).status_code == 200
    path = f"/api/v1/bench/assignments/{business['id']}/primary"
    assert (await asha.delete(path)).status_code == 403
    assert (await staff.delete(path)).status_code == 204
    assert (await staff.delete(path)).status_code == 404
    assert (await asha.get(f"{CLIENTS}/{business['id']}")).status_code == 404
