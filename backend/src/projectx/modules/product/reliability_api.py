"""Monitors, bugs and product analytics."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AdminDep, BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import today_in
from projectx.modules.product import reliability as r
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
    rows = list((await ctx.session.execute(select(r.Monitor).order_by(r.Monitor.name))).scalars())
    return {
        "items": [
            {
                "id": str(m.id),
                "name": m.name,
                "url": m.url,
                "status": m.status,
                "down_since": m.down_since.isoformat() if m.down_since else None,
                "uptime_30d": await r.uptime(ctx.session, m.id),
            }
            for m in rows
        ]
    }


@router.delete("/monitors/{monitor_id}")
async def stop_monitor(monitor_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    m = await ctx.session.get(r.Monitor, monitor_id, with_for_update=True)
    if m is None:
        raise NotFound("Monitor not found")
    m.active = False
    return {"stopped": True}


@router.get("/bugs")
async def bugs(ctx: BusinessDep) -> dict[str, Any]:
    from projectx.modules.product.models import Item

    await r.triage_bugs(ctx.session, ctx.business, today_in(ctx.business.timezone))
    rows = await ctx.session.execute(
        select(r.BugInfo, Item).join(Item, Item.id == r.BugInfo.item_id).order_by(r.BugInfo.fix_by)
    )
    return {
        "items": [
            {
                "item_id": str(i.id),
                "title": i.title,
                "severity": b.severity,
                "fix_by": b.fix_by.isoformat(),
                "overdue": b.flagged_at is not None and b.fixed_at is None,
                "days_to_fix": b.days_to_fix,
            }
            for b, i in rows.all()
        ]
    }


class SeverityIn(BaseModel):
    severity: str = Field(pattern="^(critical|high|normal|low)$")


@router.put("/bugs/{item_id}")
async def severity(item_id: uuid.UUID, body: SeverityIn, ctx: EditorDep) -> dict[str, Any]:
    info = await r.set_severity(ctx.session, item_id, body.severity)
    return {"item_id": str(item_id), "severity": info.severity, "fix_by": info.fix_by.isoformat()}


@router.get("/analytics/key")
async def key(ctx: AdminDep, rotate: bool = False) -> dict[str, Any]:
    return {"key": await r.ingest_key(ctx.session, ctx.business_id, rotate=rotate)}


class FunnelIn(BaseModel):
    funnel: list[str] = Field(min_length=1, max_length=10)


@router.put("/analytics/funnel")
async def funnel(body: FunnelIn, ctx: AdminDep) -> dict[str, Any]:
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "analytics": {"funnel": body.funnel}}
    return body.model_dump()


@router.get("/analytics")
async def analytics(ctx: BusinessDep) -> dict[str, Any]:
    return await r.compute(ctx.session, ctx.business, today_in(ctx.business.timezone))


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
