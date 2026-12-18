"""Customer success: health, renewals, customer onboarding and help-article gaps."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.modules.ops import success

router = APIRouter(prefix="/api/v1/b/{business_id}/success", tags=["customer success"])


@router.get("/health")
async def health(ctx: BusinessDep, band: str | None = None) -> dict[str, Any]:
    q = select(success.CustomerHealth).order_by(success.CustomerHealth.score)
    if band:
        q = q.where(success.CustomerHealth.band == band)
    return {
        "items": [
            {
                "contact_id": str(h.contact_id),
                "score": h.score,
                "band": h.band,
                "reasons": h.reasons,
                "status": h.status,
                "alert_open": h.alert_open,
            }
            for h in (await ctx.session.execute(q)).scalars()
        ]
    }


@router.get("/renewals")
async def renewals(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(success.Renewal).order_by(success.Renewal.ends_on, success.Renewal.id))
    return {
        "items": [
            {
                "id": str(r.id),
                "contract_id": str(r.contract_id),
                "ends_on": r.ends_on.isoformat(),
                "value_minor": r.value_minor,
                "currency": r.currency,
                "status": r.status,
                "quote_id": str(r.quote_id) if r.quote_id else None,
                "upsell": r.upsell,
            }
            for r in rows.scalars()
        ]
    }


@router.get("/onboarding")
async def onboarding(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(success.CustomerOnboarding).order_by(success.CustomerOnboarding.started_on))
    return {
        "items": [
            {"id": str(o.id), "deal_id": str(o.deal_id), "status": o.status, "steps": o.steps} for o in rows.scalars()
        ]
    }


@router.post("/onboarding/{onboarding_id}/steps/{key}")
async def tick(onboarding_id: uuid.UUID, key: str, ctx: EditorDep) -> dict[str, Any]:
    ob = await ctx.session.get(success.CustomerOnboarding, onboarding_id, with_for_update=True)
    if ob is None:
        raise NotFound("Onboarding not found")
    ob = await success.tick_onboarding(ctx.session, ctx.business_id, ob, key, str(ctx.user.id))
    return {"id": str(ob.id), "status": ob.status, "steps": ob.steps}


@router.get("/article-gaps")
async def gaps(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(success.ArticleGap).order_by(success.ArticleGap.tickets.desc()))
    return {
        "items": [
            {
                "id": str(g.id),
                "topic": g.topic,
                "tickets": g.tickets,
                "status": g.status,
                "article_id": str(g.article_id) if g.article_id else None,
            }
            for g in rows.scalars()
        ]
    }
