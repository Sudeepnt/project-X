"""Simulation engine, step 1: drivers measured from a business's own history, with a data quality score.

Most tests use sample ledgers built in code with known true values, so we can check the fit finds them.
"""

from __future__ import annotations

import random
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select

from projectx.modules.strategy.engine.drivers import Distribution, extract
from projectx.modules.strategy.engine.history import (
    DealRec,
    History,
    InvoiceRec,
    Lead,
    RetainerRec,
)
from projectx.services import Services
from projectx.spine.twin.models import Contact, Deal, Pipeline
from tests.conftest import new_business

AS_OF = date(2026, 11, 30)


def steady_agency(weeks: int = 52, seed: int = 1) -> History:
    """5 leads a week, 30% become deals, 25% of deals are won, 20% of wins are retainers.
    One-time deals around 2,000.00; retainers 800.00 a month, 5% cancel a month; 80% of invoices paid on time."""
    rnd = random.Random(seed)
    start = AS_OF - timedelta(weeks=weeks)
    h = History(currency="USD", started_on=start)
    key = 0
    for w in range(weeks):
        for _ in range(5):
            arrived = start + timedelta(weeks=w, days=rnd.randrange(7))
            h.leads.append(Lead(key, arrived, rnd.choice(["referral", "content", "ads"])))
            if rnd.random() < 0.30:
                created = arrived + timedelta(days=3)
                closed = created + timedelta(days=14)
                won = rnd.random() < 0.25
                retainer = won and rnd.random() < 0.20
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
                        None if won else rnd.choice(["price", "timing"]),
                    )
                )
            key += 1
    for _ in range(40):  # retainers: each month 5% cancel
        started = start + timedelta(days=rnd.randrange(30))
        ended = None
        for m in range(1, 13):
            if rnd.random() < 0.05:
                ended = started + timedelta(days=30 * m - 10)
                break
        h.retainers.append(RetainerRec(started, 80_000, ended))
    for i in range(120):
        issued = start + timedelta(days=3 * i)
        due = issued + timedelta(days=14)
        on_time = rnd.random() < 0.8
        paid = due - timedelta(days=2) if on_time else due + timedelta(days=rnd.randrange(5, 30))
        h.invoices.append(InvoiceRec(issued, 100_000, due, paid))
    for d in range(weeks * 7):
        h.expenses.append((start + timedelta(days=d), 30_000))  # 9,000.00 a month
        h.cash.append((start + timedelta(days=d), 5_000))
    return h


def mean(d: Distribution | None) -> float:
    assert d is not None
    return d.summary()["mean"]


def test_a_steady_business_gives_back_its_true_numbers() -> None:
    ds = extract(steady_agency(), AS_OF, half_life_weeks=52)  # long memory: the business never changed
    assert 4.2 < mean(ds["leads_per_week"].distribution) < 5.8
    assert 0.22 < mean(ds["qualify_rate"].distribution) < 0.38
    assert 0.15 < mean(ds["win_rate"].distribution) < 0.35
    assert 0.65 < mean(ds["paid_on_time_rate"].distribution) < 0.92
    assert 0.02 < mean(ds["retainer_churn_monthly"].distribution) < 0.09
    deal = ds["one_time_deal_size"].distribution
    assert deal is not None and 160_000 < deal.summary()["p50"] < 250_000
    assert abs(mean(ds["monthly_costs"].distribution) - 900_000) < 1_000
    assert ds["cash_on_hand"].distribution == Distribution("fixed", {"value": 5_000.0 * 364})
    assert set(ds["leads_per_week"].breakdown) == {"referral", "content", "ads"}
    assert set(ds["win_rate"].breakdown) == {"price", "timing"}  # why deals were lost
    for key in ("leads_per_week", "qualify_rate", "win_rate", "paid_on_time_rate", "monthly_costs"):
        assert ds[key].quality.status == "measured", key
    assert ds.score > 0.7 and ds.sales_weeks > 50


