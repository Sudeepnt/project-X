"""Customer success: health, renewals, customer onboarding and help-article gaps."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.modules.ops import success
from projectx.modules.ops.views import customer_names, deal_names

router = APIRouter(prefix="/api/v1/b/{business_id}/success", tags=["customer success"])


@router.get("/health")
async def health(ctx: BusinessDep, band: str | None = None) -> dict[str, Any]:
    q = select(success.CustomerHealth).order_by(success.CustomerHealth.score)
    if band:
        q = q.where(success.CustomerHealth.band == band)
    rows = list((await ctx.session.execute(q)).scalars())
    names = await customer_names(ctx.session, [h.contact_id for h in rows])
    return {
        "items": [
            {
                "contact_id": str(h.contact_id),
                "customer_name": names.get(h.contact_id),
                "score": h.score,
                "band": h.band,
                "reasons": h.reasons,
                "status": h.status,
                "alert_open": h.alert_open,
                "alert_decision_id": str(h.alert_decision_id) if h.alert_open and h.alert_decision_id else None,
                "checked_at": h.updated_at.isoformat() if h.updated_at else None,
            }
            for h in rows
        ]
    }


@router.get("/renewals")
async def renewals(ctx: BusinessDep) -> dict[str, Any]:
    from projectx.modules.legal.models import Contract

    found = await ctx.session.execute(select(success.Renewal).order_by(success.Renewal.ends_on, success.Renewal.id))
    rows = list(found.scalars())
    names = await customer_names(ctx.session, [r.contact_id for r in rows])
    titles: dict[uuid.UUID, str] = {}
    if rows:
        got = await ctx.session.execute(
            select(Contract.id, Contract.title).where(Contract.id.in_({r.contract_id for r in rows}))
        )
        titles = {row[0]: row[1] for row in got.all()}
    return {
        "items": [
            {
                "id": str(r.id),
                "contract_id": str(r.contract_id),
                "contract_title": titles.get(r.contract_id),
                "contact_id": str(r.contact_id) if r.contact_id else None,
                "customer_name": names.get(r.contact_id) if r.contact_id else None,
                "ends_on": r.ends_on.isoformat(),
                "value_minor": r.value_minor,
                "currency": r.currency,
                "status": r.status,
                "quote_id": str(r.quote_id) if r.quote_id else None,
                "upsell": r.upsell,
            }
            for r in rows
        ]
    }


@router.get("/onboarding")
async def onboarding(ctx: BusinessDep) -> dict[str, Any]:
    found = await ctx.session.execute(
        select(success.CustomerOnboarding).order_by(success.CustomerOnboarding.started_on)
    )
    rows = list(found.scalars())
    names = await customer_names(ctx.session, [o.contact_id for o in rows])
    deals = await deal_names(ctx.session, [o.deal_id for o in rows])
    return {
        "items": [
            {
                "id": str(o.id),
                "deal_id": str(o.deal_id),
                "deal_title": deals.get(o.deal_id),
                "contact_id": str(o.contact_id) if o.contact_id else None,
                "customer_name": names.get(o.contact_id) if o.contact_id else None,
                "started_on": o.started_on.isoformat(),
                "status": o.status,
                "steps": o.steps,
            }
            for o in rows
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
                "decision_id": str(g.decision_id) if g.decision_id else None,
            }
            for g in rows.scalars()
        ]
    }
