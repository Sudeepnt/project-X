"""The scorekeeper: every department scored from its records each week, in the shape MORPHEUS uses.

    score = 0.5 x (1 - failures) + 0.25 x money + 0.25 x throughput          (0 = worst, 1 = perfect)

- Failures: incidents weighted by how bad they are, per action taken. A failed action or a missed deadline
  (an obligation or tax filing left past due) counts fully; an action that had to be undone counts half.
- Money: the department's model spending against its share of the compute budget (20% of the plan price,
  the blueprint's ceiling). At or under budget scores 1.
- Throughput: work finished against work offered (finished, plus failed, expired, or waiting over 2 days).

Next to the score: the founder override rate (share of decided cards edited or rejected), cost per closed
loop (model spend per finished action), gap to perfect, and stability (how much the score moves week to week).
The weights are the blueprint's starting point, to tune.
"""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.spine.decisions.models import Decision
from projectx.spine.gateway.models import ModelCall
from projectx.spine.policy.actions import get_action

WEIGHTS = {"failures": 0.5, "money": 0.25, "throughput": 0.25}
COMPUTE_SHARE = 0.2  # compute must stay under 20% of what a business pays
WEEKS_A_MONTH = 4.345


@dataclass
class Week:
    actions: int = 0
    finished: int = 0
    failed: int = 0
    undone: int = 0
    expired: int = 0
    stale: int = 0
    decided: int = 0
    overridden: int = 0
    missed_deadlines: int = 0
    cost_usd: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    def scores(self, budget_usd: float) -> dict[str, float | None]:
        weighted = self.failed + self.missed_deadlines + 0.5 * self.undone
        failures = 1 - min(1.0, weighted / max(self.actions + self.missed_deadlines, 1))
        money = 1.0 if self.cost_usd <= budget_usd else round(budget_usd / self.cost_usd, 3)
        offered = self.finished + self.failed + self.expired + self.stale
        throughput = self.finished / offered if offered else 1.0
        score = WEIGHTS["failures"] * failures + WEIGHTS["money"] * money + WEIGHTS["throughput"] * throughput
        return {
            "score": round(score, 3),
            "failures": round(failures, 3),
            "money": round(money, 3),
            "throughput": round(throughput, 3),
            "override_rate": round(self.overridden / self.decided, 3) if self.decided else None,
            "cost_per_closed_loop_usd": round(self.cost_usd / self.finished, 4) if self.finished else None,
            "gap_to_perfect": round(1 - score, 3),
        }


def _module(action_type: str) -> str:
    action = get_action(action_type)
    return action.module if action else action_type.split(".", maxsplit=1)[0]


async def _missed(session: AsyncSession, start: datetime, end: datetime) -> dict[str, int]:
    """Deadlines that passed inside the week with the work still not done, by department."""
    from projectx.modules.finance.models import TaxFiling
    from projectx.modules.legal.models import Obligation
    from projectx.spine.calendar.models import Reminder

    out: dict[str, int] = {}
    tax = await session.scalar(
        select(func.count())
        .select_from(TaxFiling)
        .where(TaxFiling.status != "filed", TaxFiling.due_date >= start.date(), TaxFiling.due_date < end.date())
    )
    out["finance"] = int(tax or 0)
    # A contract obligation is kept when its reminder was marked done.
    legal = await session.scalar(
        select(func.count())
        .select_from(Obligation)
        .outerjoin(Reminder, Reminder.id == Obligation.reminder_id)
        .where(
            Obligation.due_date >= start.date(),
            Obligation.due_date < end.date(),
            (Reminder.id.is_(None)) | (Reminder.status != "done"),
        )
    )
    out["legal"] = int(legal or 0)
    return out


async def weekly(session: AsyncSession, business_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Week]:
    weeks: dict[str, Week] = defaultdict(Week)
    rows = (
        await session.execute(
            select(
                Decision.action_type, Decision.status, Decision.edited, Decision.decided_at, Decision.created_at
            ).where(Decision.business_id == business_id, Decision.created_at >= start, Decision.created_at < end)
        )
    ).all()
    for action_type, status, edited, decided_at, created in rows:
        w = weeks[_module(action_type)]
        w.actions += 1
        if status in ("executed", "done"):
            w.finished += 1
        elif status == "failed":
            w.failed += 1
        elif status == "undone":
            w.finished += 1
            w.undone += 1
        elif status == "expired":
            w.expired += 1
        elif status == "pending" and end - created > timedelta(days=2):
            w.stale += 1
        if decided_at is not None and status != "cancelled":
            w.decided += 1
            if edited or status == "rejected":
                w.overridden += 1
    for module, n in (await _missed(session, start, end)).items():
        if n:
            weeks[module].missed_deadlines += n
    costs = (
        await session.execute(
            select(ModelCall.task, func.sum(ModelCall.cost_micro_usd))
            .where(ModelCall.business_id == business_id, ModelCall.created_at >= start, ModelCall.created_at < end)
            .group_by(ModelCall.task)
        )
    ).all()
    for task, micro in costs:
        weeks[str(task).split(".")[0]].cost_usd += int(micro or 0) / 1_000_000
    return dict(weeks)


async def scorecard(
    session: AsyncSession, business_id: uuid.UUID, plan_price_usd: float, now: datetime, weeks: int = 4
) -> dict[str, Any]:
    history: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for back in range(weeks):
        end = now - timedelta(weeks=back)
        start = end - timedelta(weeks=1)
        found = await weekly(session, business_id, start, end)
        active = max(len(found), 1)
        budget = plan_price_usd * COMPUTE_SHARE / WEEKS_A_MONTH / active
        for module, w in found.items():
            history[module].append(
                {
                    "week_ending": end.date().isoformat(),
                    **w.scores(budget),
                    "actions": w.actions,
                    "cost_usd": round(w.cost_usd, 4),
                }
            )
    modules = []
    for module, rows in sorted(history.items()):
        latest = rows[0]
        scores = [r["score"] for r in rows]
        modules.append(
            {
                "module": module,
                **latest,
                "stability": round(statistics.pstdev(scores), 3) if len(scores) > 1 else None,
                "weeks": rows,
            }
        )
    from projectx.spine.brain.adaptation import measures

    extra = await measures(session, business_id, plan_price_usd, now)
    for m in modules:
        m.update(extra.get(m["module"], {}))
    decided = [m for m in modules if m["override_rate"] is not None]
    return {
        "weights": WEIGHTS,
        "modules": modules,
        "overall": {
            "score": round(statistics.mean(m["score"] for m in modules), 3) if modules else None,
            "override_rate": round(statistics.mean(m["override_rate"] for m in decided), 3) if decided else None,
            "cost_usd_this_week": round(sum(m["cost_usd"] for m in modules), 4),
        },
    }