def test_a_brand_new_business_has_nothing_invented() -> None:
    ds = extract(History(currency="USD", started_on=AS_OF), AS_OF)
    tree = [d for d in ds.drivers.values() if d.in_tree]
    assert all(d.missing and d.quality.status == "missing" for d in tree)
    assert ds.score == 0 and ds.sales_weeks == 0
    assert "leads_per_week" in ds.missing and "no_show_rate" in ds.missing
    view = ds.view()
    assert all(d["summary"] is None for d in view["drivers"] if d["in_tree"])


def test_zero_leads_is_a_measurement_not_a_gap() -> None:
    ds = extract(History(currency="USD", started_on=AS_OF - timedelta(weeks=20)), AS_OF)
    leads = ds["leads_per_week"]
    assert not leads.missing and leads.quality.observations == 20  # 20 weeks counted, every one of them zero
    assert mean(leads.distribution) < 0.1
    assert ds["qualify_rate"].missing and ds["win_rate"].missing  # nothing to measure them on


def test_one_huge_deal_does_not_become_the_typical_deal() -> None:
    h = History(currency="USD", started_on=AS_OF - timedelta(weeks=20))
    for i in range(9):
        d = AS_OF - timedelta(days=7 * i + 3)
        h.deals.append(DealRec(d - timedelta(days=10), "one_time", 100_000, d, True))
    h.deals.append(DealRec(AS_OF - timedelta(days=20), "one_time", 10_000_000, AS_OF - timedelta(days=5), True))
    size = ds_size = extract(h, AS_OF)["one_time_deal_size"]
    assert size.distribution is not None and size.distribution.kind == "lognormal"
    s = ds_size.distribution.summary() if ds_size.distribution else {}
    assert 70_000 < s["p50"] < 140_000  # the typical deal stays typical
    assert s["p90"] < 1_000_000


def test_the_past_cannot_see_the_future() -> None:
    """Standing at an earlier date sees only what was known then: the backtest depends on this."""
    h = steady_agency()
    earlier = AS_OF - timedelta(weeks=12)
    cut = History(
        currency=h.currency,
        started_on=h.started_on,
        leads=[x for x in h.leads if x.arrived < earlier],
        deals=[
            DealRec(
                d.created,
                d.kind,
                d.value_minor,
                d.closed if d.closed and d.closed < earlier else None,
                d.won if d.closed and d.closed < earlier else None,
                d.lead_key,
                d.lead_arrived,
                d.lost_reason if d.closed and d.closed < earlier else None,
            )
            for d in h.deals
            if d.created < earlier
        ],
        invoices=[
            InvoiceRec(i.issued, i.total_minor, i.due, i.paid_on if i.paid_on and i.paid_on < earlier else None)
            for i in h.invoices
            if i.issued < earlier
        ],
        retainers=[
            RetainerRec(r.started, r.monthly_minor, r.ended if r.ended and r.ended < earlier else None)
            for r in h.retainers
            if r.started < earlier
        ],
        expenses=[x for x in h.expenses if x[0] < earlier],
        cash=[x for x in h.cash if x[0] < earlier],
    )
    assert extract(h, earlier).view() == extract(cut, earlier).view()


def test_recent_weeks_count_more() -> None:
    h = History(currency="USD", started_on=AS_OF - timedelta(weeks=52))
    for i in range(40):  # a year ago: 1 in 10 won
        d = AS_OF - timedelta(weeks=50) + timedelta(days=i)
        h.deals.append(DealRec(d, "one_time", 1000, d + timedelta(days=1), i % 10 == 0))
    for i in range(10):  # the last month: 1 in 2 won
        d = AS_OF - timedelta(days=30 - i * 2)
        h.deals.append(DealRec(d, "one_time", 1000, d + timedelta(days=1), i % 2 == 0))
    assert mean(extract(h, AS_OF)["win_rate"].distribution) > 0.35  # mostly the recent half
    assert mean(extract(h, AS_OF, half_life_weeks=1000)["win_rate"].distribution) < 0.2  # all weeks equal


