"""The public dashboard (blueprint §13, Company Zero): six numbers anyone can check, all read from the records.

Revenue, profit, subscriber churn, founder minutes per day, compute cost per day, and the share of agent actions
approved without edits. Off until the owner switches it on and picks an address; failures are included because
the numbers are computed, not chosen.

Founder minutes are measured, not guessed: time active in the product, counting requests that come within five
minutes of each other (a background refresh can send `X-PX-Background: 1` to stay out of the count).
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, Integer, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base

WINDOW_DAYS = 30
GAP_S = 300
FIRST_TOUCH_S = 30
SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,48}[a-z0-9])$")


class FounderActivity(Base):
    """Seconds a person was active in the product, per business and day."""

    __tablename__ = "founder_activity"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    seconds: Mapped[int] = mapped_column(Integer, default=0)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))


_TOUCH = text(
    """
    INSERT INTO founder_activity (business_id, user_id, day, seconds, last_seen)
    VALUES (:b, :u, :day, :first, now())
    ON CONFLICT (business_id, user_id, day) DO UPDATE SET
      seconds = founder_activity.seconds + CASE
        WHEN now() - founder_activity.last_seen <= make_interval(secs => :gap)
        THEN GREATEST(EXTRACT(EPOCH FROM now() - founder_activity.last_seen)::int, 0)
        ELSE :first END,
      last_seen = now()
    """
)


async def touch(session: AsyncSession, business_id: uuid.UUID, user_id: uuid.UUID, day: date) -> None:
    await session.execute(_TOUCH, {"b": business_id, "u": user_id, "day": day, "first": FIRST_TOUCH_S, "gap": GAP_S})


async def six_numbers(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    from projectx.spine.brain import steer
    from projectx.spine.decisions.models import Decision
    from projectx.spine.gateway.models import ModelCall
    from projectx.spine.modules import modules

    since = now - timedelta(days=WINDOW_DAYS)
    numbers: dict[str, Any] = {}
    for module in modules():
        if module.numbers is not None:
            numbers.update(await module.numbers(session, business_id))
    three = steer.three_numbers(numbers)
    seconds = await session.scalar(
        select(func.coalesce(func.sum(FounderActivity.seconds), 0)).where(
            FounderActivity.business_id == business_id, FounderActivity.day >= since.date()
        )
    )
    compute = await session.scalar(
        select(func.coalesce(func.sum(ModelCall.cost_micro_usd), 0)).where(
            ModelCall.business_id == business_id, ModelCall.created_at >= since
        )
    )
    decided = await session.scalar(
        select(func.count())
        .select_from(Decision)
        .where(
            Decision.business_id == business_id,
            Decision.decided_by.is_not(None),
            Decision.decided_at >= since,
            Decision.kind.in_(("approval", "choice")),
            Decision.status != "cancelled",
        )
    )
    clean = await session.scalar(
        select(func.count())
        .select_from(Decision)
        .where(
            Decision.business_id == business_id,
            Decision.decided_by.is_not(None),
            Decision.decided_at >= since,
            Decision.kind.in_(("approval", "choice")),
            Decision.status.not_in(("rejected", "cancelled")),
            Decision.edited.is_(False),
        )
    )
    return {
        "revenue_minor": three["revenue_minor"],
        "profit_minor": three["profit_minor"],
        "currency": three["currency"],
        "subscriber_churn_rate": three["churn_rate"],
        "founder_minutes_per_day": round(int(seconds or 0) / 60 / WINDOW_DAYS, 1),
        "compute_usd_per_day": round(int(compute or 0) / 1e6 / WINDOW_DAYS, 4),
        "approved_without_edits": round(int(clean or 0) / int(decided), 3) if decided else None,
        "window": f"revenue and profit this month; the rest over the last {WINDOW_DAYS} days",
        "as_of": now.isoformat(),
    }
