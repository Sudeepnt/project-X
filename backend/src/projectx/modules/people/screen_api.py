"""What the People screen reads that the first routes left out: the lists behind every form (freelancers, courses),
a rule's own text, a names-only list of the team for members who may not see pay, and what kind of record an id
is. Reads, plus one edit: a freelancer's details. Nothing here touches pay."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, tuple_

from projectx.api.deps import AdminDep, BusinessDep
from projectx.kernel.errors import NotFound
from projectx.kernel.pagination import clamp_limit
from projectx.modules.people import hr, views
from projectx.modules.people import service as people
from projectx.modules.people.models import Employee

router = APIRouter(prefix="/api/v1/b/{business_id}/people", tags=["people"])


@router.get("/records/{record_id}")
async def record(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """What an id names (an employee, an opening, a candidate, ...). Only the kind and the ids it hangs from."""
    found = await views.what_is(ctx.session, record_id)
    if found is None:
        raise NotFound("Nothing in People has this address")
    return found


@router.get("/directory")
async def directory(ctx: BusinessDep) -> dict[str, Any]:
    """Who is on the team, for any member: names, jobs and teams. No pay, no email, no dates."""
    rows = await ctx.session.execute(
        select(Employee).where(Employee.status != "left").order_by(Employee.name, Employee.id)
    )
    return {
        "items": [
            {"id": str(e.id), "name": e.name, "role": e.role, "team": e.team, "status": e.status}
            for e in rows.scalars()
        ]
    }


# ---------------------------------------------------------------- freelancers


def _contractor(c: hr.Contractor) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "name": c.name,
        "email": c.email,
        "currency": c.currency,
        "rate_minor": c.rate_minor,
        "status": c.status,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


@router.get("/contractors")
async def contractors(
    ctx: AdminDep, status: str | None = None, cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    n = clamp_limit(limit)
    q = select(hr.Contractor)
    if status:
        q = q.where(hr.Contractor.status.in_(status.split(",")))
    if cursor:
        q = q.where(tuple_(hr.Contractor.created_at, hr.Contractor.id) < views.read_stamp_cursor(cursor))
    rows = list(
        (
            await ctx.session.execute(q.order_by(hr.Contractor.created_at.desc(), hr.Contractor.id.desc()).limit(n + 1))
        ).scalars()
    )
    more, rows = len(rows) > n, rows[:n]
    return {
        "items": [_contractor(c) for c in rows],
        "next_cursor": views.stamp_cursor(rows[-1].created_at, rows[-1].id) if more else None,
    }


@router.get("/contractors/invoices")
async def contractor_invoices(
    ctx: AdminDep, contractor_id: uuid.UUID | None = None, cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    """The invoices recorded for freelancers, latest due first: each is a bill, with the card that asks before
    it is paid."""
    from projectx.modules.finance.models import Bill

    n = clamp_limit(limit)
    q = select(Bill).where(Bill.category == "contractor", Bill.source_key.like("contractor:%"))
    if contractor_id:
        q = q.where(Bill.source_key.like(f"contractor:{contractor_id}:%"))
    if cursor:
        q = q.where(tuple_(Bill.due_date, Bill.id) < views.read_day_cursor(cursor))
    rows = list((await ctx.session.execute(q.order_by(Bill.due_date.desc(), Bill.id.desc()).limit(n + 1))).scalars())
    more, rows = len(rows) > n, rows[:n]
    out = []
    for bill in rows:
        _, who, reference = [*bill.source_key.split(":", 2), "", ""][:3]
        out.append(
            {
                "bill_id": str(bill.id),
                "contractor_id": who or None,
                "contractor_name": bill.supplier,
                "reference": reference,
                "amount_minor": bill.amount_minor,
                "currency": bill.currency,
                "due_date": bill.due_date.isoformat(),
                "status": bill.status,
                "decision_id": str(bill.decision_id) if bill.decision_id else None,
                "paid_at": bill.paid_at.isoformat() if bill.paid_at else None,
            }
        )
    return {"items": out, "next_cursor": views.day_cursor(rows[-1].due_date, rows[-1].id) if more else None}


class ContractorEdit(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr | Literal[""] = ""
    rate_minor: int | None = Field(default=None, gt=0, le=people.MAX_PAY_MINOR)
    active: bool = True


@router.put("/contractors/{contractor_id}")
async def edit_contractor(contractor_id: uuid.UUID, body: ContractorEdit, ctx: AdminDep) -> dict[str, Any]:
    """Correct a freelancer's details, or stop working with them (no more invoices can be recorded)."""
    c = await ctx.session.get(hr.Contractor, contractor_id, with_for_update=True)
    if c is None:
        raise NotFound("Contractor not found")
    c.name, c.email, c.rate_minor = body.name.strip(), str(body.email).strip().lower(), body.rate_minor
    c.status = "active" if body.active else "ended"
    await ctx.session.flush()
    return _contractor(c)


# ---------------------------------------------------------------- training and team rules


@router.get("/courses")
async def courses(ctx: AdminDep) -> dict[str, Any]:
    """Every course, with how many people have it and how many finished."""
    counts = {
        course_id: (int(total), int(done))
        for course_id, total, done in await ctx.session.execute(
            select(hr.Enrollment.course_id, func.count(), func.count(hr.Enrollment.completed_at)).group_by(
                hr.Enrollment.course_id
            )
        )
    }
    rows = await ctx.session.execute(select(hr.Course).order_by(hr.Course.created_at.desc(), hr.Course.id.desc()))
    return {
        "items": [
            {
                "id": str(c.id),
                "title": c.title,
                "url": c.url,
                "required_for": c.required_for,
                "due_days": c.due_days,
                "enrolled": counts.get(c.id, (0, 0))[0],
                "done": counts.get(c.id, (0, 0))[1],
            }
            for c in rows.scalars()
        ]
    }


@router.get("/policies/{policy_id}")
async def policy(policy_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """One team rule with its text, for anyone on the team to read."""
    p = await ctx.session.get(hr.Policy, policy_id)
    if p is None or p.status != "active":
        raise NotFound("Policy not found")
    acks = await ctx.session.execute(
        select(hr.Acknowledgement.employee_id, hr.Acknowledgement.acknowledged_at).where(
            hr.Acknowledgement.policy_id == p.id, hr.Acknowledgement.version == p.version
        )
    )
    return {
        "id": str(p.id),
        "title": p.title,
        "body": p.body,
        "version": p.version,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
        "acknowledged": [{"employee_id": str(i), "at": at.isoformat()} for i, at in acks.all()],
    }