def test_thin_history_is_marked_and_spread_wide() -> None:
    full = extract(steady_agency(), AS_OF)
    thin_h = steady_agency()
    thin_h.deals = [d for d in thin_h.deals if d.closed and d.closed > AS_OF - timedelta(weeks=2)][:3]
    thin = extract(thin_h, AS_OF)
    assert thin["win_rate"].quality.status == "thin"
    width = {
        name: (s["p90"] - s["p10"])
        for name, ds in (("full", full), ("thin", thin))
        for s in [ds["win_rate"].distribution.summary()]  # type: ignore[union-attr]
    }
    assert width["thin"] > 1.5 * width["full"]
    assert full["win_rate"].quality.score > thin["win_rate"].quality.score


def test_a_long_silence_lowers_quality() -> None:
    steady = steady_agency()
    quiet = steady_agency()
    quiet.deals = [
        d for d in quiet.deals if not (d.closed and AS_OF - timedelta(weeks=40) < d.closed < AS_OF - timedelta(weeks=6))
    ]
    a, b = extract(steady, AS_OF)["win_rate"].quality, extract(quiet, AS_OF)["win_rate"].quality
    assert b.longest_gap_weeks > 30 and b.score < a.score


def test_same_question_same_answer() -> None:
    a, b = extract(steady_agency(), AS_OF).view(), extract(steady_agency(), AS_OF).view()
    assert a == b
    dist = extract(steady_agency(), AS_OF)["leads_per_week"].distribution
    assert dist is not None
    first = dist.sample(np.random.default_rng(42), 100)
    assert (first == dist.sample(np.random.default_rng(42), 100)).all()


# ---------------------------------------------------------------- the reader, against the database


async def test_drivers_read_only_the_businesss_own_records(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    other = await new_business(founder)
    now = datetime.now(UTC)
    async with services.db.tenant(bid) as s:
        pipeline = (await s.execute(select(Pipeline).where(Pipeline.business_id == bid))).scalars().first()
        assert pipeline is not None
        for i in range(6):
            c = Contact(business_id=bid, stage="lead", source="referral", created_at=now - timedelta(days=60 + i))
            s.add(c)
            await s.flush()
            if i < 4:
                won = i < 3
                s.add(
                    Deal(
                        business_id=bid,
                        pipeline_id=pipeline.id,
                        contact_id=c.id,
                        title=f"Deal {i}",
                        stage_key="won" if won else "lost",
                        status="won" if won else "lost",
                        value_minor=150_000,
                        currency="INR",  # the money this business counts in
                        deal_type="retainer" if i == 0 else "one_time",
                        won_at=now - timedelta(days=30) if won else None,
                        lost_at=None if won else now - timedelta(days=30),
                        lost_reason=None if won else "budget",
                        created_at=now - timedelta(days=55),
                    )
                )
    res = await founder.get(f"/api/v1/b/{bid}/strategy/drivers")
    assert res.status_code == 200, res.text
    view = {d["key"]: d for d in res.json()["drivers"]}
    assert view["win_rate"]["note"].startswith("3 of 4 closed deals won")
    assert view["qualify_rate"]["note"].startswith("4 of 6 leads")
    assert view["retainer_share"]["note"].startswith("1 of 3 won deals")
    assert view["retainer_monthly_fee"]["summary"]["p50"] > 0  # the won retainer counts as one started
    assert view["win_rate"]["breakdown"] == {"budget": 1.0}
    assert view["leads_per_week"]["breakdown"] == {"referral": 1.0}

    theirs = {d["key"]: d for d in (await founder.get(f"/api/v1/b/{other['id']}/strategy/drivers")).json()["drivers"]}
    assert theirs["win_rate"]["status"] == "missing" and theirs["qualify_rate"]["status"] == "missing"
