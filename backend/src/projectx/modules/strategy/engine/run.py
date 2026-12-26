"""Simulation engine: the pieces put together, and the three questions every business gets without asking.

`analyze` is one question end to end: run the futures, find what moves them, rate the confidence, write the card.

The three default simulations (step 5), each run from the business's own records:
1. Goal odds: the odds of the active goal in `gtm_goals`, by its deadline.
2. The next three months: revenue, profit and cash as ranges.
3. The cheapest change: the smallest nudge to one driver that lifts the goal's odds to 80% (or, with no goal or when
   it is already there, that lifts the typical three-month revenue by 10%). "Cheapest" means the smallest move in one
   driver; what each move costs in effort is for the founder to judge, and the card says so.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import today_in
from projectx.modules.strategy.engine import card as cards
from projectx.modules.strategy.engine.drivers import DriverSet, extract
from projectx.modules.strategy.engine.history import History
from projectx.modules.strategy.engine.montecarlo import (
    FUNNEL,
    LEVERS,
    Goal,
    Levers,
    Spec,
    Start,
    simulate,
    start_state,
)
from projectx.modules.strategy.engine.read import read_history
from projectx.modules.strategy.engine.seasonality import shape
from projectx.modules.strategy.engine.sensitivity import apply, sensitivity
from projectx.spine.tenancy.models import Business

TARGET_ODDS = 0.80
TARGET_LIFT = 0.10
GRID = (0.05, 0.10, 0.20, 0.30, 0.50)  # smallest nudge first
HALF_LIFE_NORMAL = 8.0
HALF_LIFE_CHANGED = 4.0  # when the change detector says conditions moved, older weeks count half as long


@dataclass
class Loaded:
    ds: DriverSet
    start: Start
    flagged: list[str]  # departments the change detector has flagged as changed
    history: History


async def load(session: AsyncSession, business: Business) -> Loaded:
    """Drivers and starting position as of today."""
    from projectx.spine.policy.models import PolicySettings

    history = await read_history(session, business)
    policy = await session.get(PolicySettings, business.id)
    flagged = sorted(policy.degraded_modules) if policy and policy.degraded_modules else []
    today = today_in(business.timezone) + timedelta(days=1)  # today's records count
    ds = extract(history, today, half_life_weeks=HALF_LIFE_CHANGED if flagged else HALF_LIFE_NORMAL)
    return Loaded(ds, start_state(history, ds), flagged, history)


def shaped(spec: Spec, history: History, as_of: date) -> tuple[Spec, dict[str, Any]]:
    """Add the business's own trend and seasons to a question that doesn't set them, when the history supports it."""
    info = shape(history, as_of, spec.months)
    if spec.season is not None or spec.trend_per_month:
        return spec, info
    applied = [n for n, on in zip(info["notes"], (info["season_applied"], info["trend_applied"]), strict=True) if on]
    update: dict[str, Any] = {"assumptions": [*spec.assumptions, *applied]}
    if info["season_applied"]:
        update["season"] = info["season"]
    if info["trend_applied"]:
        update["trend_per_month"] = info["trend_per_month"]
    return spec.model_copy(update=update), info


def analyze(
    ds: DriverSet,
    start: Start,
    spec: Spec,
    *,
    flagged: list[str] | None = None,
    history: History | None = None,
) -> dict[str, Any]:
    shape_info = None
    if history is not None:
        spec, shape_info = shaped(spec, history, ds.as_of)
    outcome = simulate(ds, start, spec)
    sens = sensitivity(ds, start, spec) if outcome.status == "ok" else {"effects": [], "top": [], "unknown": ds.missing}
    conf = cards.confidence(ds, outcome, sens)
    result = outcome.view()
    out = {
        "card": cards.card(ds, spec, outcome, sens, conf),
        "result": result,
        "sensitivity": {k: v for k, v in sens.items() if k != "status"},
        "confidence": conf,
        "spec": spec.model_dump(),
        "data": {"quality_score": round(ds.score, 3), "sales_weeks": round(ds.sales_weeks, 1), "missing": ds.missing},
    }
    if shape_info is not None:
        out["shape"] = shape_info
    if flagged:
        out["conditions_changed"] = {
            "departments": flagged,
            "note": f"Conditions have changed in {', '.join(flagged)}: recent weeks count double against older ones.",
        }
    return out


COMPARED = (("leads", "new contacts"), ("new_subscribers", "new subscribers"), ("new_leads", "new leads"))


def compare(
    ds: DriverSet, start: Start, spec: Spec, history: History | None = None, start_after: Start | None = None
) -> dict[str, Any] | None:
    """A question that changes something, next to carrying on as now: the same futures (the same seed and draws), so
    the difference is the change and not chance. None for a question that changes nothing, or when either can't run.
    `start_after` is for a change to where the business stands today (a customer who leaves), not to a driver."""
    if spec.levers == Levers() and start_after is None:
        return None
    plain = spec.model_copy(update={"levers": Levers(), "assumptions": []})
    if history is not None:
        spec, _ = shaped(spec, history, ds.as_of)
        plain, _ = shaped(plain, history, ds.as_of)
    seed = spec.effective_seed()
    after = simulate(ds, start_after or start, spec)
    before = simulate(ds, start, plain.model_copy(update={"seed": seed}))
    if after.status != "ok" or before.status != "ok":
        return None
    cur, m = ds.currency, spec.months
    typical: dict[str, dict[str, float]] = {}
    parts: list[str] = []
    for name, words in (*COMPARED, ("revenue", "revenue"), ("profit", "profit")):
        if after.has(name) and before.has(name):
            a, b = float(np.median(after.total(name))), float(np.median(before.total(name)))
            typical[name] = {"before": b, "after": a}
            if name in ("revenue", "profit"):
                parts.append(f"{words} about {cards.money(a, cur)} instead of {cards.money(b, cur)}")
            elif name == "leads" or any(g.kind == name for g in spec.goals):
                parts.append(f"{words} about {a:,.0f} instead of {b:,.0f}")
    goals = []
    for g in spec.goals:
        ra, rb = after.goal_result(g), before.goal_result(g)
        if ra["probability"] is not None and rb["probability"] is not None:
            goals.append({"kind": g.kind, "label": g.label, "before": rb["probability"], "after": ra["probability"]})
            name = g.label or cards.KIND_WORDS[g.kind]
            now, then = cards.pct(ra["probability"]), cards.pct(rb["probability"])
            parts.append(f"{name} {now} likely either way" if now == then else f"{name} {now} likely instead of {then}")
    if not parts:
        return None
    text = f"Compared with carrying on as now, over the next {m} month{'s' * (m != 1)}: " + "; ".join(parts) + "."
    return {"typical": typical, "goals": goals, "text": text}


# ---------------------------------------------------------------- the default questions


def goal_from(g: Any, today: date, currency_minor: bool = True) -> Goal | None:
    """Turn the active growth goal into something the engine can score, or None if it isn't about money, deals, new
    subscribers or new leads."""
    months = max(1, min(36, round((g.deadline - today).days / 30.4)))
    left = max(float(g.target_value) - float(g.current_value or 0.0), 0.0)
    if g.metric in FUNNEL:  # new subscribers or new leads: the marketing goals, counted as GTM counts them
        return Goal(kind=g.metric, target=left, by_month=months, label=g.title)
    metric = f"{g.metric} {g.title}".lower()
    if g.unit == "currency_minor":
        kind = "mrr" if ("mrr" in metric or "recurring" in metric) else "revenue_total"
        # a revenue goal is worked out from what is still to earn; MRR is a level, not an amount to add up
        return Goal(kind=kind, target=float(g.target_value) if kind == "mrr" else left, by_month=months, label=g.title)
    if g.unit == "count" and any(w in metric for w in ("customer", "deal", "client", "sale")):
        return Goal(kind="deals_won", target=left, by_month=months, label=g.title)
    return None


async def active_goal(session: AsyncSession, business: Business) -> tuple[Goal | None, bool]:
    """The active growth goal as the engine scores it (None when it isn't one it can), and whether there is one."""
    from projectx.modules.gtm.models.strategy import Goal as GtmGoal

    active = (await session.execute(select(GtmGoal).where(GtmGoal.status == "active"))).scalars().first()
    if active is None:
        return None, False
    return goal_from(active, today_in(business.timezone)), True


async def defaults(session: AsyncSession, business: Business) -> dict[str, Any]:
    """Load what the three default questions need (database work), then work them out in a thread."""
    loaded = await load(session, business)
    goal, has_goal = await active_goal(session, business)
    return await asyncio.to_thread(compute_defaults, loaded, goal, has_goal, today_in(business.timezone))


def compute_defaults(loaded: Loaded, goal: Goal | None, has_goal: bool, today: date) -> dict[str, Any]:
    ds, start, flagged = loaded.ds, loaded.start, loaded.flagged
    out: dict[str, Any] = {"as_of": today.isoformat(), "currency": ds.currency}
    # 1. goal odds
    if goal is None:
        out["goal_odds"] = {
            "status": "no_goal",
            "note": "There's no active goal in money, deals, new subscribers or new leads to score."
            if has_goal
            else "There's no active goal yet.",
        }
    else:
        out["goal_odds"] = {
            "status": "ok",
            **analyze(ds, start, Spec(months=goal.by_month, goals=[goal]), flagged=flagged, history=loaded.history),
        }
    # 2. the next three months
    out["forecast"] = analyze(ds, start, Spec(months=3), flagged=flagged, history=loaded.history)
    # 3. the cheapest change
    out["cheapest_change"] = cheapest_change(ds, start, goal)
    return out


def cheapest_change(ds: DriverSet, start: Start, goal: Goal | None) -> dict[str, Any]:
    months = goal.by_month if goal else 3
    spec = Spec(months=months, goals=[goal] if goal else [])
    base = simulate(ds, start, spec)
    if base.status != "ok":
        return {"status": "needs_data", "missing": base.missing, "text": "There isn't enough on record to say yet."}
    if goal is not None and base.goal_hits(goal) is not None:
        hits0 = base.goal_hits(goal)
        assert hits0 is not None
        p0 = float(hits0.mean())
        if p0 >= TARGET_ODDS:
            return {
                "status": "not_needed",
                "odds": p0,
                "text": f"The goal is already {cards.pct(p0)} likely: nothing needs changing.",
            }
        metric = "odds"
    else:
        metric = "revenue"
    best: dict[str, Any] | None = None
    for key, (label, up_good) in LEVERS.items():
        d = ds.drivers.get(key)
        if d is None or d.distribution is None:
            continue
        if metric == "revenue" and key in ("paid_on_time_rate", "days_to_get_paid", "monthly_costs"):
            continue
        if goal is not None and goal.kind in FUNNEL and key != "leads_per_week":
            continue  # only new leads move new subscribers or leads
        for step in GRID:
            signed = step if up_good else -step
            moved = simulate(ds, start, spec.model_copy(update={"levers": apply(spec.levers, key, signed)}))
            if metric == "odds":
                assert goal is not None
                hits = moved.goal_hits(goal)
                reached = hits is not None and float(hits.mean()) >= TARGET_ODDS
                value = float(hits.mean()) if hits is not None else 0.0
            else:
                lift = float(np.median(moved.total("revenue")) / max(np.median(base.total("revenue")), 1.0) - 1)
                reached, value = lift >= TARGET_LIFT, lift
            if reached:
                if best is None or step < best["step"]:
                    best = {"driver": key, "label": label, "step": step, "signed": signed, "result": value}
                break  # a bigger nudge of the same driver is only a dearer way to the same place
    if best is None:
        return {
            "status": "none_found",
            "text": "No single driver, moved by up to half, gets there on its own: it needs several changes together.",
        }
    verb = "Raise" if best["signed"] > 0 else "Lower"
    reach = (
        f"takes the goal to {cards.pct(best['result'])} likely"
        if metric == "odds"
        else f"lifts typical revenue by {best['result']:.0%}"
    )
    return {
        "status": "ok",
        "driver": best["driver"],
        "label": best["label"],
        "nudge": best["signed"],
        "metric": metric,  # "odds": the goal's chance after the move; "revenue": the lift in typical revenue
        "result": best["result"],
        "text": f"The smallest single move: {verb.lower()} {best['label'].lower()} by {best['step']:.0%}; it {reach}. "
        "What that costs you in effort is yours to judge.",
    }
