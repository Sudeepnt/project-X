"""People endpoints: employees, leave and payroll. Admin role: this is personal and pay data."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, tuple_

from projectx.api.deps import BusinessDep
from projectx.kernel.errors import NotFound
from projectx.kernel.pagination import clamp_limit
from projectx.kernel.time import today_in
from projectx.modules.people import service as people
from projectx.modules.people import views
from projectx.modules.people.models import Employee, LeaveRequest, PayrollRun
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.service import Actor

router = APIRouter(prefix="/api/v1/b/{business_id}/people", tags=["people"])


class HireIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    role: str = Field(min_length=1, max_length=120)
    team: str = Field(default="general", max_length=60)
    start_date: date
    monthly_salary_minor: int = Field(ge=0)
    manager_id: uuid.UUID | None = None


class LastDayIn(BaseModel):
    last_day: date


class LeaveIn(BaseModel):
    start_date: date
    end_date: date
    kind: str = Field(default="annual", pattern="^(annual|sick|unpaid|other)$")


async def _admin(ctx: BusinessDep) -> None:
    ctx.require("admin")


async def _employee(ctx: BusinessDep, employee_id: uuid.UUID) -> Employee:
    e = await ctx.session.get(Employee, employee_id, with_for_update=True)
    if e is None:
        raise NotFound("Employee not found")
    return e


@router.get("/employees")
async def employees(ctx: BusinessDep) -> dict[str, Any]:
    await _admin(ctx)
    rows = (await ctx.session.execute(select(Employee).order_by(Employee.name))).scalars()
    return {"items": [people.employee_view(e) for e in rows]}


@router.post("/employees", status_code=201)
async def hire(body: HireIn, ctx: BusinessDep) -> dict[str, Any]:
    await _admin(ctx)
    e = await people.hire(ctx.session, ctx.business, **body.model_dump(), actor=Actor.user(ctx.user.id))
    return people.employee_view(e)


@router.post("/employees/{employee_id}/last-day")
async def last_day(employee_id: uuid.UUID, body: LastDayIn, ctx: BusinessDep) -> dict[str, Any]:
    await _admin(ctx)
    e = await _employee(ctx, employee_id)
    await people.set_last_day(ctx.session, ctx.business, e, body.last_day, actor=Actor.user(ctx.user.id))
    return people.employee_view(e)


@router.post("/employees/{employee_id}/leave", status_code=201)
async def leave(employee_id: uuid.UUID, body: LeaveIn, ctx: BusinessDep) -> dict[str, Any]:
    e = await _employee(ctx, employee_id)
    if e.user_id != ctx.user.id:
        await _admin(ctx)
    req = await people.request_leave(
        ctx.session,
        ctx.business,
        e,
        start=body.start_date,
        end=body.end_date,
        kind=body.kind,
        actor=Actor.user(ctx.user.id),
    )
    return {
        "id": str(req.id),
        "days": req.days,
        "status": req.status,
        "decision_id": str(req.decision_id) if req.decision_id else None,
    }


@router.get("/leave")
async def leave_list(
    ctx: BusinessDep, employee_id: uuid.UUID | None = None, cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    """Time off asked for, latest first, with who it is for, the card that decides it, and the paid days each
    person has used this year."""
    await _admin(ctx)
    n = clamp_limit(limit)
    q = select(LeaveRequest, Decision.status).outerjoin(Decision, Decision.id == LeaveRequest.decision_id)
    if employee_id:
        q = q.where(LeaveRequest.employee_id == employee_id)
    if cursor:
        q = q.where(tuple_(LeaveRequest.start_date, LeaveRequest.id) < views.read_day_cursor(cursor))
    rows = list(
        (
            await ctx.session.execute(q.order_by(LeaveRequest.start_date.desc(), LeaveRequest.id.desc()).limit(n + 1))
        ).all()
    )
    more, rows = len(rows) > n, rows[:n]
    who = await views.names(ctx.session, (r.employee_id for r, _ in rows))
    year = today_in(ctx.business.timezone).year
    in_year = func.extract("year", LeaveRequest.start_date)
    used = await ctx.session.execute(
        select(LeaveRequest.employee_id, in_year, func.coalesce(func.sum(LeaveRequest.days), 0))
        .where(LeaveRequest.kind == "annual", LeaveRequest.status == "approved", in_year >= year)
        .group_by(LeaveRequest.employee_id, in_year)
    )
    settings = await people.settings_for(ctx.session, ctx.business_id)
    return {
        "items": [
            {
                "id": str(r.id),
                "employee_id": str(r.employee_id),
                "employee_name": who.get(r.employee_id),
                "start_date": r.start_date.isoformat(),
                "end_date": r.end_date.isoformat(),
                "days": r.days,
                "kind": r.kind,
                # a request whose card was answered no before requests were turned down by themselves
                "status": "declined" if r.status == "pending" and card in ("rejected", "expired") else r.status,
                "decision_id": str(r.decision_id) if r.decision_id else None,
                "asked_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r, card in rows
        ],
        "next_cursor": views.day_cursor(rows[-1][0].start_date, rows[-1][0].id) if more else None,
        "allowance": {
            "year": year,
            "days_per_year": settings.leave_days_per_year,
            # approved paid days, counted in the year the time off starts (as the check on a new request counts them)
            "used": [{"employee_id": str(i), "year": int(y), "days": int(d)} for i, y, d in used.all()],
        },
    }


@router.get("/payroll")
async def payroll(ctx: BusinessDep) -> dict[str, Any]:
    await _admin(ctx)
    rows = (await ctx.session.execute(select(PayrollRun).order_by(PayrollRun.period.desc()).limit(36))).scalars()
    return {"items": [people.run_view(r) for r in rows]}
