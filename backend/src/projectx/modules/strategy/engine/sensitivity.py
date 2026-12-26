"""Simulation engine, step 3: which driver, if it moved a little, would move the answer most?

Each driver in turn is nudged by the same amount in its good direction (more leads, a higher win rate, fewer
days to get paid…) while everything else, including the random draws, is left alone. The difference between that
run and the plain run is the driver's effect on the target:
- a goal's probability (in percentage points), if the question has a goal, or
- the typical (median) revenue over the run, if it does not.

An effect smaller than twice its own margin of error is called noise and is never offered as a change. The top
three real effects become plain-words suggestions. A suggestion is only about a driver the business has measured:
a driver with no data can't be ranked, and is listed as "unknown" so the person knows what is not being weighed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from projectx.modules.strategy.engine.drivers import DriverSet
from projectx.modules.strategy.engine.montecarlo import (
    LEVERS,
    Goal,
    Levers,
    Outcome,
    Spec,
    Start,
    simulate,
)

SWING = 0.2  # the nudge: 20% in the good direction
TOP = 3


@dataclass(frozen=True)
class Effect:
    key: str
    label: str
    swing: float  # +0.2 = raise by 20%, -0.2 = lower by 20%
    target: str  # "goal odds" or "typical revenue"
    change: float  # points of probability (0.04 = 4 points) or share of typical revenue
    margin: float  # its own margin of error, same units
    real: bool

    def view(self) -> dict[str, Any]:
        return {
            "driver": self.key,
            "label": self.label,
            "move": f"{'raise' if self.swing > 0 else 'lower'} by {abs(self.swing):.0%}",
            "swing": self.swing,
            "target": self.target,
            "effect": round(self.change, 4),
            "margin": round(self.margin, 4),
            "real": self.real,
        }


SATURATED = (0.02, 0.98)  # outside this, a goal's odds barely move with a nudge: watch the goal's own number


def _target(res: Outcome, goal: Goal | None) -> tuple[str, float, float, float]:
    """What we watch: (what, its value, its standard error, the scale effects are shown against)."""
    if goal is not None:
        hits = res.goal_hits(goal)
        if hits is not None:
            p = float(hits.mean())
            if SATURATED[0] < p < SATURATED[1]:
                return "goal odds", p, math.sqrt(max(p * (1 - p), 1e-12) / len(hits)), 1.0
            metric = res.goal_metric(goal)
            if metric is not None:
                med = float(np.median(metric))
                se = 1.2533 * float(metric.std()) / math.sqrt(len(metric))
                # shown against the typical result itself, which is what the card says it moves
                return "the goal's number", med, se, max(abs(med), 1.0)
    what, name = ("typical revenue", "revenue") if res.has("revenue") else ("typical new contacts", "leads")
    rev = res.total(name)
    med = float(np.median(rev))
    return what, med, 1.2533 * float(rev.std()) / math.sqrt(len(rev)), max(abs(med), 1.0)


def _same_target(res: Outcome, goal: Goal | None, what: str) -> tuple[float, float]:
    """A nudged run read the same way as the run it is set beside: (its value, its standard error). Without this a
    nudge that pushes the odds past the saturation line would be read as the goal's number and set beside odds."""
    if goal is not None and what == "goal odds":
        hits = res.goal_hits(goal)
        if hits is not None:
            p = float(hits.mean())
            return p, math.sqrt(max(p * (1 - p), 1e-12) / len(hits))
    if goal is not None and what == "the goal's number":
        metric = res.goal_metric(goal)
        if metric is not None:
            return float(np.median(metric)), 1.2533 * float(metric.std()) / math.sqrt(len(metric))
    _, value, se, _ = _target(res, goal if what in ("goal odds", "the goal's number") else None)
    return value, se


def watched_goal(spec: Spec) -> Goal | None:
    return spec.goals[0] if spec.goals else None


def sensitivity(ds: DriverSet, start: Start, spec: Spec, *, swing: float = SWING) -> dict[str, Any]:
    base = simulate(ds, start, spec)
    if base.status != "ok":
        return {"status": base.status, "missing": base.missing, "effects": [], "top": [], "unknown": base.missing}
    goal = watched_goal(spec)
    what, base_value, base_se, scale = _target(base, goal)
    effects: list[Effect] = []
    unknown: list[str] = []
    cash_keys = ("paid_on_time_rate", "days_to_get_paid", "monthly_costs")
    needs_cash = goal is not None and goal.kind in ("cash_floor", "profit_total")
    for key, (label, up_is_good) in LEVERS.items():
        driver = ds.drivers.get(key)
        if driver is None or driver.distribution is None:
            unknown.append(key)
            continue
        if not base.has("revenue") and key != "leads_per_week":
            continue  # a question about new contacts only: nothing past new leads touches it
        if key in ("retainer_share", "retainer_monthly_fee", "retainer_churn_monthly") and not (
            base.series["recurring"].any()
        ):
            continue  # no retainers anywhere in this question: nothing to weigh
        if key in cash_keys and not needs_cash:
            continue  # these never touch revenue: only weigh them when the question is about cash or profit
        signed = swing if up_is_good else -swing
        moved = simulate(ds, start, spec.model_copy(update={"levers": apply(spec.levers, key, signed)}))
        value, se = _same_target(moved, goal, what)
        change = (value - base_value) / scale
        margin = 2 * math.sqrt(se**2 + base_se**2) / scale
        effects.append(Effect(key, label, signed, what, change, margin, abs(change) > margin))
    effects.sort(key=lambda e: abs(e.change), reverse=True)
    top = [e for e in effects if e.real and e.change > 0][:TOP]
    return {
        "status": "ok",
        "target": what,
        "base": base_value,
        "swing": swing,
        "effects": [e.view() for e in effects],
        "top": [e.view() for e in top],
        "unknown": unknown,
    }


def apply(levers: Levers, key: str, swing: float) -> Levers:
    """The question's levers with one more driver nudged: used to ask the next what-if."""
    factors = {**levers.factors, key: levers.factors.get(key, 1.0) * (1 + swing)}
    return levers.model_copy(update={"factors": factors})
