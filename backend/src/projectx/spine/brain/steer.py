"""The three numbers, and the inputs that cause them (design laws: steer by inputs, get paid on outputs; your cost
is the moat; first principles on cost).

Outputs, judged: revenue, profit and churn. Inputs, managed: loops closed, cost per closed loop, and the founder
override rate. Plus the compute rule: what the AI costs must stay under 20% of what the business pays us.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.spine.decisions.models import Decision
from projectx.spine.gateway.models import ModelCall

COMPUTE_SHARE_LIMIT = 0.2


def three_numbers(numbers: dict[str, Any]) -> dict[str, Any]:
    """Revenue, profit and churn, from the departments' own numbers (finance first, then go-to-market)."""
    revenue = numbers.get("revenue_mtd_minor")
    if revenue is None and isinstance(numbers.get("revenue"), dict):
        revenue = numbers["revenue"].get("value_minor")
    churn = numbers.get("churn", {}).get("rate") if isinstance(numbers.get("churn"), dict) else None
    return {
        "revenue_minor": revenue,
        "profit_minor": numbers.get("net_mtd_minor"),
        "churn_rate": churn,
        "currency": numbers.get("currency"),
        "period": "this month; customers leaving over the last 30 days",
    }


async def inputs(session: AsyncSession, business_id: uuid.UUID, plan_price_usd: float, now: datetime) -> dict[str, Any]:
    week, month = now - timedelta(days=7), now - timedelta(days=30)
    closed = await session.scalar(
        select(func.count())
        .select_from(Decision)
        .where(Decision.status.in_(("executed", "done")), Decision.executed_at >= week)
    )
    decided = await session.scalar(
        select(func.count())
        .select_from(Decision)
        .where(Decision.decided_at >= month, Decision.decided_by.is_not(None), Decision.status != "cancelled")
    )
    overridden = await session.scalar(
        select(func.count())
        .select_from(Decision)
        .where(Decision.decided_at >= month, (Decision.edited.is_(True)) | (Decision.status == "rejected"))
    )
    week_cost = await session.scalar(
        select(func.coalesce(func.sum(ModelCall.cost_micro_usd), 0)).where(
            ModelCall.business_id == business_id, ModelCall.created_at >= week
        )
    )
    month_cost = await session.scalar(
        select(func.coalesce(func.sum(ModelCall.cost_micro_usd), 0)).where(
            ModelCall.business_id == business_id, ModelCall.created_at >= month
        )
    )
    closed_n, week_usd, month_usd = int(closed or 0), int(week_cost or 0) / 1e6, int(month_cost or 0) / 1e6
    share = month_usd / plan_price_usd if plan_price_usd else None
    return {
        "loops_closed_7d": closed_n,
        "cost_per_closed_loop_usd": round(week_usd / closed_n, 4) if closed_n else None,
        "founder_override_rate_30d": round(int(overridden or 0) / int(decided), 3) if decided else None,
        "compute_usd_30d": round(month_usd, 4),
        "compute_share_of_price": round(share, 4) if share is not None else None,
        "compute_within_rule": share is None or share < COMPUTE_SHARE_LIMIT,
        "compute_rule": "AI costs stay under 20% of what the business pays.",
    }
