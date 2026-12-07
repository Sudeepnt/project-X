"""Simulation engine, step 6: did the forecasts come true? Backtest and calibration.

For each past date (an "origin"), the engine stands there knowing only what was known then (step 1 guarantees this),
forecasts the next few months of revenue, and the forecast is set beside what actually happened. Across origins:
- Coverage: how often the real revenue fell inside the 50% and 80% ranges. A well-calibrated forecast covers about
  half of the time inside its middle 50% and four times in five inside its middle 80%.
- Bias: whether the middle forecast runs high or low on average, and by how much.
- Error: the typical size of the miss.
- A verdict: not_enough_history (fewer than 6 origins), calibrated, biased (the ranges hold but the middle runs
  consistently high or low), overconfident (ranges too narrow: real life keeps landing outside them) or
  underconfident (ranges so wide they say little). For an overconfident forecast the
  report gives the factor to widen the ranges by.
The report never changes the engine by itself: staff and the weekly review read it.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np

from projectx.modules.strategy.engine.drivers import extract
from projectx.modules.strategy.engine.history import History
from projectx.modules.strategy.engine.montecarlo import DEFAULT_RUNS, Spec, simulate, start_state

DAYS_PER_MONTH = 30.4
MIN_WEEKS_BEFORE = 12  # an origin needs this much history to forecast from
MIN_ORIGINS = 6
COVER_80 = (0.60, 0.95)
COVER_50 = (0.30, 0.75)
BIAS_LIMIT = 0.20


def _actual(history: History, start: date, end: date) -> float:
    return float(sum(v for d, v in history.income if start <= d < end))


def origins(history: History, today: date, horizon_months: int, step_weeks: int, limit: int) -> list[date]:
    window = timedelta(days=round(DAYS_PER_MONTH * horizon_months))
    first_ok = history.started_on + timedelta(weeks=MIN_WEEKS_BEFORE)
    out: list[date] = []
    o = today - window
    while o >= first_ok and len(out) < limit:
        out.append(o)
        o -= timedelta(weeks=step_weeks)
    return sorted(out)


def backtest(
    history: History,
    today: date,
    *,
    horizon_months: int = 3,
    step_weeks: int = 4,
    limit: int = 12,
    runs: int = DEFAULT_RUNS,
    half_life_weeks: float = 8.0,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    skipped = 0
    for o in origins(history, today, horizon_months, step_weeks, limit):
        ds = extract(history, o, half_life_weeks=half_life_weeks)
        res = simulate(
            ds, start_state(history, ds), Spec(months=horizon_months, runs=runs, seed=int(o.strftime("%Y%m%d")))
        )
        if res.status != "ok":
            skipped += 1
            continue
        total = res.total("revenue")
        p10, p25, p50, p75, p90 = (float(x) for x in np.percentile(total, [10, 25, 50, 75, 90]))
        actual = _actual(history, o, o + timedelta(days=round(DAYS_PER_MONTH * horizon_months)))
        rows.append(
            {
                "origin": o.isoformat(),
                "p10": p10,
                "p50": p50,
                "p90": p90,
                "actual": actual,
                "in_80": p10 <= actual <= p90,
                "in_50": p25 <= actual <= p75,
                "error": (p50 - actual) / max(abs(actual), 1.0),
                "percentile": float((total <= actual).mean()),
            }
        )
    return {"horizon_months": horizon_months, "origins": rows, "skipped_for_missing_data": skipped, **summarize(rows)}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0, "verdict": "not_enough_history", "note": "No past date had enough history to forecast from."}
    cover80 = sum(r["in_80"] for r in rows) / n
    cover50 = sum(r["in_50"] for r in rows) / n
    bias = float(np.mean([r["error"] for r in rows]))
    mape = float(np.mean([abs(r["error"]) for r in rows]))
    pit = np.histogram([r["percentile"] for r in rows], bins=5, range=(0, 1))[0].tolist()
    out: dict[str, Any] = {
        "n": n,
        "coverage_80": round(cover80, 3),
        "coverage_50": round(cover50, 3),
        "bias": round(bias, 3),
        "typical_miss": round(mape, 3),
        "percentile_histogram": pit,  # flat = calibrated; piled at the ends = ranges too narrow
    }
    if n < MIN_ORIGINS:
        out.update(
            verdict="not_enough_history", note=f"Only {n} past dates to check against; {MIN_ORIGINS} are needed."
        )
        return out
    if cover80 < COVER_80[0] or cover50 < COVER_50[0]:
        verdict, note = (
            "overconfident",
            "Real revenue landed outside the forecast range more often than it should have.",
        )
        out["widen_ranges_by"] = widen_factor(rows)
    elif cover80 > COVER_80[1] and cover50 > COVER_50[1]:
        verdict, note = "underconfident", "The forecast ranges are wider than they need to be."
    else:
        verdict, note = "calibrated", "The ranges held up against what happened."
    if abs(bias) > BIAS_LIMIT:
        note += f" The middle forecast ran {'high' if bias > 0 else 'low'} by about {abs(bias):.0%} on average."
        if verdict == "calibrated":
            verdict = "biased"
    out.update(verdict=verdict, note=note)
    return out


def widen_factor(rows: list[dict[str, Any]]) -> float:
    """The smallest widening of the 10-90 range around the middle that would have covered 80% of the real results."""
    for k in np.arange(1.0, 4.01, 0.25):
        hit = 0
        for r in rows:
            lo, hi = r["p50"] - k * (r["p50"] - r["p10"]), r["p50"] + k * (r["p90"] - r["p50"])
            hit += lo <= r["actual"] <= hi
        if hit / len(rows) >= 0.8:
            return round(float(k), 2)
    return 4.0
