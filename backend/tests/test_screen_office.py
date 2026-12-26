"""What the Office and the Tools-and-extras screens need: lists that say whose a thing is and where its card stands,
the corrections a person makes by hand, a website job that ends plainly when it can't start, what an extra skill may
see and do in words, a public numbers page a person can read, and a file preview that can be thrown away."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from projectx.modules.legal import admin
from projectx.modules.legal.models import Asset
from projectx.services import Services
from projectx.spine.browser import service as browser
from projectx.spine.decisions.models import Decision
from projectx.spine.desk.models import PlatformCharge
from projectx.spine.jobs.registry import PermanentFailure
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Membership
from tests.test_blueprint_gaps import b, other_user
from tests.test_marketplace import M, _manifest
from tests.test_village import _staff

NOBODY = "00000000-0000-0000-0000-000000000009"


async def _hire(founder: Any, business: dict[str, Any], name: str = "Noor Vale") -> str:
    made = await founder.post(
        b(business, "/people/employees"),
        json={
            "name": name,
            "email": f"{uuid.uuid4().hex[:6]}@example.com",
            "role": "Baker",
            "start_date": "2026-01-05",
            "monthly_salary_minor": 100_000,
        },
    )
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


async def _viewer(app: Any, services: Services, business: dict[str, Any], role: str = "viewer") -> Any:
    person = await other_user(app, "Looks Only")
    async with services.db.session() as s:
        s.add(Membership(business_id=uuid.UUID(business["id"]), user_id=uuid.UUID(person.user["id"]), role=role))
    return person


async def test_equipment_can_change_hands_be_corrected_and_be_cancelled(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    noor = await _hire(founder, business)
    made = await founder.post(
        b(business, "/admin/assets"),
        json={"kind": "software", "name": "Rota app", "cost_minor": 50_000, "seats": 5, "renews_on": "2030-02-01"},
    )
    path = b(business, f"/admin/assets/{made.json()['id']}")
    changed = await founder.patch(path, json={"owner_employee_id": noor, "renews_on": "2030-03-01"})
    assert changed.status_code == 200, changed.text
    a = changed.json()
    assert (a["owner_name"], a["owner_left"], a["renews_on"], a["seats"]) == ("Noor Vale", False, "2030-03-01", 5)
    assert (await founder.get(b(business, "/admin/assets"))).json()["items"][0]["owner_name"] == "Noor Vale"
    assert (await founder.patch(path, json={"owner_employee_id": NOBODY})).status_code == 404
    assert (await founder.patch(path, json={"name": ""})).status_code == 422
    assert (await founder.patch(b(business, f"/admin/assets/{NOBODY}"), json={"seats": 2})).status_code == 404
    cleared = await founder.patch(path, json={"owner_employee_id": None, "seats": None})
    assert cleared.json()["owner_name"] is None and cleared.json()["seats"] is None
    viewer = await _viewer(app, services, business)
    assert (await viewer.patch(path, json={"seats": 1})).status_code == 403
    # Found again by its id alone; who has access to what stays with the people who may see that list.
    found = (await viewer.get(b(business, f"/admin/records/{made.json()['id']}"))).json()
    assert found["kind"] == "asset" and found["record"]["name"] == "Rota app"
    till = await founder.post(b(business, "/admin/access"), json={"employee_id": noor, "system": "Till"})
    one = b(business, f"/admin/records/{till.json()['id']}")
    assert (await founder.get(one)).json()["record"]["system"] == "Till"
    assert (await viewer.get(one)).status_code == 404


async def test_cancelling_a_tool_answers_the_question_about_its_seats(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    soon = (date.today() + timedelta(days=10)).isoformat()
    made = await founder.post(
        b(business, "/admin/assets"),
        json={"kind": "software", "name": "Rota app", "cost_minor": 50_000, "seats": 5, "renews_on": soon},
    )
    await admin.daily(services, bid)
    review = (await founder.get(b(business, "/admin/seat-reviews"))).json()["items"][0]
    assert (review["asset_name"], review["currency"], review["billing"]) == ("Rota app", "INR", "yearly")
    assert review["decision_id"] and review["decision_status"] == "pending"
    await founder.patch(b(business, f"/admin/assets/{made.json()['id']}"), json={"status": "cancelled"})
    review = (await founder.get(b(business, "/admin/seat-reviews"))).json()["items"][0]
    assert (review["status"], review["new_seats"], review["saved_minor"]) == ("done", 0, 50_000)
    assert review["decision_status"] == "cancelled"


async def test_access_someone_already_has_is_noted_counted_and_taken_away(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    noor = await _hire(founder, business)
    body = {"employee_id": noor, "system": "  Rota   app "}
    noted = await founder.post(b(business, "/admin/access"), json=body)
    assert noted.status_code == 201, noted.text
    row = noted.json()
    assert (row["employee_name"], row["system"], row["status"]) == ("Noor Vale", "Rota app", "granted")
    assert (await founder.post(b(business, "/admin/access"), json=body)).status_code == 409
    assert (await founder.post(b(business, "/admin/access"), json={**body, "employee_id": NOBODY})).status_code == 404
    editor = await _viewer(app, services, business, "editor")
    assert (await editor.post(b(business, "/admin/access"), json=body)).status_code == 403

    async with services.db.tenant(bid) as s:  # the seat they use now counts as used
        a = Asset(business_id=bid, kind="software", name="rota APP", currency="INR")
        s.add(a)
        await s.flush()
        assert await admin.seats_in_use(s, a) == 1

    remove = b(business, f"/admin/access/{row['id']}/remove")
    asked = (await founder.post(remove)).json()
    assert asked["status"] == "to_revoke" and asked["decision_status"] == "pending"
    assert (await founder.post(remove)).json()["decision_id"] == asked["decision_id"]  # one task, however often asked
    # The task was turned down: asking again makes a new one instead of leaving it stuck.
    await founder.post(b(business, f"/decisions/{asked['decision_id']}/reject"), json={"reason_code": "other"})
    again = (await founder.post(remove)).json()
    assert again["decision_id"] != asked["decision_id"] and again["decision_status"] == "pending"
    await founder.post(b(business, f"/decisions/{again['decision_id']}/approve"), json={})
    await Worker(services).run_until_idle()
    gone = next(x for x in (await founder.get(b(business, "/admin/access"))).json()["items"] if x["id"] == row["id"])
    assert gone["status"] == "revoked" and gone["revoked_at"] and gone["left_but_still_has_it"] is False
    assert (await founder.post(remove)).status_code == 409


async def test_access_of_someone_who_left_stands_out_and_a_long_list_is_not_cut(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.modules.people.models import Employee

    noor = await _hire(founder, business)
    for system in ("Till", "Email", "Alarm"):
        await founder.post(b(business, "/admin/access"), json={"employee_id": noor, "system": system})
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        e = await s.get(Employee, uuid.UUID(noor))
        assert e is not None
        e.status, e.end_date = "left", date.today() - timedelta(days=3)
    seen: list[dict[str, Any]] = []
    cursor = ""
    for _ in range(20):
        page = (await founder.get(b(business, f"/admin/access?limit=2{cursor}"))).json()
        seen += page["items"]
        if page["next_cursor"] is None:
            break
        cursor = f"&cursor={page['next_cursor']}"
    assert len(seen) == len({x["id"] for x in seen}) and {"Till", "Email", "Alarm"} <= {x["system"] for x in seen}
    mine = [x for x in seen if x["status"] == "granted"]
    assert mine and all(x["left_but_still_has_it"] and x["last_day"] for x in mine)


async def test_a_purchase_and_a_trip_say_who_asked_and_what_was_answered(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    noor = await _hire(founder, business)
    buy = await founder.post(
        b(business, "/admin/purchases"),
        json={
            "item": "Dough mixer",
            "reason": "The old one is broken",
            "kind": "device",
            "quotes": [{"vendor": "Copper Pot", "amount_minor": 40_000}],
        },
    )
    assert buy.json()["status"] == "asked" and buy.json()["decision_status"] == "pending"
    trip = await founder.post(
        b(business, "/admin/trips"),
        json={
            "employee_id": noor,
            "destination": "Coorg",
            "purpose": "Meet growers",
            "start_date": "2030-01-05",
            "end_date": "2030-01-07",
            "budget_minor": 90_000,
        },
    )
    for card in (buy.json()["decision_id"], trip.json()["decision_id"]):
        await founder.post(b(business, f"/decisions/{card}/reject"), json={"reason_code": "other"})
    listed = (await founder.get(b(business, "/admin/purchases"))).json()
    p = listed["items"][0]
    assert (p["reason"], p["kind"], p["currency"]) == ("The old one is broken", "device", "INR")
    assert p["decision_status"] == "rejected" and p["requested_by"] and p["created_at"]
    assert listed["two_quotes_above_minor"] == admin.DEFAULT_QUOTE_THRESHOLD_MINOR
    await founder.patch(f"/api/v1/b/{business['id']}", json={"settings": {"admin": {"two_quotes_above_minor": 0}}})
    assert (await founder.get(b(business, "/admin/purchases"))).json()["two_quotes_above_minor"] == 0
    t = (await founder.get(b(business, "/admin/trips"))).json()["items"][0]
    assert (t["employee_name"], t["start_date"], t["purpose"]) == ("Noor Vale", "2030-01-05", "Meet growers")
    assert t["decision_status"] == "rejected" and t["currency"] == "INR"


async def test_a_document_can_be_refiled_kept_longer_and_deleted_only_when_it_may_be(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    async def add(title: str, day: str) -> dict[str, Any]:
        res = await founder.post(
            b(business, "/admin/documents"),
            files={"file": (f"{title}.txt", title.encode(), "text/plain")},
            data={"title": title, "document_date": day},
        )
        assert res.status_code == 201, res.text
        return dict(res.json())

    leap = await add("Signed agreement with the mill", "2024-02-29")  # ten years on there is no 29 February
    assert leap["keep_until"] == "2034-02-28"
    old = await add("Invoice for flour", "2015-04-01")
    await admin.daily(services, uuid.UUID(business["id"]))
    docs = b(business, "/admin/documents")
    due = (await founder.get(f"{docs}?status=review")).json()["items"]
    assert [d["id"] for d in due] == [old["id"]] and due[0]["keep_until"] == "2023-04-01" and due[0]["size"] > 0

    refused = await founder.delete(f"{docs}/{leap['id']}")
    assert refused.status_code == 409 and "28 February 2034" in refused.json()["detail"]
    assert (await founder.patch(f"{docs}/{leap['id']}", json={"folder": "attic"})).status_code == 422
    moved = await founder.patch(f"{docs}/{leap['id']}", json={"folder": "company", "keep_until": None})
    assert moved.json()["folder"] == "company" and moved.json()["keep_until"] is None
    longer = await founder.patch(f"{docs}/{old['id']}", json={"keep_until": "2040-01-01"})
    assert longer.json()["status"] == "filed"
    await founder.patch(f"{docs}/{old['id']}", json={"keep_until": "2020-01-01"})
    editor = await _viewer(app, services, business, "editor")
    assert (await editor.delete(f"{docs}/{old['id']}")).status_code == 403
    assert (await founder.delete(f"{docs}/{old['id']}")).status_code == 204
    one = (await founder.get(f"{docs}?limit=1")).json()
    assert [d["id"] for d in one["items"]] == [leap["id"]] and one["next_cursor"] is None
    await add("Shop plan", "2025-01-01")
    one = (await founder.get(f"{docs}?limit=1")).json()
    two = (await founder.get(f"{docs}?limit=1&cursor={one['next_cursor']}")).json()
    assert [one["items"][0]["title"], two["items"][0]["title"]] == ["Shop plan", "Signed agreement with the mill"]


async def test_a_copy_made_by_hand_is_answered_and_listed_with_its_day(founder: Any, business: dict[str, Any]) -> None:
    made = await founder.post(b(business, "/admin/backups"))
    assert made.status_code == 201, made.text
    row = (await founder.get(b(business, "/admin/backups"))).json()["items"][0]
    assert row["id"] == made.json()["id"] and row["status"] == "verified" and row["made_at"] and row["files"] > 0


async def test_a_website_job_that_cannot_start_ends_and_every_run_is_listed(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def none(hosts: list[str]) -> Any:
        raise PermanentFailure("There is no browser here")

    monkeypatch.setattr(browser, "DRIVER", none)
    made = await founder.post(
        b(business, "/browser/scripts"),
        json={
            "name": "Read the power bill",
            "allowed_hosts": ["power.example.com"],
            "steps": [
                {"do": "goto", "url": "https://power.example.com/"},
                {"do": "click", "selector": 'text="Bills"'},
                {
                    "do": "read",
                    "selector": 'xpath=(//*[contains(normalize-space(text()),"Amount due")]/..)[last()]',
                    "as": "Due",
                },
            ],
            "read_only": True,
        },
    )
    script = made.json()["id"]
    first = (await founder.post(b(business, f"/browser/scripts/{script}/run"))).json()
    card = (await founder.get(b(business, f"/decisions/{first['decision_id']}"))).json()
    assert card["preview"]["steps"] == [  # what the person says yes to, in words
        "Open https://power.example.com/",
        "Press “Bills”",
        "Write down what is written next to “Amount due”, as “Due”",
    ]
    await founder.post(b(business, f"/decisions/{first['decision_id']}/approve"), json={})
    await Worker(services).run_until_idle()
    second = (await founder.post(b(business, f"/browser/scripts/{script}/run"))).json()
    await founder.post(b(business, f"/decisions/{second['decision_id']}/reject"), json={"reason_code": "other"})
    runs = (await founder.get(b(business, f"/browser/runs?script_id={script}"))).json()["items"]
    assert [r["id"] for r in runs] == [second["id"], first["id"]]
    assert (
        runs[0]["decision_kind"] == "approval"
        and runs[0]["decision_status"] == "rejected"
        and runs[0]["script_name"] == "Read the power bill"
    )
    assert runs[1]["status"] == "failed" and "no browser here" in runs[1]["error"] and runs[1]["finished_at"]
    # When the rules leave such jobs to a person, the list says so: it will never start by itself.
    await founder.put(b(business, "/autonomy/spine.browser.read"), json={"level": "draft"})
    third = (await founder.post(b(business, f"/browser/scripts/{script}/run"))).json()
    assert third["decision"] == "manual_task"
    one = (await founder.get(b(business, f"/browser/runs/{third['id']}"))).json()
    assert one["decision_kind"] == "manual_task" and one["decision_status"] == "pending"
    page = (await founder.get(b(business, "/browser/runs?limit=1"))).json()
    rest = (await founder.get(b(business, f"/browser/runs?limit=1&cursor={page['next_cursor']}"))).json()
    assert rest["items"][0]["id"] == second["id"] and rest["next_cursor"]


async def test_an_extra_skill_says_in_words_what_it_may_see_and_do(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.spine.packs.registry import LOOPS

    staff = await _staff(app, services)
    partner = await other_user(app, "Skill Maker")
    slug = (await partner.post(f"{M}/partners", json={"name": f"Maker {uuid.uuid4().hex[:6]}"})).json()["slug"]
    manifest = _manifest(slug, loop=next(iter(LOOPS)))
    saved = await partner.post(f"{M}/listings", json={"manifest": manifest, "price_minor": 900})
    listing = saved.json()["id"]
    version = (await partner.post(f"{M}/listings/{listing}/submit")).json()["id"]
    await staff.post(f"{M}/versions/{version}/review", json={"approve": True})
    d = (await founder.get(f"{M}/packs/{listing}")).json()
    assert d["may_see"][0]["key"] == "ops.ticket.created" and " " in d["may_see"][0]["what"]
    assert "ticket_id" in d["may_see"][0]["details"]
    do = d["may_do"][0]
    assert do["key"] == "success.write_article" and " " in do["title"] and do["moves_money"] is False and do["most"]
    installs = b(business, "/marketplace/installs")
    yes = {"listing_id": listing, "confirm_cost": True}
    assert (await founder.post(installs, json={"listing_id": listing})).status_code == 422  # it costs money: say so
    assert (await founder.post(installs, json=yes)).status_code == 201
    row = (await founder.get(installs)).json()["items"][0]
    assert row["title"] == "Ticket helper" and row["available"] is True and row["installed_at"]
    # Taken away and added again in the same month: it works, and the month is charged once.
    assert (await founder.delete(f"{installs}/{row['id']}")).status_code == 204
    assert (await founder.post(installs, json=yes)).status_code == 201
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        charges = await s.scalar(select(func.count(PlatformCharge.id)).where(PlatformCharge.kind == "marketplace"))
        assert charges == 1


async def test_the_public_numbers_open_as_a_page_and_as_data(
    founder: Any, business: dict[str, Any], client: Any
) -> None:
    slug = f"open-{uuid.uuid4().hex[:8]}"
    on = await founder.put(b(business, "/public-dashboard"), json={"enabled": True, "slug": slug})
    assert on.json()["url"].endswith(f"/public/dashboards/{slug}")
    assert (await founder.get(b(business, "/public-dashboard"))).json()["url"] == on.json()["url"]
    path = f"/api/v1/public/dashboards/{slug}"
    page = await client.get(path, headers={"Accept": "text/html,*/*"})
    assert page.headers["content-type"].startswith("text/html") and "Revenue this month" in page.text
    assert (await client.get(path)).json()["numbers"]["currency"] == "INR"

    chosen = b(business, "/gtm/analytics/public-dashboard")
    before = (await founder.get(chosen)).json()
    assert before["enabled"] is False and {"revenue", "posts"} <= {c["key"] for c in before["choices"]}
    assert all(c["label"] and c["value"] for c in before["choices"])
    await founder.put(chosen, json={"enabled": True, "metrics": ["customers"]})
    after = (await founder.get(chosen)).json()
    assert after["enabled"] is True and after["metrics"] == ["customers"]


async def test_a_file_preview_can_be_thrown_away_but_an_import_cannot(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    root = b(business, "/onboarding/import")
    csv = {"kind": "contacts", "csv": "Email,Name\nmira@example.com,Mira\n"}
    first = (await founder.post(f"{root}/preview", json=csv)).json()["id"]
    assert (await founder.delete(f"{root}/{first}")).status_code == 204
    assert (await founder.get(f"{root}/{first}")).status_code == 404
    second = (await founder.post(f"{root}/preview", json=csv)).json()["id"]
    await founder.post(f"{root}/{second}/commit")
    await Worker(services).run_until_idle()
    assert (await founder.delete(f"{root}/{second}")).status_code == 409
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        assert await s.scalar(select(Decision.id)) is None  # bringing records in asks nobody anything


async def test_keys_that_cannot_be_tried_out_are_not_saved_and_not_a_crash(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx

    def silent(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer")

    async with httpx.AsyncClient(transport=httpx.MockTransport(silent)) as nobody:
        monkeypatch.setattr(services, "http", nobody)
        res = await founder.put(
            b(business, "/integrations/razorpay"), json={"values": {"key_id": "rzp_test_x", "key_secret": "x"}}
        )
    assert res.status_code == 422 and "couldn't be reached" in res.json()["detail"]
    tools = (await founder.get(b(business, "/integrations"))).json()["items"]
    assert next(t for t in tools if t["tool"] == "razorpay")["mode"] == "off"
