"""The simulation scores marketing goals: new subscribers and new leads, counted as GTM's goals count them, from the
business's own contacts, and before there are any sales on record."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
import pytest
from sqlalchemy import update

from projectx.modules.gtm.models.strategy import Goal as GtmGoal
from projectx.modules.strategy.engine.converse import Draft, to_spec
from projectx.modules.strategy.engine.drivers import extract
from projectx.modules.strategy.engine.history import History, Lead
from projectx.modules.strategy.engine.montecarlo import WEEKS_PER_MONTH, Goal, Levers, Spec, simulate
from projectx.modules.strategy.engine.run import analyze, cheapest_change, goal_from
from projectx.services import Services
from projectx.spine.twin.models import Contact, ContactStageChange
from tests.test_sim_engine import START, fixed, make_ds, tree

AS_OF = date(2026, 11, 30)


def contacts_only(**over: Any) -> Any:
    """A business with new contacts on record and nothing sold yet."""
    base: dict[str, Any] = {"leads_per_week": fixed(10), "reach_subscriber": fixed(0.5), "reach_lead": fixed(0.2)}
    base.update(over)
    return make_ds(**base)


def test_a_subscriber_goal_runs_before_anything_is_sold() -> None:
    goal = Goal(kind="new_subscribers", target=60, by_month=3, label="Subscribers")
    res = simulate(contacts_only(), START, Spec(months=3, goals=[goal]))
    assert res.status == "ok" and not res.has("revenue")
    expected = 10 * WEEKS_PER_MONTH * 0.5
    assert res.series["new_subscribers"].mean(axis=0) == pytest.approx([expected] * 3, rel=0.02)
    assert res.series["new_leads"].mean() == pytest.approx(10 * WEEKS_PER_MONTH * 0.2, rel=0.03)
    assert (res.series["new_subscribers"] <= res.series["leads"]).all()  # never more than came in
    view = res.view()
    assert set(view["totals"]) == {"leads", "new_subscribers", "new_leads"}
    assert "revenue" not in view["monthly"] and "nothing on record" in view["unavailable"]["revenue"]
    p = view["goals"][0]["probability"]
    assert p == pytest.approx(0.75, abs=0.03)  # about 65 expected against 60 over three months: P(Poisson(65) >= 60)
    assert any("lean low" in note for note in view["assumptions"])
    again = simulate(contacts_only(), START, Spec(months=3, goals=[goal])).view()
    assert again["goals"] == view["goals"]  # the same question, the same answer


def test_what_is_missing_is_said_for_a_marketing_goal_too() -> None:
    goal = Goal(kind="new_leads", target=10, by_month=2)
    no_contacts = simulate(make_ds(leads_per_week=None, reach_lead=fixed(0.2)), START, Spec(months=2, goals=[goal]))
    assert no_contacts.status == "needs_data" and "leads_per_week" in no_contacts.missing
    no_share = simulate(make_ds(leads_per_week=fixed(10)), START, Spec(months=2, goals=[goal]))
    assert no_share.status == "needs_data" and no_share.missing == ["reach_lead"]
    said = analyze(make_ds(leads_per_week=fixed(10)), START, Spec(months=2, goals=[goal]))["card"]["lines"]
    assert said == ["Missing: new contacts who become leads."]  # in plain words, not the driver's key
    # A question about money still needs the sales records, whatever else it asks.
    both = Spec(months=2, goals=[goal, Goal(kind="revenue_total", target=1, by_month=2)])
    assert simulate(contacts_only(), START, both).status == "needs_data"


def test_with_sales_on_record_both_kinds_of_goal_are_answered_and_revenue_doesnt_move() -> None:
    spec = Spec(
        months=6,
        goals=[Goal(kind="revenue_total", target=1_000_000, by_month=6), Goal(kind="new_leads", target=40, by_month=6)],
    )
    plain = simulate(tree(), START, spec)
    with_shares = simulate(tree(reach_lead=fixed(0.2), reach_subscriber=fixed(0.9)), START, spec)
    assert np.array_equal(plain.series["revenue"], with_shares.series["revenue"])  # a stream of its own
    goals = with_shares.view()["goals"]
    assert goals[0]["probability"] is not None and goals[1]["probability"] is not None
    unknown = plain.view()["goals"][1]
    assert unknown["probability"] is None and "become leads" in unknown["reason"]


def test_more_new_contacts_mean_more_subscribers_and_the_cheapest_change_says_so() -> None:
    goal = Goal(kind="new_subscribers", target=80, by_month=3, label="80 subscribers")
    ds = contacts_only()
    base = simulate(ds, START, Spec(months=3, goals=[goal]))
    more = simulate(ds, START, Spec(months=3, goals=[goal], levers=Levers(factors={"leads_per_week": 1.3})))
    assert more.total("new_subscribers").mean() > base.total("new_subscribers").mean() * 1.25
    change = cheapest_change(ds, START, goal)
    assert change["status"] == "ok" and change["driver"] == "leads_per_week", change
    out = analyze(ds, START, Spec(months=3, goals=[goal]))
    card = out["card"]
    assert card["headline"].startswith("Over the next 3 months, new contacts most likely come to about")
    assert any("Revenue can't be worked out yet" in line for line in card["lines"])
    assert "chance of reaching 80 by month 3" in card["goals"][0]["text"]
    assert [c["driver"] for c in card["changes"]] == ["leads_per_week"]
    assert out["confidence"]["level"] in ("low", "medium", "high")


def test_a_far_off_goal_shows_how_much_the_typical_result_moves_not_a_share_of_the_target() -> None:
    goal = Goal(kind="new_subscribers", target=600, by_month=2)  # about 43 expected: never reached
    out = analyze(contacts_only(), START, Spec(months=2, goals=[goal]))
    top = out["sensitivity"]["top"][0]
    assert top["driver"] == "leads_per_week" and top["target"] == "the goal's number"
    assert top["effect"] == pytest.approx(0.2, abs=0.03)  # 20% more new contacts, about 20% more subscribers
    text = out["card"]["changes"][0]["text"]
    assert text.startswith("Raise new leads a week by 20%: moves the typical result by about 2"), text


def test_a_question_about_people_leads_with_people_even_when_revenue_is_known() -> None:
    goal = Goal(kind="new_leads", target=40, by_month=6)
    lines = analyze(tree(reach_lead=fixed(0.2)), START, Spec(months=6, goals=[goal]))["card"]["lines"]
    assert lines[0].startswith("Over the next 6 months, new contacts most likely come to about")
    assert lines[1].startswith("Over the same months, revenue most likely comes to about")
    money_first = analyze(tree(), START, Spec(months=6))["card"]["lines"][0]
    assert money_first.startswith("Over the next 6 months, revenue")  # a question about money still leads with it


def test_the_shares_are_measured_from_contacts_old_enough_and_as_known_on_the_day() -> None:
    h = History(currency="USD", started_on=date(2026, 6, 1))
    day = date(2026, 9, 1)
    for i in range(40):
        arrived = day + timedelta(days=i)
        reached: list[tuple[str, date]] = [("subscriber", arrived)]
        if i % 4 == 0:
            reached.append(("lead", arrived + timedelta(days=10)))
        h.leads.append(Lead(i, arrived, "landing_page", tuple(reached)))
    h.leads.append(Lead(99, AS_OF - timedelta(days=2), "landing_page", ()))  # too new to count either way
    ds = extract(h, AS_OF)
    sub, lead = ds["reach_subscriber"], ds["reach_lead"]
    assert sub.distribution is not None and lead.distribution is not None
    assert sub.distribution.summary()["mean"] > 0.95
    assert lead.distribution.summary()["mean"] == pytest.approx(0.25, abs=0.05)
    assert "40 of 40" in sub.note
    # Rewound to 12 September: five contacts were a week old; of the two that became leads, one had by then (on the
    # 11th) and one hadn't yet (the 15th). The backtest sees only what was known on the day.
    early = extract(h, day + timedelta(days=12))
    assert early["reach_lead"].note.startswith("1 of 5 ")


def test_growth_goals_in_subscribers_and_leads_are_scored() -> None:
    def g(**k: Any) -> Any:
        base = {
            "metric": "new_subscribers",
            "title": "600 new subscribers",
            "unit": "count",
            "target_value": 600.0,
            "current_value": 150.0,
            "deadline": AS_OF + timedelta(days=61),
        }
        return type("G", (), {**base, **k})()

    assert goal_from(g(), AS_OF) == Goal(kind="new_subscribers", target=450.0, by_month=2, label="600 new subscribers")
    lead = goal_from(g(metric="new_leads", title="Leads"), AS_OF)
    assert lead is not None and lead.kind == "new_leads"
    assert goal_from(g(metric="followers"), AS_OF) is None  # awareness isn't simulated


def test_a_plain_words_goal_in_people_is_a_count_not_money() -> None:
    draft = Draft(understood="x", months=3, goals=[Goal(kind="new_subscribers", target=600, by_month=3)])
    spec, reply = to_spec(draft, contacts_only())
    assert spec is not None and reply == "" and spec.goals[0].kind == "new_subscribers"


# ---------------------------------------------------------------- against a real business


async def seed_contacts(services: Services, bid: uuid.UUID) -> None:
    """Ten weeks of sign-ups: most subscribe at once, every fourth becomes a lead a few days later; nothing sold."""
    now = datetime.now(UTC)
    async with services.db.tenant(bid) as s:
        for i in range(70):
            arrived = now - timedelta(days=70 - i)
            becomes_lead = i % 4 == 0 and i < 60
            c = Contact(
                business_id=bid,
                stage="lead" if becomes_lead else "subscriber",
                source="landing_page",
                created_at=arrived,
            )
            s.add(c)
            await s.flush()
            if becomes_lead:
                s.add(
                    ContactStageChange(
                        business_id=bid,
                        contact_id=c.id,
                        from_stage="subscriber",
                        to_stage="lead",
                        to_status="new",
                        cause_type="manual",
                        actor="test",
                        changed_at=arrived + timedelta(days=3),
                    )
                )
        today = now.date()
        s.add(
            GtmGoal(
                business_id=bid,
                type="demand",
                title="Grow the newsletter",
                metric="new_subscribers",
                unit="count",
                target_value=40,
                current_value=0,
                start_date=today,
                deadline=today + timedelta(days=61),
                currency="INR",
                status="active",
            )
        )


async def test_a_newsletter_business_gets_the_odds_of_its_subscriber_goal(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await seed_contacts(services, bid)
    body = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/defaults")).json()
    odds = body["goal_odds"]
    assert odds["status"] == "ok", odds
    goal = odds["result"]["goals"][0]
    assert goal["kind"] == "new_subscribers" and goal["probability"] is not None
    assert goal["probability"] > 0.9  # about 7 new subscribers a week against 40 in two months
    assert odds["card"]["headline"].startswith("Over the next 2 months, new contacts")
    assert body["cheapest_change"]["status"] == "not_needed"
    assert body["forecast"]["result"]["status"] == "needs_data"  # money still needs sales on record

    asked = await founder.post(
        f"/api/v1/b/{bid}/strategy/engine/ask", json={"text": "What are the odds of 200 new leads in 3 months?"}
    )
    assert asked.status_code == 200, asked.text
    result = asked.json()
    assert result["status"] == "done", result
    leads = result["result"]["goals"][0]
    assert leads["kind"] == "new_leads" and leads["target"] == 200 and leads["probability"] is not None
    assert leads["probability"] < 0.05  # about one lead a week: nowhere near 200

    more = (
        await founder.post(
            f"/api/v1/b/{bid}/strategy/engine/ask",
            json={"text": "What if we get 50% more leads? What are the odds of 200 new leads in 3 months?"},
        )
    ).json()
    assert more["spec"]["levers"]["factors"] == {"leads_per_week": 1.5}  # read without a model, too
    typical = result["result"]["totals"]["new_leads"]["p50"], more["result"]["totals"]["new_leads"]["p50"]
    assert typical[1] == pytest.approx(typical[0] * 1.5, rel=0.15)

    # A contact who arrived as a subscriber and moved up counts from the day it moved, not the day it arrived.
    async with services.db.tenant(bid) as s:
        await s.execute(update(GtmGoal).where(GtmGoal.business_id == bid).values(metric="new_leads", target_value=4))
    lead_odds = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/defaults")).json()["goal_odds"]
    assert lead_odds["result"]["goals"][0]["kind"] == "new_leads"
    assert lead_odds["result"]["goals"][0]["probability"] is not None
