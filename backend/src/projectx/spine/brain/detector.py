"""The change detector: notice when the world a business runs in has shifted, before the agents walk off a cliff.

It reads the business's own records once a day (plain statistics, no model) and compares the last two weeks
with the usual range of the twelve weeks before:
- enquiries (new leads a week) and deals won a week: is the recent count beyond chance for the usual rate?
- days to get paid, and weekly costs: far outside the usual spread (robust z-score over 3)?
- email clicks: a share far from the usual one?
- forecasts: have most recent forecasts missed?

When something shifts, three things happen (blueprint, section 7): autonomy drops one level in the affected
department (the policy engine reads `degraded_modules`), the department replans, and the founder is told in
plain words. Autonomy comes back only when the founder has looked and says so: a shift is exactly when an
agent shouldn't decide that things are fine again.
"""

from __future__ import annotations

import math
import statistics
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from projectx.kernel.time import today_in, utcnow
from projectx.spine.brain.models import Forecast, Signal
from projectx.spine.brain.words import department
from projectx.spine.jobs.queue import enqueue
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify
from projectx.spine.policy.models import PolicySettings
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from projectx.modules.strategy.engine.history import History
    from projectx.services import Services

RECENT_WEEKS = 2
USUAL_WEEKS = 12
MIN_USUAL_WEEKS = 6
P_SHIFT = 0.005  # chance of a count this far out if nothing had changed
Z_SHIFT = 3.0
ACTOR = Actor.system("change-detector")
LABELS = {  # what each signal is called, wherever a person reads it
    "leads": "New enquiries a week",
    "deals_won": "Deals won a week",
    "payment_days": "Days to get paid",
    "weekly_costs": "Costs a week",
    "email_clicks": "Share of emails clicked (%)",
    "forecast_misses": "Recent forecasts that missed (of 5)",
}


@dataclass(frozen=True)
class Reading:
    key: str
    module: str
    label: str
    status: str  # normal | shifted | thin
    recent: float | None = None
    usual: float | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def sentence(self) -> str:
        if self.recent is None or self.usual is None:
            return f"{self.label}: not enough history yet."
        way = "up" if self.recent > self.usual else "down"
        return f"{self.label} is {way}: {self.recent:,.1f} lately against a usual {self.usual:,.1f}."


# ---------------------------------------------------------------- statistics


def poisson_tail(k: int, lam: float) -> float:
    """The smaller of P(X <= k) and P(X >= k) for X ~ Poisson(lam): how surprising a count is."""
    if lam <= 0:
        return 1.0 if k == 0 else 0.0

    def pmf(i: int) -> float:
        return math.exp(i * math.log(lam) - lam - math.lgamma(i + 1))

    low = sum(pmf(i) for i in range(k + 1))
    high = 1.0 - low + pmf(k)
    return min(low, high, 1.0)


def robust_z(recent: float, usual: Sequence[float]) -> float:
    centre = statistics.median(usual)
    mad = statistics.median([abs(x - centre) for x in usual])
    scale = 1.4826 * mad or (abs(centre) * 0.1) or 1.0
    return (recent - centre) / scale


def _weekly(dates: Sequence[date], today: date, weeks: int) -> list[int]:
    counts = [0] * weeks
    for d in dates:
        i = (today - d).days // 7
        if 0 <= i < weeks:
            counts[i] += 1
    return counts


