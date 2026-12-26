"""The prediction model, first version (blueprint §7 "the long game": "a model that predicts what happens next to a
business like this one"; §14 stage 6).

Code only, no language model. For a business, take its last three months of revenue growth. Look through the
histories of businesses that agreed to share for learning (``settings.learning.share_for_training``) for stretches
whose growth was shaped the same way, and read off what happened to them the month after. The answer is a range
(10th, 50th and 90th percentile) for next month's revenue, how many stretches and businesses it rests on, and how
well this method has done against "same as last month" on the shared histories (its skill).

Privacy: only growth ratios leave a business's room, never amounts, names or customers; an answer needs stretches
from at least ``MIN_BUSINESSES`` different businesses, so no single business can be read back from it. A business's
own history is never used to answer for itself. This is the baseline a trained model (JEPA-style, once thousands of
ledgers exist) has to beat.
"""

from __future__ import annotations

import itertools
import math
import statistics
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.services import Services
from projectx.spine.gateway.own_models import consents
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.tenancy.models import Business

LOOKBACK = 3
HISTORY_MONTHS = 36
NEIGHBOURS = 40
MIN_BUSINESSES = 5
MIN_WINDOWS = 10


@dataclass(frozen=True)
class Window:
    business: uuid.UUID
    shape: tuple[float, ...]  # log growth of the last LOOKBACK months
    then: float  # log growth the month after


def month_starts(now: datetime, n: int) -> list[datetime]:
    """The first instant of each of the last ``n`` whole months, oldest first, plus this month's start."""
    y, m = now.year, now.month
    out = []
    for _ in range(n + 1):
        out.append(datetime(y, m, 1, tzinfo=UTC))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


async def monthly_revenue(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> list[float]:
    """Revenue collected in each whole month (paid invoices), oldest first, in the business's own currency."""
    starts = month_starts(now, HISTORY_MONTHS)
    month = func.date_trunc("month", LedgerEvent.occurred_at, "UTC")
    rows = (
        await session.execute(
            select(month, func.sum(LedgerEvent.data["total_minor"].as_float()))
            .where(
                LedgerEvent.business_id == business_id,
                LedgerEvent.type == "finance.invoice.paid",
                LedgerEvent.occurred_at >= starts[0],
                LedgerEvent.occurred_at < starts[-1],
            )
            .group_by(month)
        )
    ).all()
    by = {(m.replace(tzinfo=UTC) if m.tzinfo is None else m.astimezone(UTC)): float(v or 0) for m, v in rows}
    series = [by.get(s, 0.0) for s in starts[:-1]]
    first = next((i for i, x in enumerate(series) if x > 0), len(series))
    return series[first:]  # from the first month with revenue


def growth(series: list[float]) -> list[float]:
    return [math.log((b + 1) / (a + 1)) for a, b in itertools.pairwise(series)]


def windows(business: uuid.UUID, series: list[float]) -> list[Window]:
    g = growth(series)
    return [Window(business, tuple(g[i : i + LOOKBACK]), g[i + LOOKBACK]) for i in range(len(g) - LOOKBACK)]


def _distance(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    w = [0.5, 0.75, 1.0][-len(a) :]  # recent months count more
    return math.sqrt(sum(wi * (x - y) ** 2 for wi, x, y in zip(w, a, b, strict=False)))


def _pct(xs: list[float], q: float) -> float:
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo = math.floor(pos)
    return s[lo] + (s[min(lo + 1, len(s) - 1)] - s[lo]) * (pos - lo)


def nearest(shape: tuple[float, ...], pool: list[Window], exclude: uuid.UUID) -> list[Window]:
    others = [w for w in pool if w.business != exclude]
    return sorted(others, key=lambda w: _distance(shape, w.shape))[:NEIGHBOURS]


def forecast(last: float, shape: tuple[float, ...], pool: list[Window], exclude: uuid.UUID) -> dict[str, Any] | None:
    near = nearest(shape, pool, exclude)
    firms = {w.business for w in near}
    if len(near) < MIN_WINDOWS or len(firms) < MIN_BUSINESSES:
        return None
    outcomes = [w.then for w in near]
    return {
        "low": max(0.0, (last + 1) * math.exp(_pct(outcomes, 0.1)) - 1),
        "mid": max(0.0, (last + 1) * math.exp(_pct(outcomes, 0.5)) - 1),
        "high": max(0.0, (last + 1) * math.exp(_pct(outcomes, 0.9)) - 1),
        "stretches": len(near),
        "businesses": len(firms),
        "spread": round(_pct(outcomes, 0.9) - _pct(outcomes, 0.1), 4),
    }


def skill(pool: list[Window]) -> dict[str, Any]:
    """Leave-one-business-out check on the shared histories: error of the median neighbour vs "no change"."""
    ours, naive, n = 0.0, 0.0, 0
    for w in pool:
        near = nearest(w.shape, pool, w.business)
        if len({x.business for x in near}) < MIN_BUSINESSES or len(near) < MIN_WINDOWS:
            continue
        ours += abs(statistics.median(x.then for x in near) - w.then)
        naive += abs(w.then)
        n += 1
    if not n:
        return {"checked": 0, "skill": None}
    return {"checked": n, "skill": round(1 - ours / naive, 3) if naive else None}


async def shared_pool(services: Services, now: datetime) -> list[Window]:
    async with services.db.session() as session:
        rows = (await session.execute(select(Business.id, Business.settings).where(Business.status == "active"))).all()
    pool: list[Window] = []
    for bid, settings in rows:
        if not consents(settings):
            continue
        async with services.db.tenant(bid) as session:
            pool.extend(windows(bid, await monthly_revenue(session, bid, now)))
    return pool


async def predict(services: Services, business_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    async with services.db.tenant(business_id) as session:
        series = await monthly_revenue(session, business_id, now)
        currency = await session.scalar(select(Business.currency).where(Business.id == business_id))
    if len(series) < LOOKBACK + 1:
        why = f"It needs {LOOKBACK + 1} full months of income, and so far there are {len(series)}."
        return {"ready": False, "why": why}
    pool = await shared_pool(services, now)
    shape = tuple(growth(series)[-LOOKBACK:])
    got = forecast(series[-1], shape, pool, business_id)
    if got is None:
        return {
            "ready": False,
            "why": f"It needs at least {MIN_BUSINESSES} businesses like yours that share their numbers.",
        }
    return {
        "ready": True,
        "metric": "revenue_next_month",
        "currency": currency,
        "last_month_minor": round(series[-1]),
        "low_minor": round(got["low"]),
        "likely_minor": round(got["mid"]),
        "high_minor": round(got["high"]),
        "based_on": {"stretches": got["stretches"], "businesses": got["businesses"]},
        "method": "nearest growth patterns among businesses that share for learning",
        "skill": skill(pool),
    }
