"""The incident register and the weekly reviews."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select, tuple_

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.spine import incidents
from projectx.spine.billing.plans import entitlements
from projectx.spine.brain.review import WeeklyReview, hold
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["incidents and reviews"])


@router.get("/incidents")
async def list_incidents(
    ctx: BusinessDep,
    status: str | None = None,
    module: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Latest first. `open_count` is how many are open in all, however many this answer holds."""
    n = clamp_limit(limit)
    row = incidents.Incident
    q = select(row)
    if status:
        q = q.where(row.status == status)
    if module:
        q = q.where(row.module == module)
    if cursor:
        q = q.where(tuple_(row.occurred_at, row.id) < decode_cursor(cursor))
    rows = list((await ctx.session.execute(q.order_by(row.occurred_at.desc(), row.id.desc()).limit(n + 1))).scalars())
    more, rows = len(rows) > n, rows[:n]
    return {
        "items": [incidents.view(i) for i in rows],
        "next_cursor": encode_cursor(rows[-1].occurred_at, rows[-1].id) if more else None,
        "open_count": await ctx.session.scalar(select(func.count()).select_from(row).where(row.status == "open")),
    }


class ReportIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    module: str = Field(min_length=2, max_length=40)
    severity: float = Field(ge=0, le=1)  # a missed filing is 1; a wrong name in an email far less
    rescued: bool = False  # you had to finish the work yourself
    action_type: str | None = Field(default=None, max_length=100)


@router.post("/incidents", status_code=201)
async def report(body: ReportIn, ctx: EditorDep) -> dict[str, Any]:
    i = await incidents.report(
        ctx.session,
        ctx.business_id,
        ctx.user.id,
        title=body.title,
        module=body.module,
        severity=body.severity,
        rescued=body.rescued,
        action_type=body.action_type,
    )
    return incidents.view(i)


@router.get("/incidents/{incident_id}")
async def get_incident(incident_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    i = await ctx.session.get(incidents.Incident, incident_id)
    if i is None:
        raise NotFound("Incident not found")
    return incidents.view(i)


class CloseIn(BaseModel):
    cause: str = Field(min_length=3, max_length=4000)
    fix: str = Field(min_length=3, max_length=4000)
    rescued: bool | None = None


@router.post("/incidents/{incident_id}/close")
async def close(incident_id: uuid.UUID, body: CloseIn, ctx: EditorDep) -> dict[str, Any]:
    i = await incidents.close(
        ctx.session, ctx.business_id, incident_id, ctx.user.id, cause=body.cause, fix=body.fix, rescued=body.rescued
    )
    return incidents.view(i)


class IncidentSettings(BaseModel):
    mistakes_become_posts: bool


@router.put("/incidents-settings")
async def settings(body: IncidentSettings, ctx: OwnerDep) -> dict[str, Any]:
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "incidents": body.model_dump()}
    await append(
        ctx.session,
        business_id=ctx.business_id,
        type="spine.policy.updated",
        actor=Actor.user(ctx.user.id),
        data={"fields": ["incidents"]},
    )
    return body.model_dump()


@router.get("/brain/reviews")
async def reviews(ctx: BusinessDep, limit: int = 12) -> dict[str, Any]:
    rows = await ctx.session.execute(
        select(WeeklyReview.week, WeeklyReview.created_at)
        .order_by(WeeklyReview.week.desc())
        .limit(max(1, min(limit, 104)))
    )
    return {"items": [{"week": w, "created_at": c.isoformat()} for w, c in rows.all()]}


@router.post("/brain/reviews", status_code=201)
async def hold_now(ctx: EditorDep) -> dict[str, Any]:
    await incidents.sweep(ctx.session, ctx.business_id, utcnow())
    row = await hold(ctx.session, ctx.business_id, float(entitlements(ctx.business).price_usd_month), utcnow())
    return row.body


@router.get("/brain/reviews/{week}")
async def get_review(week: str, ctx: BusinessDep) -> dict[str, Any]:
    row = await ctx.session.scalar(select(WeeklyReview).where(WeeklyReview.week == week))
    if row is None:
        raise NotFound("No review for that week")
    return row.body
