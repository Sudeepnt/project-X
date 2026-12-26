"""Forecast and check: every meaningful action says what it should do, and the record says whether it did.

A proposal carries a forecast such as
    {"metric": "finance.revenue_30d_minor", "expected": 650000, "within_days": 60, "confidence": 0.7}
or, relative to today, {"metric": ..., "expect_change_pct": 6, "within_days": 60, "confidence": 0.7}.
When the action runs, the forecast is registered with the metric's value at that moment. When its time is up
the metric is read again, from the departments' own numbers, through code, and the forecast is marked hit or
miss. A miss becomes a case in memory naming the number that was wrong, so the next plan starts from it. The
track record per confidence level (said 70%, came true how often?) is the brain's own calibration.

Hit means the metric moved at least half of the promised way, in the promised direction (or stayed within 5%
when no move was promised).
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.spine.brain.models import Forecast
from projectx.spine.bus import BusContext, on
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.service import Actor, append
from projectx.spine.memory.service import remember

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession

    from projectx.services import Services

ACTOR = Actor.system("forecast-check")
BUCKETS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.9), (0.9, 1.01))


@dataclass(frozen=True)
class Spec:
    metric: str
    expected: float | None
    change_pct: float | None
    within_days: int
    confidence: float


def parse(forecast: dict[str, Any] | None) -> Spec | None:
    """A forecast the brain can check, or None (it stays on the card as words only)."""
    if not forecast or not isinstance(forecast.get("metric"), str):
        return None
    try:
        days = int(forecast.get("within_days") or 0)
        confidence = float(forecast.get("confidence", 0))
        expected = float(forecast["expected"]) if forecast.get("expected") is not None else None
        change = float(forecast["expect_change_pct"]) if forecast.get("expect_change_pct") is not None else None
    except (TypeError, ValueError):
        return None
    if not 1 <= days <= 730 or not 0 < confidence <= 1 or (expected is None and change is None):
        return None
    return Spec(forecast["metric"], expected, change, days, confidence)


async def read_metric(session: AsyncSession, business_id: uuid.UUID, metric: str) -> float | None:
    from projectx.modules.strategy.service import company_numbers, metric_value

    numbers = await company_numbers(session, business_id)
    value = metric_value(numbers, metric)
    if value is None and "." not in metric:
        value = metric_value(numbers, f"gtm.{metric}")
    return value


async def register(session: AsyncSession, business_id: uuid.UUID, decision: Any, now: datetime) -> Forecast | None:
    from projectx.spine.policy.actions import get_action

    spec = parse(decision.forecast)
    if spec is None:
        return None
    if await session.scalar(select(Forecast.id).where(Forecast.decision_id == decision.id)):
        return None
    baseline = await read_metric(session, business_id, spec.metric)
    if spec.expected is not None:
        expected = spec.expected
    elif baseline is not None and spec.change_pct is not None:
        expected = round(baseline * (1 + spec.change_pct / 100), 6)
    else:
        expected = float("nan")
    action = get_action(decision.action_type)
    f = Forecast(
        business_id=business_id,
        decision_id=decision.id,
        action_type=decision.action_type,
        module=action.module if action else decision.action_type.split(".")[0],
        metric=spec.metric,
        baseline=baseline,
        expected=expected,
        confidence=spec.confidence,
        due_at=now + timedelta(days=spec.within_days),
        status="open" if baseline is not None and not math.isnan(expected) else "unmeasurable",
        note=None if baseline is not None else f"No department reports {spec.metric}, so this can't be checked.",
    )
    session.add(f)
    await session.flush()
    return f


@on("spine.action.executed", "spine.brain_register_forecast")
async def _on_executed(ctx: BusContext) -> dict[str, Any] | None:
    from projectx.spine.decisions.models import Decision

    async with ctx.services.db.tenant(ctx.business_id) as session:
        decision = await session.get(Decision, uuid.UUID(ctx.data["decision_id"]))
        if decision is None or not decision.forecast:
            return None
        f = await register(session, ctx.business_id, decision, utcnow())
        return {"forecast_id": str(f.id), "status": f.status} if f else None


def judge(baseline: float, expected: float, actual: float) -> bool:
    promised = expected - baseline
    if abs(promised) < 1e-9:
        return abs(actual - baseline) <= 0.05 * max(abs(baseline), 1.0)
    return (actual - baseline) / promised >= 0.5


async def check_due(services: Services, business_id: uuid.UUID, now: datetime) -> list[dict[str, Any]]:
    out = []
    async with services.db.tenant(business_id) as session:
        due = list(
            (
                await session.execute(
                    select(Forecast)
                    .where(Forecast.status == "open", Forecast.due_at <= now)
                    .with_for_update(skip_locked=True)
                )
            ).scalars()
        )
        for f in due:
            actual = await read_metric(session, business_id, f.metric)
            f.checked_at = now
            if actual is None or f.baseline is None:
                f.status, f.note = (
                    "unmeasurable",
                    f"“{measure_of(f.metric).label}” wasn't reported when the time was up.",
                )
                continue
            f.actual = actual
            f.error_pct = round((actual - f.expected) / abs(f.expected) * 100, 1) if f.expected else None
            f.status = "hit" if judge(f.baseline, f.expected, actual) else "miss"
            await append(
                session,
                business_id=business_id,
                type="spine.forecast.checked",
                actor=ACTOR,
                subject=("decision", f.decision_id),
                data={"forecast_id": str(f.id), "metric": f.metric, "outcome": f.status, "confidence": f.confidence},
            )
            if f.status == "miss":
                await remember(
                    session,
                    business_id,
                    shelf="cases",
                    kind="forecast_miss",
                    action_type=f.action_type,
                    title=f"Forecast missed: {f.metric}",
                    lesson=f"Expected {f.metric} to go from {f.baseline:,.0f} to {f.expected:,.0f} "
                    f"({f.confidence:.0%} confident); it reached {actual:,.0f}. The number behind {f.metric} "
                    "was read wrong: check it before forecasting it again.",
                    situation={"metric": f.metric, "baseline": f.baseline, "expected": f.expected},
                    outcome={"actual": actual, "error_pct": f.error_pct},
                    tags=["forecast", f.module],
                    weight=1.5,
                )
            out.append({"id": str(f.id), "metric": f.metric, "status": f.status})
    return out


@periodic("spine.brain.check_forecasts", every=timedelta(hours=6))
async def check_all(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        from sqlalchemy import text

        rows = (
            (
                await session.execute(
                    text("SELECT DISTINCT business_id FROM brain_forecasts WHERE status = 'open' AND due_at <= :now"),
                    {"now": now},
                )
            )
            .scalars()
            .all()
        )
    for business_id in rows:
        await check_due(services, business_id, now)


def calibration(rows: list[Forecast]) -> dict[str, Any]:
    """When we said 70%, did it happen about 70% of the time?"""
    buckets = []
    checked = [f for f in rows if f.status in ("hit", "miss")]
    for low, high in BUCKETS:
        inside = [f for f in checked if low <= f.confidence < high]
        if inside:
            said = sum(f.confidence for f in inside) / len(inside)
            came = sum(f.status == "hit" for f in inside) / len(inside)
            buckets.append({"said": round(said, 2), "came_true": round(came, 2), "forecasts": len(inside)})
    return {
        "checked": len(checked),
        "hit_rate": round(sum(f.status == "hit" for f in checked) / len(checked), 2) if checked else None,
        "buckets": buckets,
        "open": sum(f.status == "open" for f in rows),
        "unmeasurable": sum(f.status == "unmeasurable" for f in rows),
    }


def measure_of(metric: str) -> Any:
    """The number's name in plain words and what it is counted in."""
    from projectx.modules.strategy import measures

    return measures.describe(metric if "." in metric else f"gtm.{metric}")


def forecast_view(f: Forecast) -> dict[str, Any]:
    m = measure_of(f.metric)
    return {
        "id": str(f.id),
        "decision_id": str(f.decision_id),
        "action_type": f.action_type,
        "module": f.module,
        "metric": f.metric,
        "label": m.label,
        "unit": m.unit,
        "baseline": f.baseline,
        "expected": None if math.isnan(f.expected) else f.expected,
        "confidence": f.confidence,
        "due_at": f.due_at.isoformat(),
        "status": f.status,
        "actual": f.actual,
        "error_pct": f.error_pct,
        "note": f.note,
    }
