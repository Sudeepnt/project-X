"""What the People screens read beside the rows themselves: a person's name next to their id, a cursor for the
lists that grow, and what kind of record an id is."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.pagination import decode_cursor, encode_cursor
from projectx.modules.people import hiring, hr
from projectx.modules.people.models import Employee, LeaveRequest, PayrollRun


async def names(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """Employee names by id, so a list can say who a row is about."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await session.execute(select(Employee.id, Employee.name).where(Employee.id.in_(wanted)))
    return {row[0]: row[1] for row in rows.all()}


def day_cursor(day: date, row_id: uuid.UUID) -> str:
    return encode_cursor(datetime.combine(day, time.min, tzinfo=UTC), row_id)


def read_day_cursor(cursor: str) -> tuple[date, uuid.UUID]:
    ts, row_id = decode_cursor(cursor)
    return ts.date(), row_id


def stamp_cursor(ts: datetime, row_id: uuid.UUID) -> str:
    return encode_cursor(ts, row_id)


def read_stamp_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    return decode_cursor(cursor)


async def what_is(session: AsyncSession, record_id: uuid.UUID) -> dict[str, Any] | None:
    """Which kind of People record an id names, so a link that carries only the id finds its screen."""
    kinds: tuple[tuple[str, Any], ...] = (
        ("employee", Employee),
        ("opening", hiring.Opening),
        ("candidate", hiring.Candidate),
        ("leave_request", LeaveRequest),
        ("payroll_run", PayrollRun),
        ("expense_claim", hr.ExpenseClaim),
        ("contractor", hr.Contractor),
        ("hr_policy", hr.Policy),
        ("performance_review", hr.PerformanceReview),
        ("checklist", hr.Checklist),
        ("course", hr.Course),
        ("enrollment", hr.Enrollment),
    )
    for kind, model in kinds:
        row = await session.get(model, record_id)
        if row is None:
            continue
        out: dict[str, Any] = {"kind": kind, "id": str(record_id)}
        if kind == "candidate":
            if row.erased_at is not None:
                return None
            out["opening_id"] = str(row.opening_id)
        if kind in ("leave_request", "expense_claim", "performance_review", "checklist", "enrollment"):
            out["employee_id"] = str(row.employee_id) if row.employee_id else None
        return out
    return None
