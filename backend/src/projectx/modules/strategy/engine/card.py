"""Simulation engine, step 4: how sure are we, and the result card in plain words.

Confidence is worked out by code from four things, never asked of a model:
- how good the data is for the drivers that matter most to *this* answer (each driver's quality score, weighted by
  how much the answer moves when that driver moves: step 3),
- how much history there is (weeks of sales),
- how much the futures disagree (the width of the middle 80% against its centre),
- and a hard floor: under 8 weeks of sales history the answer can be at most "low"; under 26 weeks at most "medium".

The card's sentences are templates; every figure in them is filled in from the numbers. A model may later reword
them (step 7), but only if every figure survives the rewording unchanged.
"""

from __future__ import annotations

from typing import Any, Literal

import numpy as np

from projectx.kernel.money import per_whole
from projectx.modules.strategy.engine.drivers import REACH, DriverSet
from projectx.modules.strategy.engine.montecarlo import COUNT_KINDS, FUNNEL, LEVERS, Outcome, Spec

Level = Literal["high", "medium", "low", "none"]
FLOOR_LOW_WEEKS = 8
FLOOR_MEDIUM_WEEKS = 26

KIND_WORDS = {
    "revenue_total": "total revenue",
    "monthly_revenue": "revenue in a single month",
    "mrr": "monthly recurring revenue",
    "profit_total": "total profit",
    "cash_floor": "the lowest cash balance",
    "deals_won": "deals won",
    "new_subscribers": "new subscribers",
    "new_leads": "new leads",
}


def money(minor: float, currency: str) -> str:
    major = minor / per_whole(currency)
    sign = "-" if major < 0 else ""
    return f"{sign}{currency} {abs(major):,.0f}"


def pct(p: float) -> str:
    return f"{p * 100:.0f}%"


_REACH_LABELS = dict(REACH.values())  # driver key -> its plain label


def _label(key: str) -> str:
    if key in LEVERS:
        return LEVERS[key][0]
    return _REACH_LABELS.get(key) or key.replace("_", " ").capitalize()


def confidence(ds: DriverSet, outcome: Outcome, sens: dict[str, Any]) -> dict[str, Any]:
    if outcome.status != "ok":
        return {
            "level": "none",
            "score": 0.0,
            "reasons": [f"{_label(k)} has no data yet." for k in outcome.missing],
            "firm_up": [f"Record {_label(k).lower()} so it can be measured." for k in outcome.missing],
        }
    weights = {e["driver"]: abs(e["effect"]) for e in sens.get("effects", [])}
    floor = 0.05
    rows = [
        (ds.drivers[k], weights.get(k, 0.0) + floor)
        for k in LEVERS
        if k in ds.drivers and ds.drivers[k].distribution is not None and k in weights
    ] or [(d, 1.0) for d in ds.drivers.values() if d.in_tree and d.distribution is not None]
    total_w = sum(w for _, w in rows) or 1.0
    data = sum(d.quality.score * w for d, w in rows) / total_w
    history = min(ds.sales_weeks / 52, 1.0)
    rev = outcome.total_range("revenue" if outcome.has("revenue") else "leads")
    width = (rev["p90"] - rev["p10"]) / max(abs(rev["p50"]), 1.0)
    steady = 1 / (1 + width)
    score = 0.45 * data + 0.25 * history + 0.30 * steady
    level: Level = "high" if score >= 0.7 else "medium" if score >= 0.45 else "low"
    capped = None
    if ds.sales_weeks < FLOOR_LOW_WEEKS:
        level, capped = "low", FLOOR_LOW_WEEKS
    elif ds.sales_weeks < FLOOR_MEDIUM_WEEKS and level == "high":
        level, capped = "medium", FLOOR_MEDIUM_WEEKS
    reasons: list[str] = []
    if capped:
        reasons.append(
            f"There are only {ds.sales_weeks:.0f} weeks of sales history; under {capped} weeks caps this answer."
        )
    ranked = sorted(rows, key=lambda r: r[1], reverse=True)[:5]
    firm: list[str] = []
    for d, _ in ranked:
        if d.quality.status != "measured":
            reasons.append(
                f"{d.label} rests on {d.quality.observations} data "
                f"point{'s' * (d.quality.observations != 1)} ({d.quality.status})."
            )
            firm.append(f"More history on {d.label.lower()}.")
    if width > 0.8 and outcome.has("revenue"):
        reasons.append(
            f"The futures disagree widely: the middle 80% of total revenue runs from {money(rev['p10'], ds.currency)} "
            f"to {money(rev['p90'], ds.currency)}."
        )
    elif width > 0.8:
        reasons.append(
            f"The futures disagree widely: the middle 80% of new contacts runs from {rev['p10']:,.0f} "
            f"to {rev['p90']:,.0f}."
        )
    for k in sens.get("unknown", []):
        reasons.append(f"{_label(k)} isn't measured yet, so it isn't weighed.")
        firm.append(f"Record {_label(k).lower()}.")
    reasons.extend(outcome.notes)
    return {
        "level": level,
        "score": round(score, 3),
        "parts": {"data": round(data, 3), "history": round(history, 3), "steadiness": round(steady, 3)},
        "reasons": reasons,
        "firm_up": firm,
    }


