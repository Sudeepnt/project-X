"""Simulation engine, steps 2 to 5: the futures, what moves them, how sure we are, and the default questions.

Known-answer tests use drivers with exact values so the right answer can be worked out by hand.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest
from pydantic import ValidationError

from projectx.modules.strategy.engine import card as cards
from projectx.modules.strategy.engine.drivers import Distribution, Driver, DriverSet, Quality
from projectx.modules.strategy.engine.montecarlo import (
    WEEKS_PER_MONTH,
    Goal,
    Levers,
    Spec,
    Start,
    simulate,
)
from projectx.modules.strategy.engine.run import analyze, cheapest_change
from projectx.modules.strategy.engine.sensitivity import sensitivity

AS_OF = date(2026, 11, 30)
GOOD = Quality(100, 100.0, 52.0, 0.5, 1.0, 0.9, "measured")


def fixed(v: float) -> Distribution:
    return Distribution("fixed", {"value": v})


def make_ds(sales_weeks: float = 52.0, quality: Quality = GOOD, **dists: Distribution | None) -> DriverSet:
    drivers = {
        k: Driver(k, k, "share", dist, quality if dist else Quality(0, 0.0, 0.0, None, 0.0, 0.0, "missing"), "test")
        for k, dist in dists.items()
    }
    return DriverSet(AS_OF, "USD", 8.0, drivers, quality.score, sales_weeks)


def tree(sales_weeks: float = 52.0, quality: Quality = GOOD, **over: Distribution | None) -> DriverSet:
    base: dict[str, Distribution | None] = {
        "leads_per_week": fixed(10),
        "qualify_rate": fixed(0.5),
        "win_rate": fixed(0.5),
        "retainer_share": fixed(0.2),
        "one_time_deal_size": fixed(100_000),
        "retainer_monthly_fee": fixed(10_000),
        "retainer_churn_monthly": fixed(0.1),
        "paid_on_time_rate": fixed(1.0),
        "days_to_get_paid": fixed(0.0),
        "monthly_costs": Distribution("normal", {"mean": 500_000, "sd": 0.0, "floor": 0.0}),
        "cash_on_hand": fixed(1_000_000),
    }
    base.update(over)
    return make_ds(sales_weeks, quality, **base)


START = Start(
    cash_minor=1_000_000, retainer_count=0, retainer_mrr_minor=0.0, receivable_minor=0.0, receivable_in_months=0
)


def expected_revenue(months: int) -> list[float]:
    won = 10 * WEEKS_PER_MONTH * 0.5 * 0.5
    one_time = won * 0.8 * 100_000
    new_fee = won * 0.2 * 10_000
    mrr, out = 0.0, []
    for _ in range(months):
        mrr *= 0.9
        out.append(one_time + mrr)
        mrr += new_fee
    return out


# ---------------------------------------------------------------- step 2


def test_known_answer_matches_hand_arithmetic() -> None:
    res = simulate(tree(), START, Spec(months=12, seed=7))
    assert res.status == "ok" and res.spec.runs >= 10_000
    got = res.series["revenue"].mean(axis=0)
    want = np.array(expected_revenue(12))
    assert np.allclose(got, want, rtol=0.02), (got, want)
    assert abs(res.series["won"].sum(axis=1).mean() - 12 * 10 * WEEKS_PER_MONTH * 0.25) < 1.5


def test_same_question_same_answer_and_a_new_seed_is_a_new_answer() -> None:
    a = simulate(tree(), START, Spec(months=6, seed=1))
    b = simulate(tree(), START, Spec(months=6, seed=1))
    c = simulate(tree(), START, Spec(months=6, seed=2))
    assert np.array_equal(a.series["revenue"], b.series["revenue"])
    assert not np.array_equal(a.series["revenue"], c.series["revenue"])
    d1 = simulate(tree(), START, Spec(months=6))  # no seed: derived from the question
    d2 = simulate(tree(), START, Spec(months=6))
    assert d1.seed == d2.seed and np.array_equal(d1.series["revenue"], d2.series["revenue"])


def test_at_least_ten_thousand_futures() -> None:
    with pytest.raises(ValidationError):
        Spec(runs=9_999)
    assert simulate(tree(), START, Spec(months=2)).series["revenue"].shape == (10_000, 2)


def test_the_bounds_of_a_question_are_enforced() -> None:
    for bad in (
        {"months": 0},
        {"months": 37},
        {"levers": {"factors": {"leads_per_week": 11}}},
        {"levers": {"factors": {"not_a_driver": 1.1}}},
        {"goals": [{"kind": "mrr", "target": 1, "by_month": 99}]},
        {"trend_per_month": 0.5},
    ):
        with pytest.raises(ValidationError):
            Spec(**bad)


def test_missing_data_is_said_not_guessed() -> None:
    res = simulate(
        make_ds(leads_per_week=fixed(5), qualify_rate=None, win_rate=None, one_time_deal_size=None), START, Spec()
    )
    assert res.status == "needs_data"
    assert set(res.missing) == {"qualify_rate", "win_rate", "one_time_deal_size"}
    assert res.series == {} and res.view()["status"] == "needs_data"


def test_no_cash_data_means_no_cash_answer_but_revenue_still_works() -> None:
    ds = tree(paid_on_time_rate=None, days_to_get_paid=None)
    goals = [
        Goal(kind="revenue_total", target=1, by_month=6),
        Goal(kind="cash_floor", target=0, by_month=6),
    ]
    res = simulate(ds, START, Spec(months=6, goals=goals, seed=3))
    assert res.status == "ok" and "cash" not in res.series and "profit" in res.series
    rev, cash = (res.goal_result(g) for g in goals)
    assert rev["probability"] == 1.0
    assert cash["probability"] is None and "Cash can't be worked out" in cash["reason"]


def test_no_costs_means_no_profit_answer() -> None:
    res = simulate(tree(monthly_costs=None), START, Spec(months=3, seed=3))
    assert "profit" not in res.series and "cash" not in res.series
    assert "costs" in res.unavailable["profit"]


def test_goal_odds_follow_the_numbers() -> None:
    spec = Spec(
        months=6,
        seed=5,
        goals=[
            Goal(kind="revenue_total", target=1, by_month=6),
            Goal(kind="revenue_total", target=10**12, by_month=6),
            Goal(kind="monthly_revenue", target=0, by_month=1),
        ],
    )
    res = simulate(tree(), START, spec)
    hit, miss, zero = (res.goal_result(g) for g in spec.goals)
    assert hit["probability"] == 1.0 and miss["probability"] == 0.0 and zero["probability"] == 1.0
    median = float(np.median(res.total("revenue")))
    mid = simulate(
        tree(), START, spec.model_copy(update={"goals": [Goal(kind="revenue_total", target=median, by_month=6)]})
    )
    r = mid.goal_result(mid.spec.goals[0])
    assert 0.45 < r["probability"] < 0.55 and r["low"] < r["probability"] < r["high"]


def test_cash_is_the_books_worked_out_by_hand_when_everyone_pays_at_once() -> None:
    res = simulate(tree(), START, Spec(months=4, seed=9))
    rev, profit, cash = res.series["revenue"], res.series["profit"], res.series["cash"]
    assert np.allclose(profit, rev - 500_000)  # costs have no spread here
    assert np.allclose(cash, 1_000_000 + np.cumsum(profit, axis=1))


def test_slow_payers_delay_cash_by_the_days_it_takes() -> None:
    prompt = simulate(tree(), START, Spec(months=3, seed=9))
    slow = simulate(tree(days_to_get_paid=fixed(30.0)), START, Spec(months=3, seed=9))
    assert np.allclose(slow.series["cash"][:, 0], 1_000_000 - 500_000)  # nothing paid in month one
    assert np.allclose(slow.series["cash"][:, 1] - slow.series["cash"][:, 0], prompt.series["revenue"][:, 0] - 500_000)


def test_late_payers_arrive_a_month_after_the_ones_on_time() -> None:
    ds = tree(paid_on_time_rate=fixed(0.5))
    res = simulate(ds, START, Spec(months=3, seed=4))
    rev = res.series["revenue"]
    cash_in = np.diff(res.series["cash"], axis=1, prepend=1_000_000) + 500_000
    assert np.allclose(cash_in[:, 0], 0.5 * rev[:, 0])
    assert np.allclose(cash_in[:, 1], 0.5 * rev[:, 1] + 0.5 * rev[:, 0])


def test_money_already_owed_to_the_business_arrives() -> None:
    owed = Start(1_000_000, 0, 0.0, 400_000.0, 0.0)
    res = simulate(tree(leads_per_week=fixed(0)), owed, Spec(months=2, seed=1))
    assert np.allclose(res.series["revenue"], 0)
    assert np.allclose(res.series["cash"][:, 0], 1_000_000 + 400_000 - 500_000)


def test_retainers_already_paying_keep_paying_until_they_cancel() -> None:
    held = Start(1_000_000, 10, 100_000.0, 0.0, 0.0)
    ds = tree(leads_per_week=fixed(0), retainer_churn_monthly=fixed(0.0))
    res = simulate(ds, held, Spec(months=3, seed=1))
    assert np.allclose(res.series["recurring"], 100_000)
    gone = simulate(tree(leads_per_week=fixed(0), retainer_churn_monthly=fixed(1.0)), held, Spec(months=3, seed=1))
    assert np.allclose(gone.series["recurring"], 0)


def test_no_leads_is_no_revenue() -> None:
    res = simulate(tree(leads_per_week=fixed(0)), START, Spec(months=3, seed=1))
    assert res.series["revenue"].max() == 0 and res.series["won"].max() == 0


def test_levers_move_only_what_they_name() -> None:
    base = simulate(tree(), START, Spec(months=6, seed=11))
    up = simulate(tree(), START, Spec(months=6, seed=11, levers=Levers(factors={"one_time_deal_size": 1.5})))
    assert up.series["revenue"].mean() > base.series["revenue"].mean() * 1.3
    assert np.array_equal(up.series["won"], base.series["won"])  # the number of deals is untouched
    cost = simulate(tree(), START, Spec(months=6, seed=11, levers=Levers(extra_monthly_cost_minor=100_000)))
    assert np.array_equal(cost.series["revenue"], base.series["revenue"])
    assert np.allclose(base.series["profit"] - cost.series["profit"], 100_000)
    injected = simulate(tree(), START, Spec(months=6, seed=11, levers=Levers(cash_injection_minor=2_000_000)))
    assert np.allclose(injected.series["cash"] - base.series["cash"], 2_000_000)


def test_a_change_can_start_later() -> None:
    base = simulate(tree(), START, Spec(months=6, seed=2))
    late = simulate(tree(), START, Spec(months=6, seed=2, levers=Levers(extra_monthly_cost_minor=50_000, from_month=4)))
    delta = (base.series["profit"] - late.series["profit"]).mean(axis=0)
    assert np.allclose(delta, [0, 0, 0, 50_000, 50_000, 50_000])


def test_extra_sales_hires_ramp_up() -> None:
    base = simulate(tree(), START, Spec(months=6, seed=2))
    hire = simulate(
        tree(), START, Spec(months=6, seed=2, levers=Levers(extra_won_deals_per_month=2, ramp_months=3, from_month=2))
    )
    extra = (hire.series["won"] - base.series["won"]).mean(axis=0)
    assert abs(extra[0]) < 0.1 and extra[1] < extra[2] < extra[3] + 0.2 and abs(extra[5] - 2) < 0.2


def test_season_and_trend_shape_the_leads() -> None:
    base = simulate(tree(), START, Spec(months=4, seed=2))
    shaped = simulate(tree(), START, Spec(months=4, seed=2, season=[1.0, 2.0, 1.0, 1.0]))
    won = shaped.series["won"].mean(axis=0) / base.series["won"].mean(axis=0)
    assert 1.8 < won[1] < 2.2 and 0.9 < won[0] < 1.1
    grow = simulate(tree(), START, Spec(months=4, seed=2, trend_per_month=0.1))
    assert grow.series["won"].mean(axis=0)[3] > base.series["won"].mean(axis=0)[3] * 1.3


def test_one_and_thirty_six_months_both_run() -> None:
    assert simulate(tree(), START, Spec(months=1, seed=1)).series["revenue"].shape[1] == 1
    assert simulate(tree(), START, Spec(months=36, seed=1)).series["revenue"].shape[1] == 36


def test_a_goal_beyond_the_run_is_checked_at_its_end_and_says_so() -> None:
    res = simulate(tree(), START, Spec(months=3, seed=1, goals=[Goal(kind="mrr", target=1, by_month=12)]))
    assert res.goal_result(res.spec.goals[0])["by_month"] == 3
    assert any("end of the run" in n for n in res.notes)


def test_a_spread_driver_widens_the_range() -> None:
    wide = tree(win_rate=Distribution("beta", {"a": 1.0, "b": 1.0}))
    tight = tree(win_rate=Distribution("beta", {"a": 200.0, "b": 200.0}))
    rw = simulate(wide, START, Spec(months=6, seed=3)).total_range("revenue")
    rt = simulate(tight, START, Spec(months=6, seed=3)).total_range("revenue")
    assert (rw["p90"] - rw["p10"]) > 2 * (rt["p90"] - rt["p10"])


# ---------------------------------------------------------------- step 3: what moves the answer


def test_the_drivers_that_scale_revenue_one_for_one_rank_first() -> None:
    sens = sensitivity(tree(), START, Spec(months=6, seed=3))
    assert sens["status"] == "ok" and sens["target"] == "typical revenue"
    top = {e["driver"] for e in sens["top"]}
    assert top == {"leads_per_week", "qualify_rate", "win_rate"}
    for e in sens["top"]:
        assert 0.15 < e["effect"] < 0.25 and e["real"]  # 20% more of any of them is about 20% more revenue
    by = {e["driver"]: e for e in sens["effects"]}
    assert by["one_time_deal_size"]["effect"] < by["win_rate"]["effect"]  # only part of revenue is one-time
    assert "paid_on_time_rate" not in by  # cash drivers never move revenue, so they aren't weighed against it


def test_cash_drivers_are_weighed_when_the_question_is_about_cash() -> None:
    goal = Goal(kind="cash_floor", target=1_000_000, by_month=6)
    ds = tree(paid_on_time_rate=Distribution("beta", {"a": 8.0, "b": 2.0}), days_to_get_paid=fixed(45.0))
    sens = sensitivity(ds, START, Spec(months=6, seed=3, goals=[goal]))
    assert {"paid_on_time_rate", "days_to_get_paid", "monthly_costs"} <= {e["driver"] for e in sens["effects"]}


def test_a_nudge_inside_the_noise_is_not_offered() -> None:
    ds = tree(retainer_monthly_fee=fixed(1))  # retainers worth nothing: raising their fee changes nothing real
    by = {e["driver"]: e for e in sensitivity(ds, START, Spec(months=6, seed=3))["effects"]}
    assert by["retainer_monthly_fee"]["real"] is False
    assert "retainer_monthly_fee" not in {e["driver"] for e in sensitivity(ds, START, Spec(months=6, seed=3))["top"]}


def test_unknown_drivers_are_listed_not_ranked() -> None:
    ds = tree(retainer_share=None, retainer_monthly_fee=None, retainer_churn_monthly=None)
    sens = sensitivity(ds, START, Spec(months=6, seed=3))
    assert {"retainer_share", "retainer_monthly_fee", "retainer_churn_monthly"} <= set(sens["unknown"])
    assert not {"retainer_share", "retainer_monthly_fee"} & {e["driver"] for e in sens["effects"]}


def test_a_goal_that_is_already_certain_is_judged_on_its_own_number() -> None:
    goal = Goal(kind="revenue_total", target=1, by_month=6)  # always reached
    sens = sensitivity(tree(), START, Spec(months=6, seed=3, goals=[goal]))
    assert sens["target"] == "the goal's number" and sens["top"]


def test_sensitivity_is_repeatable_and_ranks_the_same_every_time() -> None:
    a = sensitivity(tree(), START, Spec(months=6, seed=3))
    b = sensitivity(tree(), START, Spec(months=6, seed=3))
    assert a == b


def test_a_new_business_has_nothing_to_rank() -> None:
    sens = sensitivity(make_ds(leads_per_week=None), START, Spec(months=6))
    assert sens["status"] == "needs_data" and sens["top"] == []


# ---------------------------------------------------------------- step 4: confidence and the card


def test_confidence_is_capped_by_how_little_history_there_is() -> None:
    spec = Spec(months=6, seed=3)
    levels = {}
    for weeks in (4, 20, 52):
        ds = tree(sales_weeks=weeks)
        out = analyze(ds, START, spec)
        levels[weeks] = out["confidence"]["level"]
    assert levels[4] == "low"
    assert levels[20] in ("low", "medium")
    assert levels[52] == "high"


def test_thin_drivers_that_matter_are_named_as_the_reason() -> None:
    thin = Quality(3, 2.5, 4.0, 1.0, 1.0, 0.2, "thin")
    out = analyze(tree(sales_weeks=40, quality=thin), START, Spec(months=6, seed=3))
    assert out["confidence"]["level"] in ("low", "medium")
    assert any("rests on 3 data points (thin)" in r for r in out["confidence"]["reasons"])
    assert out["confidence"]["firm_up"]


def test_a_wide_spread_lowers_confidence() -> None:
    steady = analyze(tree(), START, Spec(months=6, seed=3))["confidence"]
    wild = analyze(tree(win_rate=Distribution("beta", {"a": 1.0, "b": 1.0})), START, Spec(months=6, seed=3))[
        "confidence"
    ]
    assert wild["parts"]["steadiness"] < steady["parts"]["steadiness"]
    assert wild["score"] < steady["score"]


def test_the_card_speaks_plain_words_with_figures_from_the_numbers() -> None:
    goal = Goal(kind="revenue_total", target=5_000_000, by_month=6, label="Reach 50,000")
    ds = tree()
    res = analyze(ds, START, Spec(months=6, seed=3, goals=[goal]))
    card = res["card"]
    rev = res["result"]["totals"]["revenue"]
    assert cards.money(rev["p50"], "USD") in card["headline"]
    assert cards.money(rev["p10"], "USD") in card["headline"] and cards.money(rev["p90"], "USD") in card["headline"]
    g = res["result"]["goals"][0]
    assert f"{g['probability'] * 100:.0f}% chance of reaching USD 50,000 by month 6" in card["goals"][0]["text"]
    assert card["changes"] and all(c["text"].endswith(".") for c in card["changes"])
    assert "How far to trust this:" in card["lines"][-1]
    assert cards.money(-12_345_00, "USD") == "-USD 12,345"


def test_the_card_says_what_is_missing_instead_of_a_number() -> None:
    res = analyze(make_ds(leads_per_week=fixed(3)), START, Spec())
    assert res["card"]["headline"].startswith("There isn't enough on record")
    assert res["confidence"]["level"] == "none" and res["confidence"]["firm_up"]


# ---------------------------------------------------------------- step 5: the cheapest change


def test_the_cheapest_change_is_the_smallest_single_move_that_gets_there() -> None:
    # The typical outcome sits below the goal, so something must change: only a 20% nudge clears a 15% gap.
    base_total = float(np.median(simulate(tree(), START, Spec(months=6, seed=0)).total("revenue")))
    goal = Goal(kind="revenue_total", target=base_total * 1.15, by_month=6)
    out = cheapest_change(tree(), START, goal)
    assert out["status"] == "ok" and out["driver"] in {"leads_per_week", "qualify_rate", "win_rate"}
    assert "smallest single move" in out["text"] and "effort is yours to judge" in out["text"]
    assert out["nudge"] in (0.2, 0.3)  # a 5% or 10% nudge can't give 15%


def test_no_change_is_offered_when_the_goal_is_already_likely() -> None:
    out = cheapest_change(tree(), START, Goal(kind="revenue_total", target=1, by_month=6))
    assert out["status"] == "not_needed" and "nothing needs changing" in out["text"]


def test_when_no_single_driver_can_get_there_it_says_so() -> None:
    out = cheapest_change(tree(), START, Goal(kind="revenue_total", target=10**12, by_month=6))
    assert out["status"] == "none_found"


def test_with_no_goal_the_cheapest_change_lifts_three_month_revenue() -> None:
    out = cheapest_change(tree(), START, None)
    assert out["status"] == "ok" and "lifts typical revenue" in out["text"]


def test_a_business_that_never_won_a_retainer_is_not_blocked_by_it() -> None:
    ds = tree(
        retainer_share=Distribution("beta", {"a": 0.5, "b": 8.5}),
        retainer_monthly_fee=None,
        retainer_churn_monthly=None,
    )
    res = simulate(ds, START, Spec(months=3, seed=1))
    assert res.status == "ok" and any("No retainer has been won" in n for n in res.notes)
    assert res.series["recurring"].max() == 0
    seen = tree(retainer_share=Distribution("beta", {"a": 2.5, "b": 8.5}), retainer_monthly_fee=None)
    assert simulate(seen, START, Spec(months=3, seed=1)).missing == ["retainer_monthly_fee"]  # won some, fee unknown
