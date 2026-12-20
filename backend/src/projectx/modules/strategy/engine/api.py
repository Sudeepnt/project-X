"""The simulation engine's endpoints. Read-only apart from storing the run that was asked for."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from projectx.api.deps import BusinessDep
from projectx.kernel.time import today_in
from projectx.modules.strategy.engine import backtest as bt
from projectx.modules.strategy.engine import campaigns, converse
from projectx.modules.strategy.engine import run as engine_run
from projectx.modules.strategy.engine.campaigns import CampaignChange
from projectx.modules.strategy.engine.montecarlo import Goal, Spec
from projectx.modules.strategy.engine.seasonality import shape

router = APIRouter(prefix="/api/v1/b/{business_id}/strategy/engine", tags=["simulation engine"])


class AskIn(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


class CampaignWhatIf(BaseModel):
    changes: list[CampaignChange] = Field(min_length=1, max_length=10)
    months: int | None = Field(default=None, ge=1, le=36, description="leave out: the goal's deadline, else 6")
    goals: list[Goal] | None = Field(default=None, max_length=10, description="leave out: the active growth goal")


@router.get("/defaults")
async def defaults(ctx: BusinessDep) -> dict[str, Any]:
    """The three questions every business gets without asking: its goal's odds, the next three months, and the
    cheapest change."""
    return await engine_run.defaults(ctx.session, ctx.business)


@router.post("/run")
async def run_exact(body: Spec, ctx: BusinessDep) -> dict[str, Any]:
    """Run exact settings (at least 10,000 futures, fixed seed) and get the result card."""
    return await converse.run(ctx.services, ctx.business_id, ctx.user.id, body)


@router.post("/ask")
async def ask(body: AskIn, ctx: BusinessDep) -> dict[str, Any]:
    """Ask in plain words. A model reads the question; code checks it, runs it and writes the numbers."""
    return await converse.ask(ctx.services, ctx.business_id, ctx.user.id, body.text)


@router.get("/campaigns")
async def campaign_list(ctx: BusinessDep) -> dict[str, Any]:
    """What each campaign and each channel brings: its share of new contacts (recent weeks counting more), and for a
    campaign with ads, its spend a month and cost per lead. The keys are what a campaign what-if names."""
    loaded = await engine_run.load(ctx.session, ctx.business)
    sources = campaigns.measure(loaded.history, loaded.ds.as_of)
    per_week = campaigns.leads_a_week(loaded.ds)
    ordered = sorted(sources.values(), key=lambda s: (s.kind != "campaign", -s.share, s.name))
    return {
        "as_of": loaded.ds.as_of.isoformat(),
        "currency": loaded.ds.currency,
        "new_contacts_a_week": round(per_week, 2) if per_week is not None else None,
        "items": [s.view(loaded.ds.currency, per_week) for s in ordered],
    }


@router.post("/campaigns/what-if")
async def campaign_what_if(body: CampaignWhatIf, ctx: BusinessDep) -> dict[str, Any]:
    """Stop, scale or put money into campaigns (or channels) and see what it does, next to carrying on as now."""
    loaded = await engine_run.load(ctx.session, ctx.business)
    sources = campaigns.measure(loaded.history, loaded.ds.as_of)
    goals = body.goals
    if goals is None:
        goal, _ = await engine_run.active_goal(ctx.session, ctx.business)
        goals = [goal] if goal else []
    months = body.months or max([g.by_month for g in goals], default=6)
    spec, reply = campaigns.apply_changes(Spec(months=months, goals=goals), body.changes, sources, loaded.ds)
    if spec is None:
        return {"status": "asked", "reply": reply}
    asked = "; ".join(campaigns.describe(c, sources[c.source], loaded.ds.currency) for c in body.changes)
    return await converse.run(ctx.services, ctx.business_id, ctx.user.id, spec, asked=asked)


@router.get("/backtest")
async def backtest(ctx: BusinessDep, months: int = Query(default=3, ge=1, le=6)) -> dict[str, Any]:
    """Did past forecasts come true? Coverage of the ranges, bias, and a calibration verdict."""
    from projectx.modules.strategy.engine.read import read_history

    history = await read_history(ctx.session, ctx.business)
    today = today_in(ctx.business.timezone)
    return await asyncio.to_thread(bt.backtest, history, today, horizon_months=months)


@router.get("/shape")
async def season_and_trend(ctx: BusinessDep, months: int = Query(default=12, ge=1, le=36)) -> dict[str, Any]:
    """The business's own seasons and trend, and whether the history is long enough to use them."""
    from projectx.modules.strategy.engine.read import read_history

    history = await read_history(ctx.session, ctx.business)
    return shape(history, today_in(ctx.business.timezone) + timedelta(days=1), months)
