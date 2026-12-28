"""What is already on its way: open deals, work sold, what is owed, people joining and leaving, prices rising, and
money in another currency. Known answers, worked out by hand."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
import pytest
from sqlalchemy import delete, select

from projectx.modules.strategy.engine import run as engine_run
from projectx.modules.strategy.engine.ahead import look
from projectx.modules.strategy.engine.history import (
    BillRec,
    ContractRec,
    DealRec,
    History,
    Lead,
    PersonRec,
    SoldWork,
)
from projectx.modules.strategy.engine.montecarlo import Spec, simulate, start_state
from projectx.services import Services
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Deal, Pipeline
from projectx.spine.world.models import WorldFigure
from tests.test_sim_engine import AS_OF, tree


def day(n: int) -> date:
    return AS_OF + timedelta(days=n)


def closed(n: int, took: int, won: bool = True, value: int = 100_000) -> DealRec:
    """A deal that closed `n` days ago, `took` days after the contact came in."""
    at = day(-n)
    return DealRec(at - timedelta(days=took), "one_time", value, at, won, None, at - timedelta(days=took), None)


def history(**k: Any) -> History:
    return History(currency="USD", started_on=day(-700), **k)


def with_open(*open_deals: DealRec) -> History:
    done = [closed(20 + 10 * i, 60) for i in range(10)] + [closed(25 + 10 * i, 60, won=False) for i in range(10)]
    return history(deals=[*done, *open_deals], leads=[Lead(0, day(-600), "referral")])


def open_deal(age: int, value: int = 100_000) -> DealRec:
    return DealRec(day(-age), "one_time", value, None, None, None, day(-age), None)


def test_open_deals_are_counted_and_one_left_open_for_ever_is_not() -> None:
    a = look(with_open(open_deal(10, 5_000_000), open_deal(400)), AS_OF, 8.0)
    assert a.pipeline is not None and a.pipeline.typical_days == pytest.approx(60, abs=1)
    assert len(a.pipeline.open_deals) == 1 and a.pipeline.stale == 1 and a.open_count == 2
    said = " ".join(a.notes(3, "USD"))
    assert "1 open deal worth $50,000.00" in said and "1 open deal left out" in said


def test_a_big_open_deal_lifts_what_is_expected() -> None:
    ds = tree()
    empty, full = with_open(), with_open(open_deal(10, 5_000_000))
    runs = [simulate(ds, start_state(h, ds), Spec(months=3)).total("revenue") for h in (empty, full)]
    lift = float(np.mean(runs[1]) - np.mean(runs[0]))
    assert 0.3 * 5_000_000 < lift < 0.75 * 5_000_000  # about half of such deals are won


def test_too_few_won_deals_and_the_pipeline_is_left_out_and_said() -> None:
    a = look(history(deals=[closed(20, 60), open_deal(5)]), AS_OF, 8.0)
    assert a.pipeline is None
    assert "it takes 5 won deals" in " ".join(a.notes(3, "USD"))


def test_work_sold_and_bills_owed_land_in_their_month() -> None:
    h = history(
        sold=[SoldWork(day(-30), day(45), 300_000, None), SoldWork(day(-30), day(-10), 90_000, day(-10))],
        bills=[BillRec(day(-10), day(40), 200_000, None), BillRec(day(-10), day(5), 50_000, day(-1))],
        owing=[(day(-10), 250_000), (day(-1), -50_000)],
    )
    a = look(h, AS_OF, 8.0)
    assert a.sold == ((1, 300_000),)  # what was billed already isn't sold twice
    assert sum(v for _, v in a.owed) == 200_000 and dict(a.owed)[1] == 200_000


def test_people_joining_and_leaving_change_the_pay_from_that_month() -> None:
    joins = PersonRec(day(-5), day(35), 400_000, None)
    leaves = PersonRec(day(-300), day(-300), 300_000, day(65))
    paid = look(history(people=[joins, leaves], payroll=[day(-20)]), AS_OF, 8.0)
    assert dict(paid.pay)[1] == 400_000 and any(v == -300_000 for _, v in paid.pay)
    unpaid = look(history(people=[joins, leaves]), AS_OF, 8.0)  # pay isn't in the books: nothing to take off
    assert not any(v < 0 for _, v in unpaid.pay) and unpaid.leaves_uncounted == 1


def test_costs_follow_prices_only_when_the_figure_is_known() -> None:
    ds = tree()
    plain, rising = history(), history(prices_per_year=0.12, prices_note="World Bank, 2025")
    costs = [simulate(ds, start_state(h, ds), Spec(months=12)) for h in (plain, rising)]
    gap = np.median(costs[0].total("profit")) - np.median(costs[1].total("profit"))
    assert 0.03 * 6_000_000 < gap < 0.10 * 6_000_000  # about half a year's rise over the year
    assert any("World Bank, 2025" in n for n in look(rising, AS_OF, 8.0).notes(12, "USD"))
    assert not any("World Bank" in n for n in look(rising, AS_OF, 8.0).notes(3, "USD"))


def test_a_contract_that_ends_is_named() -> None:
    h = history(contracts=[ContractRec(day(-90), day(40), 1_200_000), ContractRec(day(-90), day(40), 5, renews=True)])
    assert "1 customer contract worth $12,000.00 ends in this time." in " ".join(look(h, AS_OF, 8.0).notes(3, "USD"))


async def test_money_in_another_currency_is_turned_or_left_out_never_taken_as_the_same(
    services: Services, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = datetime.now(UTC)
    async with services.db.session() as s:
        await s.execute(delete(WorldFigure))
        s.add(WorldFigure(key="rate:USD:INR", value=80.0, as_of=now.date().isoformat(), source="European Central Bank"))
    async with services.db.tenant(bid) as s:
        pipeline = (await s.scalars(select(Pipeline))).first()
        assert pipeline is not None
        for cur, value in (("INR", 100_000), ("USD", 100_000), ("AED", 100_000)):
            s.add(
                Deal(business_id=bid, pipeline_id=pipeline.id, title=f"{cur} deal", stage_key="won", status="won",
                     value_minor=value, currency=cur, deal_type="one_time", won_at=now - timedelta(days=3))
            )  # fmt: skip
        await s.flush()
        row = await s.get(Business, bid)
        assert row is not None
        loaded = await engine_run.load(s, row)
    assert sorted(d.value_minor for d in loaded.history.deals) == [0, 100_000, 8_000_000]
    said = " ".join(loaded.start.ahead.notes(3, "INR"))
    assert "Amounts in USD are counted in INR at 80, the rate of" in said
    assert "1 amount in AED left out: there is no exchange rate for it yet." in said
