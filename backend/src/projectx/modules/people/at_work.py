"""What the people side has going on now and next, for the live view. Who applied, and reviews, are for the owner and
admins only, as on their own screens."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.people.hiring import OPEN_STAGES, Candidate, Opening
from projectx.modules.people.hr import Checklist, ExpenseClaim, PerformanceReview
from projectx.modules.people.models import Employee, LeaveRequest, PayrollRun
from projectx.spine.brain.words import count
from projectx.spine.modules import WorkItem

EACH = 12
AHEAD = timedelta(days=30)


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    out: list[WorkItem] = []
    today = now.date()
    openings = await session.execute(
        select(Opening, func.count(Candidate.id))
        .outerjoin(
            Candidate,
            (Candidate.opening_id == Opening.id) & Candidate.stage.in_(OPEN_STAGES) & Candidate.erased_at.is_(None),
        )
        .where(Opening.business_id == business_id, Opening.status == "open")
        .group_by(Opening.id)
        .order_by(Opening.opened_on)
        .limit(EACH)
    )
    for o, n in openings.tuples():
        out.append(
            WorkItem(
                key=f"opening:{o.id}",
                agent="people.hiring",
                title=f"Hiring: {o.title}",
                plain="A job opening",
                step=f"{count(n, 'person', 'people')} in the running" if n else "Nobody has applied yet",
                at=o.opened_on,
            )
        )
    if private:
        for c in await session.scalars(
            select(Candidate)
            .where(Candidate.business_id == business_id, Candidate.interview_at > now, Candidate.erased_at.is_(None))
            .order_by(Candidate.interview_at)
            .limit(EACH)
        ):
            out.append(
                WorkItem(
                    key=f"candidate:{c.id}",
                    agent="people.hiring",
                    title=f"Interview with {c.name}",
                    plain="An interview",
                    step="On the calendar",
                    column="next",
                    at=c.interview_at,
                    when="starts",
                )
            )
        for r, name in (
            await session.execute(
                select(PerformanceReview, Employee.name)
                .join(Employee, Employee.id == PerformanceReview.employee_id)
                .where(
                    PerformanceReview.business_id == business_id,
                    PerformanceReview.status == "open",
                    PerformanceReview.due_date < today + AHEAD,
                )
                .order_by(PerformanceReview.due_date)
                .limit(EACH)
            )
        ).tuples():
            out.append(
                WorkItem(
                    key=f"review:{r.id}",
                    agent="people.reviews",
                    title=f"{name}'s review",
                    plain="A review of someone's work",
                    step="To be written by a person",
                    column="next",
                    at=r.due_date,
                    when="due",
                    late=r.due_date < today,
                )
            )
        for p in await session.scalars(
            select(PayrollRun)
            .where(PayrollRun.business_id == business_id, PayrollRun.status.in_(("draft", "approved")))
            .order_by(PayrollRun.pay_date)
            .limit(EACH)
        ):
            out.append(
                WorkItem(
                    key=f"payroll_run:{p.id}",
                    agent="people.payroll",
                    title=f"Pay for {p.period}",
                    plain="A pay run",
                    step="Approved, to be paid" if p.status == "approved" else "Worked out, waits for a yes",
                    column="working" if p.status == "approved" else "needs_you",
                    at=p.pay_date,
                    when="due",
                    late=p.pay_date < today,
                )
            )
    lists = await session.execute(
        select(Checklist, Employee.name)
        .join(Employee, Employee.id == Checklist.employee_id)
        .where(Checklist.business_id == business_id, Checklist.status == "open")
        .order_by(Checklist.created_at)
        .limit(EACH)
    )
    for c_list, name in lists.tuples():
        joining = c_list.kind == "onboarding"
        done = sum(1 for s in c_list.steps if isinstance(s, dict) and s.get("done_at"))
        out.append(
            WorkItem(
                key=f"checklist:{c_list.id}",
                agent="people.onboarding" if joining else "people.offboarding",
                title=f"{name} is {'joining' if joining else 'leaving'}",
                plain="Someone is joining" if joining else "Someone is leaving",
                step=f"{done} of {count(len(c_list.steps), 'step', 'steps')} done" if c_list.steps else "Started",
                at=c_list.created_at,
                done=done if c_list.steps else None,
                of=len(c_list.steps) or None,
            )
        )
    away = await session.execute(
        select(LeaveRequest, Employee.name)
        .join(Employee, Employee.id == LeaveRequest.employee_id)
        .where(
            LeaveRequest.business_id == business_id,
            LeaveRequest.status == "approved",
            LeaveRequest.end_date >= today,
            LeaveRequest.start_date < today + AHEAD,
        )
        .order_by(LeaveRequest.start_date)
        .limit(EACH)
    )
    for leave, name in away.tuples():
        gone = leave.start_date <= today
        out.append(
            WorkItem(
                key=f"leave:{leave.id}",
                agent="people.leave",
                title=f"{name} is away",
                plain="Someone is away",
                step=f"{count(leave.days, 'working day', 'working days')}",
                column="working" if gone else "next",
                at=leave.end_date if gone else leave.start_date,
                when="due" if gone else "starts",
            )
        )
    for claim in await session.scalars(
        select(ExpenseClaim)
        .where(ExpenseClaim.business_id == business_id, ExpenseClaim.status.in_(("submitted", "approved")))
        .order_by(ExpenseClaim.created_at)
        .limit(EACH)
    ):
        asked = claim.status == "submitted"
        out.append(
            WorkItem(
                key=f"claim:{claim.id}",
                agent="people.claims",
                title=claim.description[:120],
                plain="Someone wants money back",
                step="Waits for a yes" if asked else "Approved, to be paid back",
                column="needs_you" if asked else "working",
                at=claim.created_at,
            )
        )
    return out
