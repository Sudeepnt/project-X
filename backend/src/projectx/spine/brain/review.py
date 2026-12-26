"""The weekly review (blueprint §14 "hold one review every week", §13 loop "plan to learn").

One record per business per week, computed, not written: the three numbers, the scorecard, the ten costliest task
types with how to push each down a rung, every incident of the week, and forecasts checked against what happened.
It's stored, so last month's review reads the same next year.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import String, UniqueConstraint, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin


class WeeklyReview(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "weekly_reviews"
    __table_args__ = (UniqueConstraint("business_id", "week", name="uq_weekly_review_week"),)

    week: Mapped[str] = mapped_column(String(10))  # ISO week, e.g. 2026-W49
    body: Mapped[dict[str, Any]] = mapped_column(default=dict)


def week_of(now: datetime) -> str:
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


async def build(session: AsyncSession, business_id: uuid.UUID, plan_price_usd: float, now: datetime) -> dict[str, Any]:
    from projectx.spine.brain import steer
    from projectx.spine.brain.forecasts import calibration, forecast_view
    from projectx.spine.brain.models import Forecast
    from projectx.spine.brain.scorecard import scorecard
    from projectx.spine.gateway.review import costliest
    from projectx.spine.incidents import Incident, view
    from projectx.spine.modules import modules

    since = now - timedelta(days=7)
    numbers: dict[str, Any] = {}
    for module in modules():
        if module.numbers is not None:
            numbers.update(await module.numbers(session, business_id))
    incidents = list(
        (
            await session.execute(
                select(Incident)
                .where(Incident.business_id == business_id, Incident.occurred_at >= since)
                .order_by(Incident.severity.desc(), Incident.occurred_at)
            )
        ).scalars()
    )
    checked = list(
        (
            await session.execute(
                select(Forecast).where(
                    Forecast.business_id == business_id,
                    Forecast.checked_at.is_not(None),
                    Forecast.checked_at >= since,
                )
            )
        ).scalars()
    )
    card = await scorecard(session, business_id, plan_price_usd, now, weeks=2)
    return {
        "week": week_of(now),
        "as_of": now.isoformat(),
        "three_numbers": steer.three_numbers(numbers),
        "inputs": await steer.inputs(session, business_id, plan_price_usd, now),
        "scorecard": card,
        "costliest_tasks": await costliest(session, business_id, since),
        "incidents": {
            "count": len(incidents),
            "weighted": round(sum(i.severity for i in incidents), 2),
            "rescues": sum(i.rescued for i in incidents),
            "open": sum(i.status == "open" for i in incidents),
            "items": [view(i) for i in incidents],
        },
        "forecast_against_actual": {
            **calibration(checked),
            "items": [forecast_view(f) for f in checked[:20]],
        },
    }


async def hold(session: AsyncSession, business_id: uuid.UUID, plan_price_usd: float, now: datetime) -> WeeklyReview:
    """Write this week's review (again, if it already exists) and tell the founder the first time."""
    from projectx.spine.brain.words import count
    from projectx.spine.notifications.service import notify

    body = await build(session, business_id, plan_price_usd, now)
    row = await session.scalar(
        select(WeeklyReview).where(WeeklyReview.business_id == business_id, WeeklyReview.week == body["week"])
    )
    first = row is None
    if row is None:
        row = WeeklyReview(business_id=business_id, week=body["week"], body=body)
        session.add(row)
    else:
        row.body = body
    await session.flush()
    if first:  # told once a week: writing it again is the reader's own doing
        await notify(
            session,
            business_id,
            kind="brain.weekly_review",
            title="Your weekly review is ready",
            body=f"{count(body['incidents']['count'], 'mistake', 'mistakes')} this week. The numbers and how each part "
            "of the business did are inside.",
            link=f"/strategy/{body['week']}",
        )
    return row
