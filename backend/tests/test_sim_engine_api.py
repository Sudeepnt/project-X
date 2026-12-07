"""Simulation engine, steps 5 to 8 end to end: the endpoints, asking in plain words, seasons and trend.

Pure checks first (no database), then the endpoints against a real business.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from projectx.modules.gtm.models.strategy import Goal as GtmGoal
from projectx.modules.strategy.engine.converse import Draft, Hire, figures, safe_wording, to_spec
from projectx.modules.strategy.engine.history import History
from projectx.modules.strategy.engine.montecarlo import Goal, Spec
from projectx.modules.strategy.engine.run import goal_from, shaped
from projectx.modules.strategy.engine.seasonality import season_indices, shape, trend
from projectx.services import Services
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.twin.models import Contact, Deal, Pipeline
from tests.conftest import new_business
from tests.test_sim_engine import fixed, tree

AS_OF = date(2026, 11, 30)


# ---------------------------------------------------------------- step 8: seasons and trend (no database)


def revenue_history(
    months: int, pattern: dict[int, float] | None = None, growth: float = 0.0, base: float = 100_000
) -> History:
    """`months` full months of booked revenue ending October 2026, shaped by a per-month pattern and a growth rate."""
    h = History(currency="USD", started_on=date(2020, 1, 1))
    y, m = 2026, 10
    cells = []
    for i in range(months):
        cells.append((y, m, i))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    for y, m, i in cells:
        level = base * (1 + growth) ** (months - 1 - i) * (pattern or {}).get(m, 1.0)
        h.income.append((date(y, m, 15), int(level)))
    return h


SEASON = {12: 1.6, 1: 0.6}


def test_two_full_years_reveal_a_season() -> None:
    idx, _ = season_indices(
        __import__("projectx.modules.strategy.engine.seasonality", fromlist=["x"]).monthly_revenue(
            revenue_history(36, SEASON), AS_OF
        )
    )
    assert idx is not None
    assert idx[12] > 1.3 and idx[1] < 0.8 and 0.9 < idx[6] < 1.1
    assert abs(sum(idx.values()) / 12 - 1.0) < 1e-9  # it moves revenue around the year, never adds any


def test_under_two_years_no_season_is_applied_and_it_says_why() -> None:
    from projectx.modules.strategy.engine.seasonality import monthly_revenue

    idx, why = season_indices(monthly_revenue(revenue_history(18, SEASON), AS_OF))
    assert idx is None and "24" in why
    info = shape(revenue_history(18, SEASON), AS_OF, 6)
    assert info["season"] is None and not info["season_applied"]


def test_a_month_the_years_disagree_about_is_left_alone() -> None:
    from projectx.modules.strategy.engine.seasonality import monthly_revenue

    h = revenue_history(36)
    # July is high in 2024 and low in 2025: that is noise, not a season
    h.income = [
        (d, int(v * (1.8 if (d.year, d.month) == (2024, 7) else 0.4 if (d.year, d.month) == (2025, 7) else 1.0)))
        for d, v in h.income
    ]
    idx, _ = season_indices(monthly_revenue(h, AS_OF))
    assert idx is not None and 0.75 < idx[7] < 1.35


def test_a_clear_trend_is_found_and_capped() -> None:
    from projectx.modules.strategy.engine.seasonality import monthly_revenue

    rate, why = trend(monthly_revenue(revenue_history(12, growth=0.03), AS_OF))
    assert 0.025 < rate < 0.035 and "growing" in why
    rate, _ = trend(monthly_revenue(revenue_history(12, growth=0.2), AS_OF))
    assert rate == 0.05  # never more than 5% a month
    rate, why = trend(monthly_revenue(revenue_history(12, growth=-0.04), AS_OF))
    assert rate < -0.03 and "shrinking" in why


def test_no_trend_is_claimed_without_one_or_without_enough_months() -> None:
    from projectx.modules.strategy.engine.seasonality import monthly_revenue

    flat = revenue_history(12)
    flat.income = [(d, int(v * (1.1 if i % 2 else 0.9))) for i, (d, v) in enumerate(sorted(flat.income))]
    assert trend(monthly_revenue(flat, AS_OF))[0] == 0.0
    assert trend(monthly_revenue(revenue_history(4, growth=0.1), AS_OF))[0] == 0.0
    gap = revenue_history(12, growth=0.1)
    gap.income = [x for x in gap.income if x[0].month != 5]
    assert trend(monthly_revenue(gap, AS_OF))[0] == 0.0  # a month with no revenue at all would make a growth rate lie


def test_shape_goes_into_the_question_only_when_the_question_didnt_set_it() -> None:
    h = revenue_history(36, SEASON, growth=0.0)
    spec, info = shaped(Spec(months=6), h, AS_OF)
    assert spec.season is not None and len(spec.season) == 6 and info["season_applied"]
    assert spec.season[0] > 1.3  # the forecast starts in December
    assert any("ran high or low" in a for a in spec.assumptions)
    own, _ = shaped(Spec(months=6, trend_per_month=0.01), h, AS_OF)
    assert own.season is None and own.trend_per_month == 0.01  # the person's own shape wins


# ------------------------------------------------ step 7: words to settings; rewording can't change a figure


def test_figures_are_compared_as_numbers_not_as_text() -> None:
    assert figures("USD 1,200 and 52% by month 6.0") == {"1200", "52", "6"}
    original = "Revenue is about USD 1,200 with a 52% chance."
    assert safe_wording(original, "You can expect roughly USD 1200 and a 52% chance.") != original
    assert safe_wording(original, "About USD 1,300 with a 52% chance.") == original  # changed figure: refused
    assert safe_wording(original, "About USD 1,200 and 52% chance, up 10%.") == original  # new figure: refused
    assert safe_wording(original, "   ") == original


def test_a_price_rise_changes_price_and_names_its_guess() -> None:
    spec, reply = to_spec(Draft(understood="x", price_change_pct=10), tree())
    assert spec is not None and reply == ""
    f = spec.levers.factors
    assert f["one_time_deal_size"] == pytest.approx(1.1) and f["retainer_monthly_fee"] == pytest.approx(1.1)
    assert f["win_rate"] == pytest.approx(0.95)
    assert any("Assumed, not measured" in a and "price" in a for a in spec.assumptions)


def test_hires_cost_money_and_sales_hires_are_a_stated_guess() -> None:
    draft = Draft(
        understood="x",
        hires=[
            Hire(role="salesperson", count=2, monthly_cost_minor=500_000, start_month=3),
            Hire(role="designer", monthly_cost_minor=300_000, start_month=5),
        ],
    )
    spec, _ = to_spec(draft, tree())
    assert spec is not None
    lv = spec.levers
    assert lv.extra_monthly_cost_minor == 1_300_000 and lv.from_month == 3
    assert lv.extra_won_deals_per_month == 2.0 and lv.ramp_months == 3
    assert any("salesperson" in a for a in spec.assumptions) and any("month 3" in a for a in spec.assumptions)


def test_ad_spend_needs_a_measured_cost_per_lead() -> None:
    spec, reply = to_spec(Draft(understood="x", marketing_monthly_minor=200_000), tree())
    assert spec is None and "what an ad lead costs" in reply
    spec, _ = to_spec(Draft(understood="x", marketing_monthly_minor=200_000), tree(cost_per_lead=fixed(10_000)))
    assert spec is not None and spec.levers.extra_leads_per_week == pytest.approx(20 / 4.3333, rel=0.01)
    assert spec.levers.extra_monthly_cost_minor == 200_000


def test_a_change_to_something_never_measured_is_refused_with_a_question() -> None:
    spec, reply = to_spec(Draft(understood="x", churn_change_pct=-30), tree(retainer_churn_monthly=None))
    assert spec is None and "cancelling" in reply
    spec, reply = to_spec(
        Draft(understood="x", price_change_pct=10),
        tree(one_time_deal_size=None, retainer_monthly_fee=None, win_rate=None),
    )
    assert spec is not None  # nothing to change on the drivers it lacks; the engine will say what is missing


def test_a_question_with_nothing_to_check_asks_back() -> None:
    spec, reply = to_spec(Draft(understood="?", clarify="Which target?"), tree(cash_on_hand=None))
    assert spec is None and reply == "Which target?"
    spec, _ = to_spec(Draft(understood="will we survive"), tree())
    assert spec is not None and spec.goals[0].kind == "cash_floor"


def test_out_of_range_settings_are_caught_in_code() -> None:
    spec, reply = to_spec(Draft(understood="x", more_leads_pct=900, hires=[]), tree())
    assert spec is not None  # 10x is the ceiling and 900% more is 10x exactly
    spec, reply = to_spec(Draft(understood="x", more_leads_pct=1000), tree())
    assert spec is None and "out of range" in reply


def test_goals_from_the_growth_plan_become_engine_goals() -> None:
    def g(**k: Any) -> Any:
        base = {
            "metric": "revenue",
            "title": "Earn it",
            "unit": "currency_minor",
            "target_value": 1_000_000.0,
            "current_value": 400_000.0,
            "deadline": AS_OF + timedelta(days=92),
        }
        return type("G", (), {**base, **k})()

    a = goal_from(g(), AS_OF)
    assert a == Goal(kind="revenue_total", target=600_000.0, by_month=3, label="Earn it")  # what is still to earn
    assert goal_from(g(metric="mrr"), AS_OF).kind == "mrr"  # type: ignore[union-attr]
    assert goal_from(g(metric="mrr"), AS_OF).target == 1_000_000.0  # type: ignore[union-attr]  # a level, not an amount to add
    c = goal_from(g(unit="count", metric="paying customers", target_value=50.0, current_value=20.0), AS_OF)
    assert c is not None and c.kind == "deals_won" and c.target == 30.0
    assert goal_from(g(unit="rating", metric="stars"), AS_OF) is None


# ---------------------------------------------------------------- the endpoints, against a real business


async def seed_sales(services: Services, bid: uuid.UUID, goal: bool = True) -> None:
    now = datetime.now(UTC)
    async with services.db.tenant(bid) as s:
        pipeline = (await s.execute(select(Pipeline).where(Pipeline.business_id == bid))).scalars().first()
        assert pipeline is not None
        for i in range(24):
            c = Contact(business_id=bid, stage="lead", source="referral", created_at=now - timedelta(days=40 + 2 * i))
            s.add(c)
            await s.flush()
            if i % 2 == 0:
                won = i % 4 == 0
                s.add(
                    Deal(
                        business_id=bid,
                        pipeline_id=pipeline.id,
                        contact_id=c.id,
                        title=f"Deal {i}",
                        stage_key="won" if won else "lost",
                        status="won" if won else "lost",
                        value_minor=150_000 + 10_000 * i,
                        currency="INR",
                        deal_type="one_time",
                        won_at=now - timedelta(days=30) if won else None,
                        lost_at=None if won else now - timedelta(days=30),
                        lost_reason=None if won else "budget",
                        created_at=now - timedelta(days=35 + 2 * i),
                    )
                )
        if goal:
            today = now.date()
            s.add(
                GtmGoal(
                    business_id=bid,
                    type="revenue",
                    title="Earn 20 lakh",
                    metric="revenue",
                    unit="currency_minor",
                    target_value=2_000_000_00,
                    current_value=0,
                    start_date=today,
                    deadline=today + timedelta(days=120),
                    currency="INR",
                    status="active",
                )
            )


async def test_a_new_business_gets_honest_defaults_not_numbers(founder: Any, business: dict[str, Any]) -> None:
    res = await founder.get(f"/api/v1/b/{business['id']}/strategy/engine/defaults")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["goal_odds"]["status"] == "no_goal"
    assert body["forecast"]["result"]["status"] == "needs_data"
    assert body["forecast"]["card"]["headline"].startswith("There isn't enough on record")
    assert body["forecast"]["confidence"]["level"] == "none"
    assert body["cheapest_change"]["status"] == "needs_data"


async def test_the_three_default_questions_run_from_the_businesss_own_records(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await seed_sales(services, bid)
    res = await founder.get(f"/api/v1/b/{bid}/strategy/engine/defaults")
    assert res.status_code == 200, res.text
    body = res.json()
    odds = body["goal_odds"]
    assert odds["status"] == "ok" and odds["result"]["goals"][0]["kind"] == "revenue_total"
    assert odds["result"]["runs"] >= 10_000 and odds["card"]["goals"][0]["text"]
    assert body["forecast"]["result"]["months"] == 3 and body["forecast"]["card"]["headline"].startswith(
        "Over the next 3 months"
    )
    assert body["forecast"]["data"]["sales_weeks"] > 4
    assert body["cheapest_change"]["status"] in ("ok", "not_needed", "none_found")
    again = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/defaults")).json()
    assert again == body  # the same business on the same day gets the same answer


async def test_asking_in_plain_words_runs_stores_and_logs(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await seed_sales(services, bid, goal=False)
    res = await founder.post(
        f"/api/v1/b/{bid}/strategy/engine/ask",
        json={"text": "Will we hit 4 lakh in revenue by March if we raise prices 10%?"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "done", body
    assert (
        body["result"]["goals"][0]["kind"] == "revenue_total" and body["result"]["goals"][0]["probability"] is not None
    )
    assert any("Assumed, not measured" in a for a in body["result"]["assumptions"])  # the price guess is named
    assert body["confidence"]["level"] in ("low", "medium", "high") and body["sensitivity"]["effects"]
    assert figures(body["summary"]) <= figures(" ".join(body["card"]["lines"]))
    stored = (await founder.get(f"/api/v1/b/{bid}/strategy/simulations/{body['id']}")).json()
    assert stored["engine"] == "v2" and stored["card"]["headline"] == body["card"]["headline"]
    listed = (await founder.get(f"/api/v1/b/{bid}/strategy/simulations")).json()["items"]
    assert any(i["id"] == body["id"] for i in listed)
    async with services.db.tenant(bid) as s:
        events = (
            (await s.execute(select(LedgerEvent).where(LedgerEvent.type == "strategy.simulation.asked")))
            .scalars()
            .all()
        )
    assert any(e.data["run_id"] == body["id"] for e in events)


async def test_a_question_the_data_cannot_answer_comes_back_as_a_question(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await seed_sales(services, bid, goal=False)
    res = await founder.post(
        f"/api/v1/b/{bid}/strategy/engine/ask", json={"text": "What if we spend 2 lakh a month on marketing?"}
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "asked" and "ad lead costs" in res.json()["reply"]


async def test_a_run_belongs_to_its_business(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    other = await new_business(founder)
    await seed_sales(services, bid, goal=False)
    run = await founder.post(
        f"/api/v1/b/{bid}/strategy/engine/run",
        json={"months": 3, "goals": [{"kind": "deals_won", "target": 1, "by_month": 3}]},
    )
    assert run.status_code == 200, run.text
    assert (await founder.get(f"/api/v1/b/{other['id']}/strategy/simulations/{run.json()['id']}")).status_code == 404
    theirs = (await founder.post(f"/api/v1/b/{other['id']}/strategy/engine/run", json={"months": 3})).json()
    assert theirs["result"]["status"] == "needs_data"  # their sealed room has none of the first business's records


async def test_exact_settings_are_range_checked(founder: Any, business: dict[str, Any]) -> None:
    url = f"/api/v1/b/{business['id']}/strategy/engine/run"
    assert (await founder.post(url, json={"runs": 100})).status_code == 422  # at least 10,000 futures
    assert (await founder.post(url, json={"months": 40})).status_code == 422
    assert (await founder.post(url, json={"levers": {"factors": {"win_rate": 50}}})).status_code == 422
    assert (await founder.post(url, json={"levers": {"factors": {"made_up": 1.1}}})).status_code == 422


async def test_backtest_and_shape_endpoints_say_when_history_is_too_short(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await seed_sales(services, bid, goal=False)
    bt = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/backtest")).json()
    assert bt["verdict"] == "not_enough_history"
    sh = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/shape?months=6")).json()
    assert sh["season_applied"] is False and sh["trend_applied"] is False and len(sh["notes"]) == 2


async def test_when_the_change_detector_fires_older_weeks_count_less(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.spine.policy.models import PolicySettings

    bid = uuid.UUID(business["id"])
    await seed_sales(services, bid, goal=False)
    calm = (await founder.post(f"/api/v1/b/{bid}/strategy/engine/run", json={"months": 3})).json()
    assert "conditions_changed" not in calm
    async with services.db.tenant(bid) as s:
        policy = await s.get(PolicySettings, bid)
        assert policy is not None
        policy.degraded_modules = {"gtm": datetime.now(UTC).isoformat()}
    shifted = (await founder.post(f"/api/v1/b/{bid}/strategy/engine/run", json={"months": 3})).json()
    assert shifted["conditions_changed"]["departments"] == ["gtm"]
    assert "count double" in shifted["conditions_changed"]["note"]
