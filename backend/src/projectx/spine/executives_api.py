"""Endpoints for the executive layer: the AI CEO's agenda and each department lead's report."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from projectx.api.deps import BusinessDep
from projectx.kernel.errors import NotFound
from projectx.spine import executives

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["executives"])


@router.get("/ceo/agenda")
async def agenda(ctx: BusinessDep) -> dict[str, Any]:
    """The company's week as the AI CEO sees it now: the top priorities, who owns each, what needs you."""
    return await executives.agenda(ctx.session, ctx.business)


@router.get("/ceo/agendas")
async def agendas(ctx: BusinessDep, limit: int = Query(default=12, ge=1, le=52)) -> dict[str, Any]:
    """The agendas set in past weeks."""
    return {"items": await executives.history(ctx.session, limit)}


@router.get("/executives")
async def reports(ctx: BusinessDep) -> dict[str, Any]:
    """Every department's lead: status, what it owns, and why."""
    return {"items": await executives.all_reports(ctx.session, ctx.business)}


@router.get("/executives/{module}")
async def report(module: str, ctx: BusinessDep) -> dict[str, Any]:
    try:
        return await executives.executive_report(ctx.session, ctx.business, module)
    except KeyError:
        raise NotFound("No department by that name") from None
