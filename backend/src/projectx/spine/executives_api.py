"""Endpoints for the executive layer: the AI CEO's agenda and each department lead's report."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Query

from projectx.api.deps import BusinessDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import utcnow
from projectx.spine import executives
from projectx.spine.tenancy.areas import without_pay
from projectx.spine.tenancy.service import role_at_least

WORK_DAYS = 30
PAY_RISK = "payroll_cover"  # the only risk whose sentence says what the team is paid
NOTHING = {"done": 0, "changed": 0, "turned_down": 0, "undone": 0, "failed": 0}


def _for_role(report: dict[str, Any], role: str) -> dict[str, Any]:
    """The report as this person may read it: what the team is paid, alone or as a total, is for admins."""
    if role_at_least(role, "admin"):
        return report
    said = {r["message"]: "Cash is less than one month of pay." for r in report["risks"] if r["key"] == PAY_RISK}
    return {
        **report,
        "numbers": without_pay(report["numbers"], role),
        "why": [said.get(w, w) for w in report["why"]],
        "risks": [{**r, "message": said.get(r["message"], r["message"])} for r in report["risks"]],
    }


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
    """Every department's lead: status, what it owns, why, and how its work of the last 30 days turned out."""
    work = await executives.work_done(ctx.session, utcnow() - timedelta(days=WORK_DAYS))
    items = await executives.all_reports(ctx.session, ctx.business)
    return {
        "items": [{**_for_role(i, ctx.role), "work": work.get(i["module"], NOTHING)} for i in items],
        "work_days": WORK_DAYS,
    }


@router.get("/executives/{module}")
async def report(module: str, ctx: BusinessDep) -> dict[str, Any]:
    """One department's lead, with the last things it did."""
    try:
        found = await executives.executive_report(ctx.session, ctx.business, module)
    except KeyError:
        raise NotFound("No department by that name") from None
    work = await executives.work_done(ctx.session, utcnow() - timedelta(days=WORK_DAYS))
    return {
        **_for_role(found, ctx.role),
        "work": work.get(module, NOTHING),
        "work_days": WORK_DAYS,
        "recent": await executives.recent_work(ctx.session, module),
    }