def card(ds: DriverSet, spec: Spec, outcome: Outcome, sens: dict[str, Any], conf: dict[str, Any]) -> dict[str, Any]:
    """The result in plain words: the answer, the range, the odds, what would help most, and how much to trust it."""
    cur = ds.currency
    if outcome.status != "ok":
        return {
            "headline": "There isn't enough on record to run this yet.",
            "lines": [f"Missing: {', '.join(_label(k).lower() for k in outcome.missing)}."],
            "confidence": conf,
            "changes": [],
            "goals": [],
        }
    m = spec.months
    over = f"Over the next {m} month{'s' * (m != 1)}"
    lines: list[str] = []
    about_people = bool(spec.goals) and all(g.kind in FUNNEL for g in spec.goals)
    if about_people or not outcome.has("revenue"):  # a question about new contacts answers that first
        new = outcome.total_range("leads")
        lines.append(
            f"{over}, new contacts most likely come to about {new['p50']:,.0f}, "
            f"and four times in five land between {new['p10']:,.0f} and {new['p90']:,.0f}."
        )
    if outcome.has("revenue"):
        rev = outcome.total_range("revenue")
        lines.append(
            f"{over if not lines else 'Over the same months'}, revenue most likely comes to about "
            f"{money(rev['p50'], cur)}, and four times in five lands between {money(rev['p10'], cur)} and "
            f"{money(rev['p90'], cur)}."
        )
    elif "revenue" in outcome.unavailable:
        lines.append(outcome.unavailable["revenue"])
    if outcome.has("profit"):
        pr = outcome.total_range("profit")
        lines.append(
            f"Profit most likely comes to {money(pr['p50'], cur)} "
            f"(between {money(pr['p10'], cur)} and {money(pr['p90'], cur)})."
        )
    if outcome.has("cash"):
        low = outcome.series["cash"].min(axis=1)
        p10 = float(np.percentile(low, 10))
        lines.append(f"Cash is unlikely to dip below {money(p10, cur)} (nine times in ten it stays above that).")
    goals: list[dict[str, Any]] = []
    for g in spec.goals:
        r = outcome.goal_result(g)
        name = g.label or KIND_WORDS[g.kind]
        target = f"{g.target:,.0f}" if g.kind in COUNT_KINDS else money(g.target, cur)
        if r["probability"] is None:
            text = f"{name}: can't say yet. {r['reason']}"
        else:
            text = (
                f"{name}: {pct(r['probability'])} chance of reaching {target} by month {r['by_month']} "
                f"(somewhere between {pct(r['low'])} and {pct(r['high'])})."
            )
        goals.append({"goal": r, "text": text})
        lines.append(text)
    changes = []
    for e in sens.get("top", []):
        if e["target"] == "goal odds":
            effect = f"raises the odds by about {abs(e['effect']) * 100:.0f} points"
        elif e["target"] == "the goal's number":
            effect = f"moves the typical result by about {abs(e['effect']):.0%}"
        elif e["target"] == "typical new contacts":
            effect = f"raises typical new contacts by about {abs(e['effect']):.0%}"
        else:
            effect = f"raises typical revenue by about {abs(e['effect']):.0%}"
        verb = "Raise" if e["swing"] > 0 else "Lower"
        changes.append({**e, "text": f"{verb} {e['label'].lower()} by {abs(e['swing']):.0%}: {effect}."})
    if changes:
        lines.append("What would help most: " + " ".join(c["text"] for c in changes))
    lines.append(f"How far to trust this: {conf['level']}." + (f" {conf['reasons'][0]}" if conf["reasons"] else ""))
    headline = lines[0]
    return {
        "headline": headline,
        "lines": lines,
        "goals": goals,
        "changes": changes,
        "confidence": conf,
        "drivers_used": {k: d.note for k, d in ds.drivers.items() if d.in_tree and d.distribution is not None},
    }
