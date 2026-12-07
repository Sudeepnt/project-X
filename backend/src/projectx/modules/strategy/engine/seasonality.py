"""Simulation engine, step 8: trend and seasonality, only when the history can support them, and the change detector.

Seasonality (the same months running high or low every year) needs at least two full cycles to be told apart from
chance: 24 months of booked revenue. With less, nothing is applied and the card says why. With two or more:
- Each calendar month gets an index: its revenue against the average of its own year. Where the years disagree about
  whether a month is high or low, the index is pulled hard towards 1 (no effect); where they agree, it is kept.
- Indices are clipped to 0.5 to 2.0 and then scaled so a year averages exactly 1: seasonality moves revenue around
  the year, it never adds or removes any.
Trend needs at least 6 months of revenue, a clear slope (more than 2 standard errors from zero on a straight line
through the logarithm of monthly revenue) and is capped at 5% a month; otherwise it is zero.
Both apply to new leads, the front of the driver tree, as the multipliers `Spec.season` and `Spec.trend_per_month`.

The change detector (spine/brain/detector.py) feeds in through the half-life: when it has flagged a department as
changed, older weeks count half as long (see `run.load`), so the drivers lean harder on the new conditions.
"""

from __future__ import annotations

import calendar
import math
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

import numpy as np

from projectx.modules.strategy.engine.history import History

MIN_SEASON_MONTHS = 24
MIN_TREND_MONTHS = 6
TREND_CAP = 0.05
INDEX_RANGE = (0.5, 2.0)


def monthly_revenue(history: History, as_of: date) -> list[tuple[int, int, float]]:
    """(year, month, revenue) for every full calendar month before `as_of`, from the first month with revenue."""
    sums: defaultdict[tuple[int, int], float] = defaultdict(float)
    for d, v in history.income:
        if d < as_of:
            sums[(d.year, d.month)] += v
    if not sums:
        return []
    first = min(sums)
    last = (as_of.year, as_of.month)  # the month in progress is not full
    out, y, m = [], first[0], first[1]
    while (y, m) < last:
        out.append((y, m, sums.get((y, m), 0.0)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def trend(series: list[tuple[int, int, float]]) -> tuple[float, str]:
    """Monthly growth (0.02 = 2% a month) and why it is or is not used."""
    values = [v for _, _, v in series[-12:]]
    if len(values) < MIN_TREND_MONTHS:
        return 0.0, f"Under {MIN_TREND_MONTHS} full months of revenue: no trend applied."
    if min(values) <= 0:
        return 0.0, "Some recent months had no revenue, so a growth rate would mislead: no trend applied."
    x = np.arange(len(values), dtype=float)
    y = np.log(values)
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - (slope * x + intercept)
    se = math.sqrt(float((resid**2).sum() / (len(values) - 2)) / float(((x - x.mean()) ** 2).sum()))
    if se == 0 or abs(slope) < 2 * se:
        return 0.0, "Revenue shows no clear trend (the slope is within what chance would give): none applied."
    rate = max(-TREND_CAP, min(TREND_CAP, math.expm1(slope)))
    return rate, f"Revenue has been {'growing' if rate > 0 else 'shrinking'} about {abs(rate):.1%} a month; applied."


def season_indices(series: list[tuple[int, int, float]]) -> tuple[dict[int, float] | None, str]:
    """An index per calendar month (1..12), or None with the reason it can't be told yet."""
    if len(series) < MIN_SEASON_MONTHS:
        return None, (
            f"{len(series)} full months of revenue; seasonality needs {MIN_SEASON_MONTHS} (two full years) "
            "before it can be told from chance: none applied."
        )
    by_year: defaultdict[int, dict[int, float]] = defaultdict(dict)
    for y, m, v in series:
        by_year[y][m] = v
    years = [y for y, months in by_year.items() if len(months) == 12]
    if len(years) < 2:
        return None, "Fewer than two complete calendar years of revenue: no seasonality applied."
    per_month: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    for y in years:
        mean = sum(by_year[y].values()) / 12
        if mean <= 0:
            continue
        for m in range(1, 13):
            per_month[m].append(by_year[y][m] / mean)
    if any(len(v) < 2 for v in per_month.values()):
        return None, "Revenue was zero for a whole year, so seasonality can't be measured."
    raw: dict[int, float] = {}
    for m, vals in per_month.items():
        centre = float(np.mean(vals))
        agree = all(v > 1 for v in vals) or all(v < 1 for v in vals)
        raw[m] = centre if agree else 1.0 + (centre - 1.0) * 0.25  # years disagree: mostly ignore it
        raw[m] = max(INDEX_RANGE[0], min(INDEX_RANGE[1], raw[m]))
    scale = sum(raw.values()) / 12
    return {
        m: v / scale for m, v in raw.items()
    }, "Months that ran high or low in every year on record are weighted that way."


def shape(history: History, as_of: date, months: int) -> dict[str, Any]:
    """What to put into a `Spec`: a multiplier per forecast month and a monthly drift, plus plain-words notes."""
    series = monthly_revenue(history, as_of)
    drift, drift_note = trend(series)
    idx, season_note = season_indices(series)
    season: list[float] | None = None
    if idx is not None:
        # Forecast month i covers 30.4 days from `as_of`; its season is the calendar month at its midpoint.
        season = [round(idx[(as_of + timedelta(days=15 + 30.4 * i)).month], 4) for i in range(months)]
    return {
        "season": season,
        "trend_per_month": round(drift, 4),
        "notes": [season_note, drift_note],
        "months_of_revenue": len(series),
        "season_applied": season is not None,
        "trend_applied": drift != 0.0,
        "indices": None if idx is None else {calendar.month_abbr[m]: round(v, 3) for m, v in idx.items()},
    }
