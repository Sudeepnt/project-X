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
from projectx.modules.strategy.engine import converse
from projectx.modules.strategy.engine import run as engine_run
from projectx.modules.strategy.engine.montecarlo import Spec
from projectx.modules.strategy.engine.seasonality import shape

router = APIRouter(prefix="/api/v1/b/{business_id}/strategy/engine", tags=["simulation engine"])


class AskIn(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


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
