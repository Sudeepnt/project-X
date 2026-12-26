"""What the "Plan and progress" screen leans on: targets set on any reported number by its plain name, changed, and
still listed once reached or missed; risks that take an empty field without breaking, name only people and parts of
the business that exist, can be looked for now and come back on their date; an idea's test that can be given its page
later or stopped; a board pack that says who it goes to, can be asked for later and read again until its card waits;
plain department names in what the coach and the week's list say; and one address that opens any record."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select

from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow
from projectx.modules.gtm.models import LandingPage
from projectx.modules.strategy import measures, risks
from projectx.modules.strategy import service as strategy
from projectx.modules.strategy.models import Objective, Review, RiskEntry
from projectx.modules.strategy.steering import quarter_bounds, quarter_of
from projectx.services import Services
from projectx.spine.brain import adaptation
from projectx.spine.decisions.models import Decision
from projectx.spine.incidents import Incident
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Business, Membership
from tests.test_blueprint_gaps import other_user
from tests.test_gtm_sales import _approve

NOBODY = "01a2ab41-0000-7000-8000-000000000000"
SOON = (date.today() + timedelta(days=40)).isoformat()


def st(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}/strategy{path}"


# ---------------------------------------------------------------- targets


def test_a_number_is_found_by_its_path_and_a_new_department_is_offered_too() -> None:
    n = {"ops": {"csat": 4.5, "delivery": {"on_time_rate": 0.8}}, "farm": {"cows_minor": 5, "names": ["a"], "ok": True}}
    assert measures.value(n, "ops.delivery.on_time_rate") == 0.8 and measures.value(n, "ops.delivery") is None
    assert measures.value(n, "ops.csat.deeper") is None and measures.value(n, "farm.ok") is None
    offered = {m["metric"]: m for m in measures.catalogue(n)}
    assert offered["farm.cows_minor"]["label"] == "Cows" and offered["farm.cows_minor"]["unit"] == "money"
    assert "farm.names" not in offered and "gtm.customers" not in offered  # nobody reports marketing here
    assert offered["ops.delivery.on_time_rate"]["unit"] == "share"


async def test_a_target_uses_a_number_that_is_reported_and_a_date_to_come(
    founder: Any, business: dict[str, Any]
) -> None:
    offered = (await founder.get(st(business, "/measures"))).json()
    by = {m["metric"]: m for m in offered["items"]}
    assert by["gtm.customers"]["label"] == "Paying customers" and by["ops.open_tickets"]["direction"] == "down"
    assert offered["currency"] == business["currency"]
    base = {"title": "Lose no one", "metric": "gtm.churn.rate", "target": 0.02, "direction": "down", "due_date": SOON}
    made = await founder.post(st(business, "/objectives"), json=base)
    assert made.status_code == 201, made.text
    assert made.json()["label"] == "Customers lost in the last 30 days" and made.json()["unit"] == "share"
    made_up = await founder.post(st(business, "/objectives"), json={**base, "metric": "finance.not_a_number"})
    assert made_up.status_code == 422 and "isn't reported" in made_up.json()["detail"]
    past = await founder.post(st(business, "/objectives"), json={**base, "due_date": "2020-01-01"})
    assert past.status_code == 422 and "still to come" in past.json()["detail"]


async def test_a_target_can_be_changed_and_stays_listed_once_it_is_over(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    body = {"title": "Ten customers", "metric": "gtm.customers", "target": 10, "due_date": SOON}
    oid = (await founder.post(st(business, "/objectives"), json=body)).json()["id"]
    changed = await founder.patch(st(business, f"/objectives/{oid}"), json={"title": "Twelve customers", "target": 12})
    assert changed.json()["target"] == 12 and changed.json()["title"] == "Twelve customers"
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        o = await s.get(Objective, uuid.UUID(oid))
        assert o is not None
        o.status, o.due_date = "missed", date(2026, 1, 1)
    assert (await founder.get(st(business, "/overview"))).json()["objectives"] == []
    listed = (await founder.get(st(business, "/objectives"))).json()["items"]
    assert [(i["id"], i["status"], i["value"]) for i in listed] == [(oid, "missed", 0.0)]
    renamed = await founder.patch(st(business, f"/objectives/{oid}"), json={"title": "A dozen customers"})
    assert renamed.json()["status"] == "missed"  # other words don't start it again
    stale = await founder.patch(st(business, f"/objectives/{oid}"), json={"target": 9})
    assert stale.status_code == 422  # its date has gone
    again = await founder.patch(st(business, f"/objectives/{oid}"), json={"due_date": SOON})
    assert again.json()["status"] == "active"
    assert (await founder.delete(st(business, f"/objectives/{oid}"))).status_code == 204
    assert (await founder.get(st(business, "/objectives"))).json()["items"] == []
    assert (await founder.patch(st(business, f"/objectives/{oid}"), json={"target": 1})).status_code == 404


# ---------------------------------------------------------------- risks


async def test_an_empty_field_never_breaks_a_risk_and_names_must_exist(founder: Any, business: dict[str, Any]) -> None:
    made = await founder.post(st(business, "/risks"), json={"title": "One big customer", "module": "gtm"})
    url = st(business, f"/risks/{made.json()['id']}")
    left = await founder.patch(url, json={"likelihood": None, "impact": None, "status": None, "mitigation": None})
    assert left.status_code == 200, left.text
    assert left.json()["score"] == 9 and left.json()["mitigation"] == "" and left.json()["status"] == "open"
    renamed = await founder.patch(url, json={"title": "One customer is half of sales", "module": ""})
    assert renamed.json()["title"] == "One customer is half of sales" and renamed.json()["module"] == ""
    for wrong in ({"owner_user_id": NOBODY}, {"module": "banana"}):
        assert (await founder.patch(url, json=wrong)).status_code == 422
        assert (await founder.post(st(business, "/risks"), json={"title": "x", **wrong})).status_code == 422


async def test_what_the_checks_find_can_go_on_the_list_now(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: Any
) -> None:
    found = [strategy.Risk("unsigned", "low", "legal", "3 contracts are still not signed.")]
    monkeypatch.setattr(strategy, "find_risks", lambda n: found)
    assert (await founder.post(st(business, "/risks/look"))).json() == {
        "found": 1,
        "added": 1,
        "reopened": 0,
        "closed": 0,
        "kept": 0,
    }
    row = (await founder.get(st(business, "/risks"))).json()["items"][0]
    assert row["source"] == "found" and row["title"] == found[0].message
    own_words = await founder.patch(st(business, f"/risks/{row['id']}"), json={"title": "Mine"})
    assert own_words.status_code == 422
    found.clear()
    assert (await founder.post(st(business, "/risks/look"))).json()["closed"] == 1


async def test_a_written_risk_someone_chose_to_live_with_comes_back_on_its_date(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    rid = (await founder.post(st(business, "/risks"), json={"title": "Prices may rise"})).json()["id"]
    lived = await founder.patch(st(business, f"/risks/{rid}"), json={"status": "accepted", "review_days": 30})
    until = date.fromisoformat(lived.json()["review_by"])
    async with services.db.tenant(bid) as s:
        assert (await risks.sync(s, bid, [], until - timedelta(days=1)))["reopened"] == 0
        assert (await risks.sync(s, bid, [], until))["reopened"] == 1
        row = await s.get(RiskEntry, uuid.UUID(rid))
        assert row is not None and row.status == "open" and row.review_by is None
        told = await s.scalar(select(Notification).where(Notification.kind == "strategy.risk_back"))
        assert told is not None and told.link == f"/strategy/{rid}" and "Prices may rise" in told.title


# ---------------------------------------------------------------- testing an idea


async def test_an_ideas_test_gets_its_page_later_or_is_stopped(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        page = LandingPage(business_id=bid, slug=f"i-{uuid.uuid4().hex[:6]}", title="Box", views=40, submissions=12)
        s.add(page)
        await s.flush()
        page_id = str(page.id)
    idea = {"idea": "A monthly box", "promise": "Fresh every month", "target_signups": 10, "target_conversations": 0}
    first = (await founder.post(st(business, "/demand-checks"), json=idea)).json()["id"]
    second = (await founder.post(st(business, "/demand-checks"), json=idea)).json()["id"]
    bad = await founder.patch(st(business, f"/demand-checks/{first}"), json={"landing_page_id": NOBODY})
    assert bad.status_code == 422
    linked = await founder.patch(st(business, f"/demand-checks/{first}"), json={"landing_page_id": page_id})
    assert linked.json()["status"] == "passed" and linked.json()["progress"]["signups"] == 12
    stopped = await founder.patch(st(business, f"/demand-checks/{second}"), json={"stop": True})
    assert stopped.json()["status"] == "stopped"
    assert (await founder.patch(st(business, f"/demand-checks/{second}"), json={"stop": True})).status_code == 422
    async with services.db.tenant(bid) as s:
        told = await s.scalar(select(Notification).where(Notification.kind == "strategy.demand"))
        assert told is not None and told.link == f"/strategy/{first}"


# ---------------------------------------------------------------- the board


async def test_the_board_list_is_kept_beside_other_settings_and_a_pack_can_be_asked_for_later(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    now = today_in(business["timezone"])
    period = quarter_of(quarter_bounds(quarter_of(now))[0] - timedelta(days=1))
    bid = business["id"]
    await founder.patch(f"/api/v1/b/{bid}", json={"settings": {"strategy": {"something_else": 1}}})
    made = await founder.post(st(business, "/board-packs"), json={"period": period})
    assert made.json()["decision_id"] is None and made.json()["waiting"] is False
    early = await founder.post(st(business, f"/board-packs/{period}/send"))
    assert early.status_code == 422 and "who gets it" in early.json()["detail"]

    assert (await founder.put(st(business, "/board"), json={"emails": ["not an address"]})).status_code == 422
    saved = await founder.put(st(business, "/board"), json={"emails": ["Chair@board.example", "chair@board.example"]})
    assert saved.json() == {"emails": ["chair@board.example"]}
    assert (await founder.get(st(business, "/board"))).json() == saved.json()
    settings = (await founder.get(f"/api/v1/b/{bid}")).json()["settings"]
    assert settings["strategy"]["something_else"] == 1

    await founder.post(st(business, "/risks"), json={"title": "The roof leaks", "likelihood": 5, "impact": 5})
    fresh = (await founder.post(st(business, f"/board-packs/{period}/refresh"))).json()
    assert any("The roof leaks" in x["text"] for x in fresh["sections"] if x["title"] == "Top risks")
    asked = (await founder.post(st(business, f"/board-packs/{period}/send"))).json()
    assert asked["waiting"] is True and asked["status"] == "draft" and asked["decision_id"]
    for act in ("send", "refresh"):  # what the founder says yes to is what is sent
        assert (await founder.post(st(business, f"/board-packs/{period}/{act}"))).status_code == 409
    assert (await founder.get(st(business, "/board-packs"))).json()["items"][0]["waiting"] is True
    await _approve(founder, business, asked["decision_id"])
    await Worker(services).run_until_idle()
    sent = (await founder.get(st(business, "/board-packs"))).json()["items"][0]
    assert sent["status"] == "sent" and sent["waiting"] is False
    assert (await founder.post(st(business, f"/board-packs/{period}/refresh"))).status_code == 409
    assert (await founder.post(st(business, "/board-packs"), json={"period": "2101-Q1"})).status_code == 422


# ---------------------------------------------------------------- one address for every record, and plain names


async def test_one_address_opens_every_kind_of_record(founder: Any, business: dict[str, Any]) -> None:
    target = {"title": "Ten customers", "metric": "gtm.customers", "target": 10, "due_date": SOON}
    made = {
        "objective": await founder.post(st(business, "/objectives"), json=target),
        "risk": await founder.post(st(business, "/risks"), json={"title": "A flood"}),
        "demand_check": await founder.post(st(business, "/demand-checks"), json={"idea": "A box", "promise": "Fresh"}),
        "board_pack": await founder.post(
            st(business, "/board-packs"), json={"period": quarter_of(today_in(business["timezone"]))}
        ),
    }
    for kind, res in made.items():
        found = (await founder.get(st(business, f"/lookup/{res.json()['id']}"))).json()
        assert found == {"id": res.json()["id"], "kind": kind}
    assert (await founder.get(st(business, f"/lookup/{NOBODY}"))).status_code == 404


async def test_the_week_names_a_repeated_mistake_once_and_signals_have_names(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        for n in range(3):
            s.add(
                Incident(
                    business_id=bid,
                    kind="failed_action",
                    module="finance",
                    severity=0.5,
                    title="An invoice went out twice",
                    source_type="decision",
                    source_id=str(n),
                    occurred_at=utcnow(),
                )
            )
    items = (await founder.get(f"/api/v1/b/{bid}/ceo/agenda")).json()["items"]
    assert [i["title"] for i in items] == ["An invoice went out twice"] and "3 times" in items[0]["why"]
    assert (await founder.post(f"/api/v1/b/{bid}/brain/conditions/check")).status_code == 200
    signals = (await founder.get(f"/api/v1/b/{bid}/brain/conditions")).json()["signals"]
    assert {x["key"]: x["label"] for x in signals}["payment_days"] == "Days to get paid"


async def test_writing_this_weeks_review_again_tells_nobody_twice(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    for _ in range(2):
        week = (await founder.post(f"/api/v1/b/{bid}/brain/reviews")).json()["week"]
    async with services.db.tenant(bid) as s:
        notes = select(Notification).where(Notification.kind == "brain.weekly_review")
        told = list((await s.execute(notes)).scalars())
    assert [n.link for n in told] == [f"/strategy/{week}"]


async def test_many_new_mistakes_do_not_slow_the_score_down(
    services: Services, business: dict[str, Any], monkeypatch: Any
) -> None:
    bid, now, reads = uuid.UUID(business["id"]), utcnow(), []
    real = adaptation.weekly

    async def counted(*args: Any) -> Any:
        reads.append(args)
        return await real(*args)

    monkeypatch.setattr(adaptation, "weekly", counted)
    async with services.db.tenant(bid) as session:
        for n in range(30):
            at = now - timedelta(minutes=n)
            mistake = {"kind": "failed_action", "severity": 0.5, "source_type": "decision", "source_id": str(n)}
            session.add(Incident(business_id=bid, module="ops", title=f"Late {n}", occurred_at=at, **mistake))
        await session.flush()
        out = await adaptation.measures(session, bid, 100.0, now)
    assert out["ops"]["still_recovering"] and out["ops"]["recovery_days"] is None
    assert len(reads) <= adaptation.LOOKBACK_WEEKS + 2 * adaptation.SEASON_WEEKS


async def test_a_price_has_a_ceiling_and_its_card_names_the_currency(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as session:
        biz = await session.get(Business, bid)
        assert biz is not None
        biz.settings = {**(biz.settings or {}), "sales": {"price_book": {"Retainer": 100_000}}}
        currency = biz.currency
    for path, field in (("/pricing/tests", "test_minor"), ("/pricing/changes", "new_minor")):
        for minor in (2_147_483_648, 10**20, 0):
            r = await founder.post(st(business, path), json={"line": "Retainer", field: minor})
            assert r.status_code == 422, r.text
    top = await founder.post(st(business, "/pricing/tests"), json={"line": "Retainer", "test_minor": 2_000_000_000})
    assert top.status_code == 201, top.text
    made = await founder.post(st(business, "/pricing/changes"), json={"line": "Retainer", "new_minor": 125_050})
    assert made.status_code == 201, made.text
    async with services.db.tenant(bid) as session:
        card = await session.get(Decision, uuid.UUID(made.json()["decision_id"]))
        assert card is not None
        was, now = format_money(100_000, currency), format_money(125_050, currency)
        assert card.title == f"Change the price of “Retainer” from {was} to {now}"


async def test_what_the_team_is_paid_stays_with_admins(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    metric, bid = "people.monthly_payroll_minor", uuid.UUID(business["id"])
    async with services.db.tenant(bid) as session:
        aim = {"title": "Keep pay in check", "metric": metric, "target": 1.0, "direction": "down"}
        session.add(Objective(business_id=bid, due_date=date.today() + timedelta(days=9), **aim))
        kept = {"people": {"monthly_payroll_minor": 9, "headcount": 2}}
        session.add(Review(business_id=bid, week="2026-W01", summary="", risks=[], objectives=[], numbers=kept))
    viewer = await other_user(app, "Vik Viewer")
    async with services.db.session() as session:
        session.add(Membership(user_id=uuid.UUID(viewer.user["id"]), business_id=bid, role="viewer"))
    for who, sees in ((founder, True), (viewer, False)):
        offered = (await who.get(st(business, "/measures"))).json()["items"]
        assert offered and (metric in {i["metric"] for i in offered}) is sees
        assert (metric in {i["metric"] for i in (await who.get(st(business, "/objectives"))).json()["items"]}) is sees
        seen = (await who.get(st(business, "/overview"))).json()
        assert ("monthly_payroll_minor" in seen["numbers"]["people"]) is sees
        assert bool(seen["objectives"]) is sees
        note = (await who.get(st(business, "/reviews"))).json()["items"][0]
        assert note["numbers"]["people"].get("monthly_payroll_minor") == (9 if sees else None)
    found = strategy.find_risks(
        {"finance": {"cash_minor": 5, "currency": "EUR"}, "people": {"monthly_payroll_minor": 9}}
    )
    assert [r.message for r in found if r.key == "payroll_cover"] == ["Cash is less than one month of pay."]
