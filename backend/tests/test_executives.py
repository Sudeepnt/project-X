"""The executive layer: department leads and the AI CEO's agenda, from records only."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.executives import CompanyAgenda, _score, role
from projectx.spine.incidents import Incident
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.policy.models import PolicySettings

URL = "/api/v1/b/{}"


async def waiting_decision(
    services: Services, bid: uuid.UUID, days_old: int, action: str = "gtm.send_outreach"
) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        d = Decision(
            business_id=bid,
            action_type=action,
            kind="approval",
            level=2,
            title="Send the outreach",
            requested_by="pack:gtm.outreach",
            payload={},
            created_at=utcnow() - timedelta(days=days_old),
        )
        s.add(d)
        await s.flush()
        return d.id


def test_scoring_puts_what_is_worse_first_and_rewards_what_touches_a_number() -> None:
    worse = {"module": "finance", "base": 100.0}
    milder = {"module": "finance", "base": 60.0}
    assert _score(worse, 0) > _score(milder, 0)
    assert _score({"module": "finance", "base": 40.0}, 0) > _score(
        {"module": "legal", "base": 40.0}, 0
    )  # profit vs risk
    assert _score(milder, 3) > _score(milder, 0)  # what keeps being carried over climbs, up to a cap
    assert _score(milder, 50) == _score(milder, 4)
    assert role("gtm") == "Head of Growth" and role("something_new") == "Something new lead"


async def test_a_quiet_business_has_nothing_on_its_agenda(founder: Any, business: dict[str, Any]) -> None:
    res = await founder.get(URL.format(business["id"]) + "/ceo/agenda")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["items"] == [] and body["headline"].startswith("Nothing needs your week")
    leads = (await founder.get(URL.format(business["id"]) + "/executives")).json()["items"]
    assert {e["module"] for e in leads} >= {"gtm", "finance", "ops", "people", "legal", "strategy"}
    assert all(e["status"] == "on_track" and e["executive"] for e in leads)


async def test_an_old_decision_makes_the_agenda_and_its_departments_lead_asks_for_attention(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    waiting = await waiting_decision(services, bid, days_old=6)
    await waiting_decision(services, bid, days_old=1)
    body = (await founder.get(URL.format(bid) + "/ceo/agenda")).json()
    item = next(i for i in body["items"] if i["key"] == "decisions:gtm")
    assert item["owner"] == "gtm" and item["owner_role"] == "Head of Growth" and item["needs_founder"] is True
    assert "2 decisions waiting" in item["title"] and "6 days" in item["title"]
    assert str(waiting) in item["decision_ids"] and item["moves"] == "revenue"
    gtm = (await founder.get(URL.format(bid) + "/executives/gtm")).json()
    assert gtm["status"] == "needs_attention" and gtm["decisions_waiting"] == {"count": 2, "oldest_days": 6}
    assert any("6 days" in w for w in gtm["why"])
    fresh = (await founder.get(URL.format(bid) + "/executives/finance")).json()
    assert fresh["status"] == "on_track" and fresh["decisions_waiting"]["count"] == 0


async def test_a_decision_only_a_day_old_is_not_nagged_about(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await waiting_decision(services, bid, days_old=1)
    assert (await founder.get(URL.format(bid) + "/ceo/agenda")).json()["items"] == []


async def test_open_mistakes_and_changed_conditions_rank_by_how_bad_they_are(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        s.add(
            Incident(
                business_id=bid,
                kind="failed_action",
                module="finance",
                severity=0.9,
                title="A payment went to the wrong vendor",
                source_type="decision",
                source_id="a",
                occurred_at=utcnow(),
            )
        )
        s.add(
            Incident(
                business_id=bid,
                kind="failed_action",
                module="gtm",
                severity=0.2,
                title="A typo in a newsletter",
                source_type="decision",
                source_id="b",
                occurred_at=utcnow(),
            )
        )
        policy = await s.get(PolicySettings, bid)
        assert policy is not None
        policy.degraded_modules = {"ops": utcnow().isoformat()}
    body = (await founder.get(URL.format(bid) + "/ceo/agenda")).json()
    keys = [i["key"] for i in body["items"]]
    assert keys[0].startswith("incident:") and body["items"][0]["owner"] == "finance"  # 90 + profit beats the rest
    assert keys[1] == "changed:ops" and keys[2].startswith("incident:")
    assert [i["rank"] for i in body["items"]] == [1, 2, 3]
    ops = (await founder.get(URL.format(bid) + "/executives/ops")).json()
    assert ops["status"] == "blocked" and ops["conditions_changed"] is True
    finance = (await founder.get(URL.format(bid) + "/executives/finance")).json()
    assert finance["status"] == "needs_attention" and finance["open_incidents"] == 1


async def test_only_five_make_the_agenda(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        for n in range(8):
            s.add(
                Incident(
                    business_id=bid,
                    kind="failed_action",
                    module="gtm",
                    severity=0.5 + n / 100,
                    title=f"Mistake {n}",
                    source_type="decision",
                    source_id=str(n),
                    occurred_at=utcnow(),
                )
            )
    body = (await founder.get(URL.format(bid) + "/ceo/agenda")).json()
    assert len(body["items"]) == 5 and body["considered"] == 8
    assert body["items"][0]["title"] == "Mistake 7"  # the worst first


async def test_the_weekly_agenda_is_stored_once_and_carry_over_is_read_from_records(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.spine import executives

    bid = uuid.UUID(business["id"])
    await waiting_decision(services, bid, days_old=8)
    async with services.db.tenant(bid) as s:
        for week in ("2000-W01", "2000-W02"):  # earlier weeks that also carried this item (and one that didn't)
            s.add(
                CompanyAgenda(
                    business_id=bid, week=week, items=[{"key": "decisions:gtm"}, {"key": "risk:other"}], headline="x"
                )
            )
        s.add(CompanyAgenda(business_id=bid, week="1999-W52", items=[{"key": "risk:other"}], headline="x"))
    await executives.weekly(services, bid)
    await executives.weekly(services, bid)  # a second run changes nothing
    async with services.db.tenant(bid) as s:
        rows = (await s.execute(select(CompanyAgenda).where(CompanyAgenda.week > "2001"))).scalars().all()
        events = (await s.execute(select(LedgerEvent).where(LedgerEvent.type == "spine.agenda.set"))).scalars().all()
    assert len(rows) == 1 and len(events) == 1
    item = rows[0].items[0]
    assert item["key"] == "decisions:gtm" and item["carried_weeks"] == 2
    history = (await founder.get(URL.format(bid) + "/ceo/agendas?limit=1")).json()["items"]
    assert history[0]["week"] == rows[0].week


async def test_an_agenda_is_one_businesss_own(services: Services, founder: Any, business: dict[str, Any]) -> None:
    from tests.conftest import new_business

    bid = uuid.UUID(business["id"])
    other = await new_business(founder)
    await waiting_decision(services, bid, days_old=9)
    assert (await founder.get(URL.format(bid) + "/ceo/agenda")).json()["items"]
    assert (await founder.get(URL.format(other["id"]) + "/ceo/agenda")).json()["items"] == []


async def test_a_department_that_does_not_exist_is_not_found(founder: Any, business: dict[str, Any]) -> None:
    assert (await founder.get(URL.format(business["id"]) + "/executives/made_up")).status_code == 404
