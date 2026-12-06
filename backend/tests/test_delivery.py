"""Delivery: a quality gate on milestones with rework counted, capacity less leave, a job's margin from the records,
and purchase orders that ask first, become bills when delivered and are chased when late."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import today_in
from projectx.modules.ops import delivery
from projectx.modules.ops.models import Project, Task
from projectx.modules.people.models import LeaveRequest
from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b
from tests.test_ops import _deal


async def _project(services: Services, founder: Any, business: dict[str, Any]) -> tuple[Project, list[Task]]:
    await _deal(founder, business)
    await Worker(services).run_until_idle()
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        project = (await s.execute(select(Project))).scalar_one()
        tasks = list((await s.execute(select(Task).order_by(Task.position))).scalars())
    return project, tasks


async def test_quality_gate_rework_time_and_the_jobs_margin(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    project, tasks = await _project(services, founder, business)
    put = await founder.put(
        b(business, "/ops/delivery-settings"),
        json={"quality_gate": True, "quality_checklist": ["Matches the brief", "Second pair of eyes"]},
    )
    assert put.status_code == 200
    emp = await founder.post(
        b(business, "/people/employees"),
        json={
            "name": "Lena Park",
            "email": "lena@example.com",
            "role": "Producer",
            "start_date": "2026-01-05",
            "monthly_salary_minor": 160_000,
        },
    )
    eid = emp.json()["id"]
    logged = await founder.post(
        b(business, "/ops/time"), json={"project_id": str(project.id), "employee_id": eid, "minutes": 600}
    )
    assert logged.status_code == 201
    nobody = await founder.post(b(business, "/ops/time"), json={"project_id": str(project.id), "minutes": 60})
    assert nobody.status_code == 422

    milestones = [t for t in tasks if t.milestone] or tasks[-1:]
    async with services.db.tenant(bid) as s:
        await s.execute(update(Task).where(Task.id == milestones[0].id).values(milestone=True))
        await s.execute(update(Task).where(Task.id != milestones[0].id).values(milestone=False))
    for t in tasks:
        if t.id != milestones[0].id:
            assert (await founder.post(b(business, f"/ops/tasks/{t.id}/done"))).status_code == 200
    gated = await founder.post(b(business, f"/ops/tasks/{milestones[0].id}/done"))
    assert gated.status_code == 409

    partial = await founder.post(
        b(business, f"/ops/tasks/{milestones[0].id}/quality"), json={"results": {"Matches the brief": True}}
    )
    assert partial.status_code == 422
    failed = await founder.post(
        b(business, f"/ops/tasks/{milestones[0].id}/quality"),
        json={
            "results": {"Matches the brief": True, "Second pair of eyes": False},
            "notes": {"Second pair of eyes": "Typos"},
        },
    )
    assert failed.json()["passed"] is False
    assert (await founder.post(b(business, f"/ops/tasks/{milestones[0].id}/done"))).status_code == 409
    ok = await founder.post(
        b(business, f"/ops/tasks/{milestones[0].id}/quality"),
        json={"results": {"Matches the brief": True, "Second pair of eyes": True}},
    )
    assert ok.json()["passed"] is True
    assert (await founder.post(b(business, f"/ops/tasks/{milestones[0].id}/done"))).status_code == 200
    await Worker(services).run_until_idle()

    margin = (await founder.get(b(business, f"/ops/projects/{project.id}/margin"))).json()
    assert margin["time_cost_minor"] == 600 * (160_000 // 160) // 60
    assert margin["rework"] == 1 and margin["revenue_minor"] > 0
    assert margin["margin_minor"] == margin["revenue_minor"] - margin["time_cost_minor"] - margin["other_cost_minor"]
    cockpit = (await founder.get(b(business, "/cockpit"))).json()
    assert cockpit is not None


async def test_capacity_takes_off_leave_and_flags_overbooking(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    project, _ = await _project(services, founder, business)
    emp = await founder.post(
        b(business, "/people/employees"),
        json={
            "name": "Omar Ali",
            "email": "omar@example.com",
            "role": "Editor",
            "start_date": "2026-01-05",
            "monthly_salary_minor": 100_000,
        },
    )
    eid = uuid.UUID(emp.json()["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        week = delivery.monday(today_in(biz.timezone)) + timedelta(days=7)
        s.add(
            LeaveRequest(
                business_id=bid,
                employee_id=eid,
                start_date=week,
                end_date=week + timedelta(days=1),
                days=2,
                kind="annual",
                status="approved",
            )
        )
    cap = (await founder.get(b(business, f"/ops/capacity?week={week.isoformat()}"))).json()["people"]
    omar = next(p for p in cap if p["employee_id"] == str(eid))
    assert omar["available_hours"] == 24 and omar["planned_hours"] == 0
    plan = await founder.put(
        b(business, "/ops/capacity/plan"),
        json={"employee_id": str(eid), "project_id": str(project.id), "week": week.isoformat(), "hours": 30},
    )
    assert plan.json()["overbooked"] is True and plan.json()["free_hours"] == -6


async def test_purchase_orders_ask_first_become_bills_and_get_chased(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    v = await founder.post(b(business, "/ops/vendors"), json={"name": "PrintCo", "email": "orders@printco.example"})
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        today = today_in(biz.timezone)
    po = await founder.post(
        b(business, "/ops/purchase-orders"),
        json={
            "vendor_id": v.json()["id"],
            "description": "500 brochures",
            "amount_minor": 30_000,
            "due_on": (today + timedelta(days=3)).isoformat(),
        },
    )
    assert po.status_code == 201 and po.json()["status"] == "draft"
    early = await founder.post(
        b(business, f"/ops/purchase-orders/{po.json()['id']}/delivered"), json={"invoice_ref": "P1"}
    )
    assert early.status_code == 409
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    assert (
        await founder.post(b(business, f"/decisions/{po.json()['decision_id']}/approve"), json={})
    ).status_code == 200
    await Worker(services).run_until_idle()
    assert any(m["to"] == "orders@printco.example" for m in services.sent_emails[before:])  # type: ignore[attr-defined]

    async with services.db.tenant(bid) as s:
        await s.execute(update(delivery.PurchaseOrder).values(due_on=today - timedelta(days=1)))
    await delivery.daily(services, bid)
    await delivery.daily(services, bid)
    await Worker(services).run_until_idle()
    chases = [m for m in services.sent_emails[before:] if "checking in" in m["subject"]]  # type: ignore[attr-defined]
    assert len(chases) == 1

    done = await founder.post(
        b(business, f"/ops/purchase-orders/{po.json()['id']}/delivered"), json={"invoice_ref": "P-77"}
    )
    assert done.json()["status"] == "delivered" and done.json()["bill_id"]
    bills = (await founder.get(b(business, "/finance/bills"))).json()["items"]
    assert [(x["supplier"], x["amount_minor"]) for x in bills] == [("PrintCo", 30_000)]
