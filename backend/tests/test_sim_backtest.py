"""Simulation engine, step 6: backtest and calibration, against businesses whose true numbers are known."""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import date, timedelta

import numpy as np

from projectx.modules.strategy.engine.backtest import backtest, summarize
from projectx.modules.strategy.engine.history import DealRec, History, Lead, RetainerRec

TODAY = date(2026, 11, 30)


def business(
    weeks: int = 100,
    seed: int = 1,
    win_rate: Callable[[int], float] = lambda w: 0.30,
    leads_per_week: Callable[[int], float] = lambda w: 5.0,
) -> History:
    """A business simulated week by week from known numbers, with every record the engine reads kept consistent:
    40% of leads become a deal, a deal closes after 17 days, 25% of wins are retainers (6% cancel a month).
    Revenue is booked the day a one-time deal closes and every 30 days a retainer is still paying."""
    rnd = random.Random(seed)
    nrng = np.random.default_rng(seed)
    start = TODAY - timedelta(weeks=weeks)
    h = History(currency="USD", started_on=start)
    key = 0
    for w in range(weeks):
        for _ in range(int(nrng.poisson(leads_per_week(w)))):
            arrived = start + timedelta(weeks=w, days=rnd.randrange(7))
            h.leads.append(Lead(key, arrived, "referral"))
            if rnd.random() < 0.40:
                created = arrived + timedelta(days=3)
                closed = created + timedelta(days=14)
                if closed >= TODAY:
                    h.deals.append(DealRec(created, "one_time", 0, None, None, key, arrived))
                else:
                    won = rnd.random() < win_rate(w)
                    retainer = won and rnd.random() < 0.25
                    value = 80_000 if retainer else int(rnd.lognormvariate(np.log(200_000), 0.3))
                    h.deals.append(
                        DealRec(
                            created,
                            "retainer" if retainer else "one_time",
                            value,
                            closed,
                            won,
                            key,
                            arrived,
                            None if won else "price",
                        )
                    )
                    if won and retainer:
                        ended = None
                        for m in range(1, 60):
                            if rnd.random() < 0.06:
                                ended = closed + timedelta(days=30 * m)
                                break
                        h.retainers.append(RetainerRec(closed, value, ended))
                    elif won:
                        h.income.append((closed, value))
            key += 1
    for r in h.retainers:
        k = 1
        while (day := r.started + timedelta(days=30 * k)) < TODAY and (r.ended is None or day < r.ended):
            h.income.append((day, r.monthly_minor))
            k += 1
    for d in range(weeks * 7):
        h.expenses.append((start + timedelta(days=d), 20_000))
    return h


def test_a_steady_business_is_forecast_within_its_own_ranges() -> None:
    out = backtest(business(), TODAY)
    assert out["n"] >= 10
    assert 0.6 <= out["coverage_80"] <= 1.0, out
    assert abs(out["bias"]) < 0.25, out
    assert out["verdict"] in ("calibrated", "underconfident")
    assert sum(out["percentile_histogram"]) == out["n"]


def test_a_business_that_changed_is_caught_as_overconfident_or_biased() -> None:
    out = backtest(business(win_rate=lambda w: 0.30 if w < 60 else 0.0), TODAY)
    assert out["bias"] > 0.2  # the forecasts kept expecting the old win rate
    assert out["verdict"] in ("overconfident", "biased") and "ran high" in out["note"]
    assert out["bias"] > backtest(business(), TODAY)["bias"] + 0.25


def test_too_few_past_dates_says_so_instead_of_a_verdict() -> None:
    out = backtest(business(weeks=30), TODAY)
    assert out["verdict"] == "not_enough_history" and out["n"] < 6
    assert backtest(History(currency="USD", started_on=TODAY - timedelta(weeks=5)), TODAY)["n"] == 0


def test_the_forecast_never_sees_what_happened_after_its_origin() -> None:
    good, bad = business(weeks=80), business(weeks=80, win_rate=lambda w: 0.30 if w < 60 else 0.0)
    a, b = backtest(good, TODAY, limit=12), backtest(bad, TODAY, limit=12)
    early_a, early_b = a["origins"][0], b["origins"][0]  # the oldest origin is 16+ weeks before the change
    assert early_a["origin"] == early_b["origin"]
    assert early_a["p50"] == early_b["p50"] and early_a["p10"] == early_b["p10"]


def test_overconfident_ranges_come_with_a_widening_factor() -> None:
    rows = [
        {
            "in_80": False,
            "in_50": False,
            "error": 0.0,
            "percentile": 0.99,
            "p10": 90.0,
            "p50": 100.0,
            "p90": 110.0,
            "actual": a,
        }
        for a in (140.0, 60.0, 130.0, 65.0, 125.0, 70.0, 100.0)
    ]
    out = summarize(rows)
    assert out["verdict"] == "overconfident" and out["widen_ranges_by"] > 2.0


def test_the_same_history_gives_the_same_report() -> None:
    assert backtest(business(), TODAY) == backtest(business(), TODAY)
