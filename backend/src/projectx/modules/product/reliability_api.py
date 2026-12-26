"""Monitors, bugs and product analytics."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from projectx.api.deps import AdminDep, BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import today_in
from projectx.modules.product import reliability as r
from projectx.modules.product.models import Item
from projectx.spine.safe_fetch import _check_url
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/product", tags=["product"])
public_router = APIRouter(prefix="/api/v1/public", tags=["public"])


class MonitorIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=8, max_length=500)
    every_minutes: int = Field(default=5, ge=1, le=60)
    expect_text: str | None = Field(default=None, max_length=200)


@router.post("/monitors", status_code=201)
async def add_monitor(body: MonitorIn, ctx: EditorDep) -> dict[str, Any]:
    _check_url(body.url)
    m = r.Monitor(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(m)
    await ctx.session.flush()
    return {"id": str(m.id), "status": m.status}


@router.get("/monitors")
async def monitors(ctx: BusinessDep) -> dict[str, Any]:
    return {"items": await r.monitors_view(ctx.session)}


@router.delete("/monitors/{monitor_id}")
async def stop_monitor(monitor_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    m = await ctx.session.get(r.Monitor, monitor_id, with_for_update=True)
    if m is None:
        raise NotFound("Monitor not found")
    m.active = False
    return {"stopped": True}


@router.get("/bugs")
async def bugs(ctx: BusinessDep, show: Literal["all", "open", "fixed"] = "all") -> dict[str, Any]:
    """`open` is what still has to be fixed, soonest first; `fixed` is what went out, latest first."""
    await r.triage_bugs(ctx.session, ctx.business, today_in(ctx.business.timezone))
    q = select(r.BugInfo, Item).join(Item, Item.id == r.BugInfo.item_id).where(Item.kind == "bug")
    if show == "open":
        q = q.where(Item.status.in_(r.OPEN), r.BugInfo.fixed_at.is_(None))
    elif show == "fixed":
        q = q.where(r.BugInfo.fixed_at.is_not(None))
    rows = await ctx.session.execute(
        q.order_by(r.BugInfo.fixed_at.desc() if show == "fixed" else r.BugInfo.fix_by, Item.id)
    )
    return {"items": [{"item_id": str(i.id), "title": i.title, "status": i.status, **bug_view(b, i)} for b, i in rows]}


def bug_view(b: r.BugInfo, i: Item) -> dict[str, Any]:
    return {
        "severity": b.severity,
        "fix_by": b.fix_by.isoformat(),
        "overdue": b.flagged_at is not None and b.fixed_at is None and i.status in r.OPEN,
        "days_to_fix": b.days_to_fix,
        "reported_at": i.created_at.isoformat(),
    }


class SeverityIn(BaseModel):
    severity: str = Field(pattern="^(critical|high|normal|low)$")


@router.put("/bugs/{item_id}")
async def severity(item_id: uuid.UUID, body: SeverityIn, ctx: EditorDep) -> dict[str, Any]:
    info = await r.set_severity(ctx.session, item_id, body.severity)
    return {"item_id": str(item_id), "severity": info.severity, "fix_by": info.fix_by.isoformat()}


@router.get("/analytics/key")
async def key(ctx: AdminDep) -> dict[str, Any]:
    return {"key": await r.ingest_key(ctx.session, ctx.business_id)}


@router.post("/analytics/key", status_code=201)
async def new_key(ctx: AdminDep) -> dict[str, Any]:
    """A new key; the old one stops at once. A write, never a GET: a link or a page being fetched ahead of a click
    must not be able to cut the business's product off."""
    return {"key": await r.ingest_key(ctx.session, ctx.business_id, rotate=True)}


class FunnelIn(BaseModel):
    funnel: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]] = Field(
        min_length=1, max_length=10
    )


@router.put("/analytics/funnel")
async def funnel(body: FunnelIn, ctx: AdminDep) -> dict[str, Any]:
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "analytics": {"funnel": body.funnel}}
    return body.model_dump()


@router.get("/analytics")
async def analytics(ctx: BusinessDep) -> dict[str, Any]:
    today = today_in(ctx.business.timezone)
    return {
        **await r.compute(ctx.session, ctx.business, today),
        "events": await r.seen_events(ctx.session, today),
    }


class EventIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    user: str = Field(min_length=1, max_length=200)
    at: datetime | None = None
    props: dict[str, Any] = Field(default_factory=dict)


class BatchIn(BaseModel):
    events: list[EventIn] = Field(min_length=1, max_length=500)


@public_router.post("/analytics/{key}")
async def ingest(key: str, body: BatchIn, request: Request) -> dict[str, Any]:
    n = await r.ingest(request.app.state.services, key, [e.model_dump() for e in body.events])
    return {"accepted": n}