def count_reading(key: str, module: str, label: str, dates: Sequence[date], today: date, started: date) -> Reading:
    total_weeks = min(RECENT_WEEKS + USUAL_WEEKS, (today - started).days // 7)
    usual_weeks = total_weeks - RECENT_WEEKS
    if usual_weeks < MIN_USUAL_WEEKS:
        return Reading(key, module, label, "thin")
    counts = _weekly(dates, today, total_weeks)
    recent, usual = sum(counts[:RECENT_WEEKS]), counts[RECENT_WEEKS:]
    rate = sum(usual) / usual_weeks
    p = poisson_tail(recent, rate * RECENT_WEEKS)
    meaningful = max(recent, rate * RECENT_WEEKS) >= 3  # 0 against 0.4 is not a story
    status = "shifted" if p < P_SHIFT and meaningful else "normal"
    return Reading(key, module, label, status, recent / RECENT_WEEKS, rate, {"p": round(p, 5), "weeks": usual_weeks})


def spread_reading(key: str, module: str, label: str, recent: Sequence[float], usual: Sequence[float]) -> Reading:
    if len(recent) < 2 or len(usual) < MIN_USUAL_WEEKS:
        return Reading(key, module, label, "thin")
    now = statistics.mean(recent)
    z = robust_z(now, usual)
    status = "shifted" if abs(z) > Z_SHIFT else "normal"
    return Reading(key, module, label, status, now, statistics.median(usual), {"z": round(z, 2)})


# ---------------------------------------------------------------- the readings


def readings(h: History, today: date, recent_forecasts: Sequence[str]) -> list[Reading]:
    out = [
        count_reading(
            "leads",
            "gtm",
            LABELS["leads"],
            [x.arrived for x in h.leads if x.arrived < today],
            today,
            h.started_on,
        ),
        count_reading(
            "deals_won",
            "gtm",
            LABELS["deals_won"],
            [d.closed for d in h.deals if d.won and d.closed and d.closed < today],
            today,
            h.started_on,
        ),
    ]
    cut = today - timedelta(weeks=RECENT_WEEKS)
    since = today - timedelta(weeks=RECENT_WEEKS + USUAL_WEEKS)
    paid = [
        (i.paid_on, float((i.paid_on - i.issued).days)) for i in h.invoices if i.paid_on and since <= i.paid_on < today
    ]
    out.append(
        spread_reading(
            "payment_days",
            "finance",
            LABELS["payment_days"],
            [v for d, v in paid if d >= cut],
            [v for d, v in paid if d < cut],
        )
    )
    weeks = min(RECENT_WEEKS + USUAL_WEEKS, (today - h.started_on).days // 7)
    costs = [0.0] * weeks
    for d, v in h.expenses:
        i = (today - d).days // 7
        if 0 <= i < weeks:
            costs[i] += v
    out.append(
        spread_reading("weekly_costs", "finance", LABELS["weekly_costs"], costs[:RECENT_WEEKS], costs[RECENT_WEEKS:])
        if any(costs)
        else Reading("weekly_costs", "finance", LABELS["weekly_costs"], "thin")
    )
    sent = [e for e in h.emails if since <= e.sent < today]
    new, old = [e for e in sent if e.sent >= cut], [e for e in sent if e.sent < cut]
    if len(new) >= 50 and len(old) >= 100:
        a = sum(1 for e in new if e.clicked and e.clicked < today) / len(new)
        b = sum(1 for e in old if e.clicked and e.clicked < cut) / len(old)
        pooled = (a * len(new) + b * len(old)) / (len(new) + len(old))
        se = math.sqrt(max(pooled * (1 - pooled), 1e-9) * (1 / len(new) + 1 / len(old)))
        z = (a - b) / se
        out.append(
            Reading(
                "email_clicks",
                "gtm",
                LABELS["email_clicks"],
                "shifted" if abs(z) > Z_SHIFT else "normal",
                round(a * 100, 2),
                round(b * 100, 2),
                {"z": round(z, 2)},
            )
        )
    else:
        out.append(Reading("email_clicks", "gtm", LABELS["email_clicks"], "thin"))
    if len(recent_forecasts) >= 5:
        misses = sum(1 for s in recent_forecasts[:5] if s == "miss")
        out.append(
            Reading(
                "forecast_misses",
                "strategy",
                LABELS["forecast_misses"],
                "shifted" if misses >= 4 else "normal",
                float(misses),
                1.5,
            )
        )
    else:
        out.append(Reading("forecast_misses", "strategy", LABELS["forecast_misses"], "thin"))
    return out


async def check(services: Services, business_id: uuid.UUID) -> dict[str, Any]:
    """Read the signals, record them, and act on new shifts. Safe to run as often as wanted."""
    from projectx.modules.strategy.engine.read import read_history

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return {"skipped": "no business"}
        today = today_in(business.timezone) + timedelta(days=1)  # today's records count
        h = await read_history(session, business)
        recent = list(
            (
                await session.execute(
                    select(Forecast.status)
                    .where(Forecast.status.in_(("hit", "miss")), Forecast.checked_at >= utcnow() - timedelta(days=60))
                    .order_by(Forecast.checked_at.desc())
                )
            ).scalars()
        )
        found = readings(h, today, recent)
        rows = {s.key: s for s in (await session.execute(select(Signal))).scalars()}
        newly: dict[str, list[Reading]] = {}
        for r in found:
            row = rows.get(r.key)
            if row is None:
                row = Signal(business_id=business_id, key=r.key, module=r.module)
                session.add(row)
            if r.status == "shifted" and row.status != "shifted":
                newly.setdefault(r.module, []).append(r)
                row.since = utcnow()
            elif r.status != "shifted":
                row.since = None
            row.status, row.recent, row.usual, row.detail = r.status, r.recent, r.usual, r.detail
            row.checks = (row.checks or 0) + 1
        policy = await session.get(PolicySettings, business_id, with_for_update=True)
        for module, shifts in newly.items():
            if policy is not None:
                policy.degraded_modules = {**policy.degraded_modules, module: utcnow().isoformat()}
            await append(
                session,
                business_id=business_id,
                type="spine.conditions.changed",
                actor=ACTOR,
                subject=("business", business_id),
                data={"module": module, "signals": [r.key for r in shifts], "active": True},
            )
            await notify(
                session,
                business_id,
                kind="brain.conditions_changed",
                level="warning",
                title=f"Things changed in {department(module)}",
                body=" ".join(r.sentence() for r in shifts) + " Until you've looked, actions there "
                "wait for your OK one step sooner than before.",
                link="/strategy?tab=score",
            )
            await enqueue(
                session,
                "spine.daily_cycle",
                {"day": today.isoformat(), "reason": "conditions changed"},
                business_id=business_id,
                idempotency_key=f"replan:{business_id}:{today}:{module}",
            )
    return {"readings": [r.__dict__ for r in found], "new_shifts": {m: [r.key for r in rs] for m, rs in newly.items()}}


async def reviewed(services: Services, business_id: uuid.UUID, module: str, user_id: uuid.UUID) -> bool:
    """The founder has looked: autonomy in the department may climb again."""
    async with services.db.tenant(business_id) as session:
        policy = await session.get(PolicySettings, business_id, with_for_update=True)
        if policy is None or module not in policy.degraded_modules:
            return False
        policy.degraded_modules = {k: v for k, v in policy.degraded_modules.items() if k != module}
        await append(
            session,
            business_id=business_id,
            type="spine.conditions.changed",
            actor=Actor.user(user_id),
            subject=("business", business_id),
            data={"module": module, "signals": [], "active": False},
        )
    return True
