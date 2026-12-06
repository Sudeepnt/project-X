"""The weekly cost review (blueprint §8, cost rule 8): take the ten costliest task types and push each one down a
rung. For each, where it ends up, how often a cheaper rung's answer failed its check, and what to try next."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.spine.gateway.contracts import RUNG_ORDER
from projectx.spine.gateway.models import ModelCall


def suggestion(rungs_ok: dict[str, int], failed_by_rung: dict[str, int]) -> str | None:
    """Plain words, computed: never a model's opinion."""
    if not rungs_ok:
        return None
    top = max(rungs_ok, key=lambda r: rungs_ok[r])
    if top not in RUNG_ORDER:
        return None  # cache, the hard-jobs rung or offline drafts: nothing to push down here
    i = RUNG_ORDER.index(top)
    if i == 0:
        return "Already on the cheapest rung. Next: a small model trained on this task's approved examples."
    lower = RUNG_ORDER[i - 1]
    tried = failed_by_rung.get(lower, 0) + rungs_ok.get(lower, 0)
    if tried and failed_by_rung.get(lower, 0) / tried > 0.3:
        return (
            f"The {lower} rung fails its check {failed_by_rung[lower]} times in {tried}. Tighten the instructions "
            f"or the check for {lower} before moving down."
        )
    return f"Most answers come from the {top} rung. Start it on {lower} and let the verifier send failures up."


async def costliest(
    session: AsyncSession, business_id: uuid.UUID, since: datetime, n: int = 10
) -> list[dict[str, Any]]:
    top = (
        await session.execute(
            select(
                ModelCall.task,
                func.count(),
                func.coalesce(func.sum(ModelCall.cost_micro_usd), 0),
                func.count().filter(ModelCall.cached.is_(True)),
            )
            .where(ModelCall.business_id == business_id, ModelCall.created_at >= since)
            .group_by(ModelCall.task)
            .order_by(func.sum(ModelCall.cost_micro_usd).desc())
            .limit(n)
        )
    ).all()
    tasks = [t for t, *_ in top]
    rows = (
        await session.execute(
            select(ModelCall.task, ModelCall.rung, ModelCall.status, func.count())
            .where(
                ModelCall.business_id == business_id, ModelCall.created_at >= since, ModelCall.task.in_(tasks or [""])
            )
            .group_by(ModelCall.task, ModelCall.rung, ModelCall.status)
        )
    ).all()
    ok: dict[str, dict[str, int]] = {}
    failed: dict[str, dict[str, int]] = {}
    for task, rung, status, count in rows:
        bucket = ok if status == "ok" else failed if status in ("verifier_failed", "invalid") else None
        if bucket is not None:
            bucket.setdefault(task, {})[rung] = int(count)
    return [
        {
            "task": task,
            "calls": int(calls),
            "cost_micro_usd": int(cost),
            "cached": int(cached),
            "rungs": ok.get(task, {}),
            "checks_failed": failed.get(task, {}),
            "suggestion": suggestion(ok.get(task, {}), failed.get(task, {})),
        }
        for task, calls, cost, cached in top
    ]
