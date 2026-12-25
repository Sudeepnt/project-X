"""What the Work screens need from Operations: every list a person fills can be read back with names beside the
ids, a link's id says what it is, wrong ids answer plainly instead of failing, and the few stuck states (an order
answered no, a question solved before its drafted answer was approved, a finished job with a step sent back, a job
on hold) come unstuck."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update

from projectx.kernel.time import today_in
from projectx.modules.finance.models import Invoice
from projectx.modules.ops import success
from projectx.modules.ops.models import Project, Task, Ticket
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b
from tests.test_ops import _deal

NOBODY = "00000000-0000-0000-0000-000000000009"


async def _job(
    services: Services, founder: Any, business: dict[str, Any]
) -> tuple[dict[str, Any], Project, list[Task]]:
    contact, _ = await _deal(founder, business)
    await Worker(services).run_until_idle()
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        project = (await s.execute(select(Project))).scalar_one()
        tasks = list((await s.execute(select(Task).order_by(Task.position))).scalars())
    return contact, project, tasks


async def _employee(founder: Any, business: dict[str, Any], name: str = "Noor Vale") -> str:
    made = await founder.post(
        b(business, "/people/employees"),
        json={
            "name": name,
            "email": f"{uuid.uuid4().hex[:6]}@example.com",
            "role": "Producer",
            "start_date": "2026-01-05",
            "monthly_salary_minor": 160_000,
        },
    )
    assert made.status_code == 201
    return str(made.json()["id"])


async def test_suppliers_and_orders_read_back_with_names_and_a_no_cancels_the_order(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    _, project, _ = await _job(services, founder, business)
    v = await founder.post(
        b(business, "/ops/vendors"),
        json={"name": "Kettle Print", "email": "orders@kettle.example", "service": "Printing"},
    )
    listed = (await founder.get(b(business, "/ops/vendors"))).json()
    assert [(x["name"], x["email"], x["service"], x["status"]) for x in listed["items"]] == [
        ("Kettle Print", "orders@kettle.example", "Printing", "active")
    ]
    assert listed["items"][0]["currency"] == business["currency"] and listed["next_cursor"] is None

    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        due = (today_in(biz.timezone) + timedelta(days=5)).isoformat()
    order = {"vendor_id": v.json()["id"], "description": "200 menus", "amount_minor": 12_000, "due_on": due}
    stray = await founder.post(b(business, "/ops/purchase-orders"), json={**order, "project_id": NOBODY})
    assert stray.status_code == 404  # a job that does not exist is refused, not stored
    po = await founder.post(b(business, "/ops/purchase-orders"), json={**order, "project_id": str(project.id)})
    assert po.status_code == 201
    row = (await founder.get(b(business, "/ops/purchase-orders"))).json()["items"][0]
    assert row["vendor_name"] == "Kettle Print" and row["description"] == "200 menus"
    assert row["project_id"] == str(project.id) and row["project_name"] == project.name
    assert row["category"] == "cost" and row["created_at"] and row["pay_decision_id"] is None

    no = await founder.post(
        b(business, f"/decisions/{po.json()['decision_id']}/reject"), json={"reason_code": "not_needed"}
    )
    assert no.status_code == 200
    await Worker(services).run_until_idle()
    after = (await founder.get(b(business, "/ops/purchase-orders"))).json()["items"][0]
    assert after["status"] == "cancelled"  # not "waiting for a yes" for ever

    # A delivered order names the card that pays its bill.
    po2 = await founder.post(b(business, "/ops/purchase-orders"), json=order)
    await founder.post(b(business, f"/decisions/{po2.json()['decision_id']}/approve"), json={})
    await Worker(services).run_until_idle()
    done = await founder.post(
        b(business, f"/ops/purchase-orders/{po2.json()['id']}/delivered"), json={"invoice_ref": "KP-1"}
    )
    assert done.status_code == 200 and done.json()["pay_decision_id"]
    async with services.db.tenant(bid) as s:
        card = await s.get(Decision, uuid.UUID(done.json()["pay_decision_id"]))
        assert card is not None and card.action_type == "finance.pay_bill"

    assert (await founder.get(b(business, f"/ops/lookup/{po2.json()['id']}"))).json()["kind"] == "purchase_order"
    assert (await founder.get(b(business, f"/ops/lookup/{v.json()['id']}"))).json()["kind"] == "vendor"


async def test_time_and_the_weeks_plan_read_back_and_unknown_people_are_refused(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    _, project, _ = await _job(services, founder, business)
    eid = await _employee(founder, business)
    contractor = await founder.post(
        b(business, "/people/contractors"), json={"name": "Copper Repairs", "email": "", "rate_minor": 5_000}
    )
    assert contractor.status_code == 201, contractor.text

    people = (await founder.get(b(business, "/ops/workers"))).json()["items"]
    assert {(p["name"], p["kind"]) for p in people} >= {("Noor Vale", "employee"), ("Copper Repairs", "contractor")}

    pid = str(project.id)
    ghost = await founder.post(b(business, "/ops/time"), json={"project_id": pid, "employee_id": NOBODY, "minutes": 20})
    assert ghost.status_code == 404
    for body in (
        {"employee_id": eid, "minutes": 90, "note": "Tasting"},
        {"contractor_id": contractor.json()["id"], "minutes": 30, "billable": False},
    ):
        assert (await founder.post(b(business, "/ops/time"), json={"project_id": pid, **body})).status_code == 201
    entries = (await founder.get(b(business, f"/ops/time?project_id={pid}"))).json()
    assert [(e["person_name"], e["minutes"], e["billable"], e["note"]) for e in entries["items"]] == [
        ("Copper Repairs", 30, False, ""),
        ("Noor Vale", 90, True, "Tasting"),
    ]
    assert entries["items"][0]["project_name"] == project.name
    first = (await founder.get(b(business, f"/ops/time?project_id={pid}&limit=1"))).json()
    assert len(first["items"]) == 1 and first["next_cursor"]
    rest = (await founder.get(b(business, f"/ops/time?project_id={pid}&limit=1&cursor={first['next_cursor']}"))).json()
    assert [e["person_name"] for e in rest["items"]] == ["Noor Vale"] and rest["next_cursor"] is None
    mine = (await founder.get(b(business, f"/ops/time?employee_id={eid}"))).json()["items"]
    assert [e["minutes"] for e in mine] == [90]

    plan = {"project_id": pid, "week": "2026-03-04", "hours": 12}
    assert (
        await founder.put(b(business, "/ops/capacity/plan"), json={**plan, "employee_id": NOBODY})
    ).status_code == 404
    lost = await founder.put(b(business, "/ops/capacity/plan"), json={**plan, "employee_id": eid, "project_id": NOBODY})
    assert lost.status_code == 404
    ok = await founder.put(b(business, "/ops/capacity/plan"), json={**plan, "employee_id": eid})
    assert ok.status_code == 200 and ok.json()["plans"] == [
        {"project_id": pid, "project_name": project.name, "hours": 12}
    ]
    week = (await founder.get(b(business, "/ops/capacity?week=2026-03-04"))).json()
    assert next(p for p in week["people"] if p["employee_id"] == eid)["plans"][0]["hours"] == 12
    cleared = await founder.put(b(business, "/ops/capacity/plan"), json={**plan, "employee_id": eid, "hours": 0})
    assert cleared.json()["plans"] == []


async def test_a_job_opens_with_its_checks_reopens_on_a_failed_check_and_comes_off_hold(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    contact, project, tasks = await _job(services, founder, business)
    pid = str(project.id)
    job = (await founder.get(b(business, f"/ops/projects/{pid}"))).json()
    assert job["customer_name"] == contact["name"] and job["currency"] == project.currency
    assert job["quality_gate"] is False and len(job["quality_checklist"]) == 3
    assert all(t["last_check"] is None for t in job["tasks"])
    listed = (await founder.get(b(business, "/ops/projects"))).json()["items"][0]
    assert listed["customer_name"] == contact["name"] and listed["done_at"] is None
    assert (await founder.get(b(business, f"/ops/lookup/{pid}"))).json() == {"kind": "project", "id": pid}
    assert (await founder.get(b(business, f"/ops/lookup/{tasks[0].id}"))).json() == {"kind": "project", "id": pid}
    assert (await founder.get(b(business, f"/ops/lookup/{NOBODY}"))).status_code == 404
    assert (await founder.get(b(business, f"/ops/projects/{NOBODY}"))).status_code == 404

    # Looking at the profit is not an event in the record.
    async def costed() -> int:
        async with services.db.tenant(bid) as s:
            n = await s.scalar(
                select(func.count()).select_from(LedgerEvent).where(LedgerEvent.type == "ops.job.costed")
            )
            return int(n or 0)

    before = await costed()
    for _ in range(2):
        assert (await founder.get(b(business, f"/ops/projects/{pid}/margin"))).status_code == 200
    assert await costed() == before

    # On hold by hand, and off again.
    held = await founder.post(b(business, f"/ops/projects/{pid}/hold"), json={"reason": "Waiting for the brief"})
    assert held.json()["status"] == "on_hold" and held.json()["hold_reason"] == "Waiting for the brief"
    back = await founder.post(b(business, f"/ops/projects/{pid}/resume"))
    assert back.json()["status"] == "active" and back.json()["hold_reason"] is None

    # Finish the job, then fail a check on a key step: the step and the job both go back.
    for t in tasks:
        assert (await founder.post(b(business, f"/ops/tasks/{t.id}/done"))).status_code == 200
    await Worker(services).run_until_idle()
    done = (await founder.get(b(business, f"/ops/projects/{pid}"))).json()
    assert done["status"] == "done" and done["done_at"]
    assert (
        await founder.post(b(business, f"/ops/projects/{pid}/hold"), json={"reason": "Too late"})
    ).status_code == 409
    key = next(t for t in tasks if t.milestone)
    lines = done["quality_checklist"]
    failed = await founder.post(
        b(business, f"/ops/tasks/{key.id}/quality"),
        json={"results": {line: i > 0 for i, line in enumerate(lines)}, "notes": {lines[0]: "Not as agreed"}},
    )
    assert failed.status_code == 201 and failed.json()["passed"] is False
    again = (await founder.get(b(business, f"/ops/projects/{pid}"))).json()
    step = next(t for t in again["tasks"] if t["id"] == str(key.id))
    assert again["status"] == "active" and again["done_at"] is None and step["status"] == "todo"
    assert step["last_check"]["passed"] is False and step["last_check"]["items"][0]["note"] == "Not as agreed"
    passed = await founder.post(
        b(business, f"/ops/tasks/{key.id}/quality"), json={"results": dict.fromkeys(lines, True)}
    )
    assert passed.json()["passed"] is True
    final = (await founder.post(b(business, f"/ops/tasks/{key.id}/done"))).json()
    assert final["status"] == "done"
    assert (await founder.get(b(business, f"/ops/projects/{pid}"))).json()["tasks"][1]["last_check"]["passed"] is True


async def test_questions_carry_the_customer_page_by_cursor_and_solving_withdraws_the_drafted_answer(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    contact, _ = await _deal(founder, business, win=False)
    unknown = await founder.post(
        b(business, "/ops/tickets"), json={"subject": "Hello", "body": "Anyone there?", "contact_id": NOBODY}
    )
    assert unknown.status_code == 404  # used to fail with a server error

    await founder.post(
        b(business, "/ops/articles"),
        json={"title": "Changing your ad dates", "body": "You can move your ad dates up to 48 hours before the slot."},
    )
    made = await founder.post(
        b(business, "/ops/tickets"),
        json={"subject": "Move my ad dates", "body": "Can I change the dates of my ad?", "contact_id": contact["id"]},
    )
    assert made.status_code == 201 and made.json()["customer_name"] == contact["name"] and made.json()["created_at"]
    tid = made.json()["id"]
    await founder.post(b(business, "/ops/tickets"), json={"subject": "Second", "body": "Do you sponsor podcasts?"})
    await Worker(services).run_until_idle()
    ticket = (await founder.get(b(business, f"/ops/tickets/{tid}"))).json()
    assert ticket["reply_draft"] and ticket["decision_id"] and ticket["article_id"]
    assert (await founder.get(b(business, f"/ops/lookup/{tid}"))).json()["kind"] == "ticket"

    page = (await founder.get(b(business, "/ops/tickets?limit=1"))).json()
    assert len(page["items"]) == 1 and page["next_cursor"]
    more = (await founder.get(b(business, f"/ops/tickets?limit=1&cursor={page['next_cursor']}"))).json()
    assert len(more["items"]) == 1 and more["next_cursor"] is None
    assert page["items"][0]["id"] != more["items"][0]["id"]
    whole = (await founder.get(b(business, "/ops/tickets"))).json()
    assert len(whole["items"]) == 2 and whole["next_cursor"] is None

    # Solved by hand before the drafted answer was approved: the card is withdrawn, so a late yes cannot reopen it.
    solved = await founder.post(b(business, f"/ops/tickets/{tid}/solve"))
    assert solved.json()["status"] == "solved"
    async with services.db.tenant(bid) as s:
        card = await s.get(Decision, uuid.UUID(ticket["decision_id"]))
        assert card is not None and card.status == "cancelled"
    late = await founder.post(b(business, f"/decisions/{ticket['decision_id']}/approve"), json={})
    assert late.status_code == 409
    assert (await founder.get(b(business, f"/ops/tickets/{tid}"))).json()["status"] == "solved"


async def test_an_article_can_be_changed_and_published_and_the_settings_read_back(
    founder: Any, business: dict[str, Any]
) -> None:
    draft = await founder.post(
        b(business, "/ops/articles"), json={"title": "Refunds", "body": "We refund within 7 days.", "published": False}
    )
    aid = draft.json()["id"]
    assert draft.json()["published"] is False and draft.json()["updated_at"]
    out = await founder.patch(
        b(business, f"/ops/articles/{aid}"), json={"published": True, "title": "Refunds and returns"}
    )
    assert out.status_code == 200 and out.json()["published"] is True and out.json()["title"] == "Refunds and returns"
    assert out.json()["body"] == "We refund within 7 days."
    listed = (await founder.get(b(business, "/ops/articles"))).json()["items"]
    assert [(a["title"], a["published"]) for a in listed] == [("Refunds and returns", True)]
    assert (await founder.patch(b(business, f"/ops/articles/{aid}"), json={"title": ""})).status_code == 422
    assert (await founder.patch(b(business, f"/ops/articles/{NOBODY}"), json={"published": False})).status_code == 404
    assert (await founder.get(b(business, f"/ops/lookup/{aid}"))).json()["kind"] == "help_article"

    fresh = (await founder.get(b(business, "/ops/delivery-settings"))).json()
    assert fresh["quality_gate"] is False and fresh["weekly_hours"] == 40 and len(fresh["quality_checklist"]) == 3
    assert fresh["default_cost_per_hour_minor"] == 0 and fresh["currency"] == business["currency"]
    saved = await founder.put(
        b(business, "/ops/delivery-settings"),
        json={
            "quality_gate": True,
            "quality_checklist": ["One", "Two"],
            "weekly_hours": 35,
            "default_cost_per_hour_minor": 900,
        },
    )
    assert saved.status_code == 200
    now = (await founder.get(b(business, "/ops/delivery-settings"))).json()
    assert (now["quality_gate"], now["quality_checklist"], now["weekly_hours"], now["default_cost_per_hour_minor"]) == (
        True,
        ["One", "Two"],
        35,
        900,
    )


async def test_customers_can_be_looked_at_now_and_the_lists_name_them(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    contact, project, _ = await _job(services, founder, business)
    plans = (await founder.get(b(business, "/success/onboarding"))).json()["items"]
    assert plans[0]["customer_name"] == contact["name"] and plans[0]["deal_title"] == project.name
    assert plans[0]["started_on"]
    found = (await founder.get(b(business, f"/ops/lookup/{plans[0]['id']}"))).json()
    assert found["kind"] == "customer_onboarding"

    assert (await founder.get(b(business, "/success/health"))).json()["items"] == []
    async with services.db.tenant(uuid.UUID(business["id"])) as s:  # the won deal's invoice went out: a paying customer
        await s.execute(update(Invoice).values(status="sent"))
    asked = await founder.post(b(business, "/success/check"))
    assert asked.status_code == 202 and asked.json()["status"] == "queued"
    again = await founder.post(b(business, "/success/check"))
    assert again.json()["job_id"] == asked.json()["job_id"]  # one check at a time: the second ask joins the first
    await Worker(services).run_until_idle()
    later = await founder.post(b(business, "/success/check"))
    assert later.json()["job_id"] != asked.json()["job_id"]  # once it has run, asking again really checks again
    await Worker(services).run_until_idle()
    health = (await founder.get(b(business, "/success/health"))).json()["items"]
    assert health and all("customer_name" in h and "alert_decision_id" in h and h["checked_at"] for h in health)
    assert any(h["customer_name"] == contact["name"] for h in health)
    renewals = (await founder.get(b(business, "/success/renewals"))).json()["items"]
    assert all("customer_name" in r and "contract_title" in r for r in renewals)
    gaps = (await founder.get(b(business, "/success/article-gaps"))).json()["items"]
    assert all("decision_id" in g for g in gaps)


async def test_a_covered_gap_no_longer_hides_the_next_most_asked_question(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    """Five questions kept coming back and each got its article. A sixth must still be found."""
    bid = uuid.UUID(business["id"])

    async def asked(topic: str) -> None:
        async with services.db.tenant(bid) as s:
            for _ in range(3):
                s.add(Ticket(business_id=bid, subject=topic, body="x", status="solved", summary=topic))

    first = ["alpha parking", "bravo permits", "charlie ferry", "delta kettle", "echo voucher"]
    for topic in first:
        await asked(topic)
    await success.weekly(services, bid)
    gaps = (await founder.get(b(business, "/success/article-gaps"))).json()["items"]
    assert len(gaps) == 5 and all(g["status"] == "open" and g["decision_id"] for g in gaps)
    for topic in first:
        made = await founder.post(b(business, "/ops/articles"), json={"title": topic, "body": f"About {topic}."})
        assert made.status_code == 201
    await success.daily(services, bid)
    gaps = (await founder.get(b(business, "/success/article-gaps"))).json()["items"]
    assert all(g["status"] == "closed" and g["article_id"] for g in gaps)

    await asked("foxtrot grinder")
    await success.weekly(services, bid)
    gaps = (await founder.get(b(business, "/success/article-gaps"))).json()["items"]
    sixth = [g for g in gaps if g["status"] == "open"]
    assert len(gaps) == 6 and [g["topic"] for g in sixth] == ["foxtrot grinder"]
