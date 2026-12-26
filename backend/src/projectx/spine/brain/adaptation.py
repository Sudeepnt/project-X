"""The other scorecard measures (blueprint §7 "The scorecard for every pack, adapted from MORPHEUS"):

- Outcome under each kind of condition: the department's average weekly score in weeks the change detector said
  conditions had shifted, against weeks that were steady.
- Adaptation speed: after the detector announced a shift, how long until the department's weekly score was back within
  0.05 of what it was in the three weeks before.
- Recovery time: after an incident, how long until the department had a week with no failed action and no missed
  deadline and a score back within 0.05 of its earlier level.
- Forgetting: whether an old situation is handled as well as before. Two reads: the average score over the last eight
  weeks against the same eight weeks a year ago (year-end comes round), and, when the same department has been through
  more than one shift, the days to adapt the latest time against the first time.

Everything is read from records (the ledger's condition events, incidents and the weekly scores). Times are in whole
weeks, because a score is a weekly number; a figure is ``None`` while there is not enough history to say.
"""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.spine.brain.scorecard import COMPUTE_SHARE, WEEKS_A_MONTH, Week, weekly
from projectx.spine.incidents import Incident
from projectx.spine.ledger.models import LedgerEvent

LOOKBACK_WEEKS = 26
TOLERANCE = 0.05
BASELINE_WEEKS = 3
SEASON_WEEKS = 8
YEAR = timedelta(weeks=52)


async def shift_periods(
    session: AsyncSession, since: datetime, now: datetime
) -> dict[str, list[tuple[datetime, datetime | None]]]:
    """Per department: when conditions were announced as shifted and when a person reviewed them (or None: still on)."""
    rows = (
        await session.execute(
            select(LedgerEvent.occurred_at, LedgerEvent.data)
            .where(
                LedgerEvent.type == "spine.conditions.changed", LedgerEvent.occurred_at >= since - timedelta(weeks=8)
            )
            .order_by(LedgerEvent.occurred_at)
        )
    ).all()
    open_at: dict[str, datetime] = {}
    out: dict[str, list[tuple[datetime, datetime | None]]] = defaultdict(list)
    for at, data in rows:
        module = str(data.get("module", ""))
        if not module:
            continue
        if data.get("active"):
            open_at.setdefault(module, at)
        elif module in open_at:
            out[module].append((open_at.pop(module), at))
    for module, start in open_at.items():
        out[module].append((start, None))
    return dict(out)


class _Weeks:
    """Weekly scores by department, computed once per week window and reused."""

    def __init__(self, session: AsyncSession, business_id: uuid.UUID, price: float) -> None:
        self.session, self.business_id, self.price = session, business_id, price
        self._cache: dict[datetime, dict[str, tuple[Week, dict[str, Any]]]] = {}

    async def at(self, end: datetime) -> dict[str, tuple[Week, dict[str, Any]]]:
        key = end.replace(microsecond=0)
        if key not in self._cache:
            found = await weekly(self.session, self.business_id, end - timedelta(weeks=1), end)
            budget = self.price * COMPUTE_SHARE / WEEKS_A_MONTH / max(len(found), 1)
            self._cache[key] = {m: (w, w.scores(budget)) for m, w in found.items()}
        return self._cache[key]

    async def score(self, module: str, end: datetime) -> tuple[Week, dict[str, Any]] | None:
        got = (await self.at(end)).get(module)
        return got if got and got[0].actions else None


async def _baseline(weeks: _Weeks, module: str, at: datetime) -> float | None:
    scores = []
    for back in range(BASELINE_WEEKS):
        got = await weeks.score(module, at - timedelta(weeks=back))
        if got:
            scores.append(float(got[1]["score"]))
    return round(statistics.mean(scores), 3) if scores else None


async def _weeks_to_recover(weeks: _Weeks, module: str, at: datetime, now: datetime, *, clean: bool) -> int | None:
    if at + timedelta(weeks=1) > now:
        return None  # no whole week has passed since, so there is nothing to read yet
    base = await _baseline(weeks, module, at)
    if base is None:
        return None
    k = 1
    while at + timedelta(weeks=k) <= now and k <= LOOKBACK_WEEKS:
        got = await weeks.score(module, at + timedelta(weeks=k))
        if got:
            w, s = got
            if float(s["score"]) >= base - TOLERANCE and (not clean or (w.failed + w.missed_deadlines) == 0):
                return k
        k += 1
    return None


async def measures(
    session: AsyncSession, business_id: uuid.UUID, plan_price_usd: float, now: datetime
) -> dict[str, dict[str, Any]]:
    since = now - timedelta(weeks=LOOKBACK_WEEKS)
    weeks = _Weeks(session, business_id, plan_price_usd)
    periods = await shift_periods(session, since, now)
    incidents = (
        (
            await session.execute(
                select(Incident).where(Incident.business_id == business_id, Incident.occurred_at >= since)
            )
        )
        .scalars()
        .all()
    )
    modules = set(periods) | {i.module for i in incidents}
    out: dict[str, dict[str, Any]] = {}
    for module in sorted(modules):
        shifted_scores: list[float] = []
        steady_scores: list[float] = []
        for back in range(LOOKBACK_WEEKS):
            end = now - timedelta(weeks=back)
            got = await weeks.score(module, end)
            if got is None:
                continue
            start = end - timedelta(weeks=1)
            on = any(s < end and (e is None or e > start) for s, e in periods.get(module, []))
            (shifted_scores if on else steady_scores).append(float(got[1]["score"]))
        adapt = [
            await _weeks_to_recover(weeks, module, s, now, clean=False) for s, _ in sorted(periods.get(module, []))
        ]
        recoveries = [
            await _weeks_to_recover(weeks, module, i.occurred_at, now, clean=True)
            for i in incidents
            if i.module == module
        ]
        done_adapt = [a for a in adapt if a is not None]
        done_recover = [r for r in recoveries if r is not None]
        recent = [await weeks.score(module, now - timedelta(weeks=b)) for b in range(SEASON_WEEKS)]
        before = [await weeks.score(module, now - YEAR - timedelta(weeks=b)) for b in range(SEASON_WEEKS)]
        recent_scores = [float(g[1]["score"]) for g in recent if g]
        before_scores = [float(g[1]["score"]) for g in before if g]
        out[module] = {
            "outcome_by_condition": {
                "steady": round(statistics.mean(steady_scores), 3) if steady_scores else None,
                "shifted": round(statistics.mean(shifted_scores), 3) if shifted_scores else None,
                "shifts": len(periods.get(module, [])),
            },
            "adaptation_days": 7 * statistics.median(done_adapt) if done_adapt else None,
            "still_adapting": any(a is None for a in adapt),
            "recovery_days": 7 * statistics.median(done_recover) if done_recover else None,
            "still_recovering": any(r is None for r in recoveries),
            "forgetting": {
                "score_now": round(statistics.mean(recent_scores), 3) if recent_scores else None,
                "score_year_ago": round(statistics.mean(before_scores), 3) if before_scores else None,
                "change_vs_year_ago": round(statistics.mean(recent_scores) - statistics.mean(before_scores), 3)
                if recent_scores and before_scores
                else None,
                "adaptation_days_change": 7 * (done_adapt[-1] - done_adapt[0]) if len(done_adapt) >= 2 else None,
            },
        }
    return out
