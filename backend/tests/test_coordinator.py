"""The coordinator: one message to a person at a time. The higher rank goes first, an equal rank goes to the older, the
other waits behind it (never dropped, never runs alone, can't be approved first), a hold ends when the one ahead is
decided or after two days, and a loop of holds is cut."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine import coordinator as co
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.twin.models import Contact

OUTREACH, DEMAND, REMINDER = "gtm.send_outreach", "legal.send_demand_letter", "finance.send_reminder"


async def _person(services: Services, bid: uuid.UUID, email: str) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        c = Contact(business_id=bid, email=email, stage="lead", status="new", handles={}, attributes={}, tags=[])
        s.add(c)
        await s.flush()
        return c.id


async def _propose(services: Services, bid: uuid.UUID, action: str, person: uuid.UUID, title: str) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        out = await decisions.propose(
            s,
            bid,
            decisions.Proposal(
                action_type=action,
                title=title,
                payload={"contact_id": str(person)},
                requested_by="pack:test",
                priority=40,
            ),
        )
        assert out.decision_id is not None
        return out.decision_id


async def _reasons(services: Services, bid: uuid.UUID, did: uuid.UUID) -> list[str]:
    async with services.db.tenant(bid) as s:
        d = await s.get(Decision, did)
        assert d is not None
        return [str(r["code"]) for r in d.reasons]


def _approve(business: dict[str, Any], did: uuid.UUID) -> str:
    return f"/api/v1/b/{business['id']}/decisions/{did}/approve"


async def test_the_higher_rank_goes_first_and_the_other_waits_behind_it(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    ann = await _person(services, bid, "ann@example.com")
    bob = await _person(services, bid, "bob@example.com")
    sales = await _propose(services, bid, OUTREACH, ann, "Pitch Ann")
    assert not [r for r in await _reasons(services, bid, sales) if r.startswith(co.HOLD)]  # nothing ahead of it
    other = await _propose(services, bid, OUTREACH, bob, "Pitch Bob")  # another person: untouched
    assert not [r for r in await _reasons(services, bid, other) if r.startswith(co.HOLD)]

    legal = await _propose(services, bid, DEMAND, ann, "Demand letter to Ann")  # outranks the pitch
    assert not [r for r in await _reasons(services, bid, legal) if r.startswith(co.HOLD)]
    assert f"{co.HOLD}{legal}" in await _reasons(services, bid, sales)  # the pitch now waits behind it

    blocked = await founder.post(_approve(business, sales), json={})
    assert blocked.status_code == 409 and blocked.json()["code"] == "coordinator_hold"
    assert "Demand letter to Ann" in blocked.json()["detail"]
    waiting = (await founder.get(f"/api/v1/b/{bid}/coordinator")).json()["waiting"]
    assert [(w["title"], w["waits_for_title"]) for w in waiting] == [("Pitch Ann", "Demand letter to Ann")]
    assert (await founder.post(_approve(business, other), json={})).status_code == 200  # Bob's pitch goes freely

    no = await founder.post(f"/api/v1/b/{bid}/decisions/{legal}/reject", json={"reason_code": "not_needed"})
    assert no.status_code == 200
    assert (await founder.post(_approve(business, sales), json={})).status_code == 200  # the one ahead was decided
    assert (await founder.get(f"/api/v1/b/{bid}/coordinator")).json()["waiting"] == []


async def test_a_lower_rank_arriving_later_waits_and_an_equal_rank_goes_to_the_older(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cat = await _person(services, bid, "cat@example.com")
    legal = await _propose(services, bid, DEMAND, cat, "Demand letter to Cat")
    later = await _propose(services, bid, OUTREACH, cat, "Pitch Cat")
    assert f"{co.HOLD}{legal}" in await _reasons(services, bid, later)  # held from the start, so it can't auto-run
    assert (await founder.post(_approve(business, later), json={})).status_code == 409

    dan = await _person(services, bid, "dan@example.com")
    first = await _propose(services, bid, OUTREACH, dan, "First pitch to Dan")
    second = await _propose(services, bid, OUTREACH, dan, "Second pitch to Dan")
    assert f"{co.HOLD}{first}" in await _reasons(services, bid, second)
    assert not [r for r in await _reasons(services, bid, first) if r.startswith(co.HOLD)]  # never both held


async def test_a_message_sent_in_the_last_day_is_noted_without_blocking(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    eve = await _person(services, bid, "eve@example.com")
    sent = await _propose(services, bid, OUTREACH, eve, "Pitch Eve")
    async with services.db.tenant(bid) as s:
        d = await s.get(Decision, sent)
        assert d is not None
        d.status, d.executed_at = "executed", utcnow() - timedelta(hours=3)
    reminder = await _propose(services, bid, REMINDER, eve, "Remind Eve")
    codes = await _reasons(services, bid, reminder)
    assert co.RECENT in codes and not [c for c in codes if c.startswith(co.HOLD)]
    assert (await founder.post(_approve(business, reminder), json={})).status_code == 200  # a note, not a block


async def test_stale_holds_and_loops_are_cleared_by_the_sweep(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    fay = await _person(services, bid, "fay@example.com")
    legal = await _propose(services, bid, DEMAND, fay, "Demand letter to Fay")
    sales = await _propose(services, bid, OUTREACH, fay, "Pitch Fay")
    assert (await co.sweep(services, bid, utcnow())) == {"released": 0, "cycles": 0}  # fresh holds stay
    assert (await founder.post(_approve(business, sales), json={})).status_code == 409

    three_days = utcnow() + timedelta(days=3)
    assert (await co.sweep(services, bid, three_days)) == {"released": 1, "cycles": 0}  # the founder never looked
    assert co.RELEASED in await _reasons(services, bid, sales)
    assert (await founder.post(_approve(business, sales), json={})).status_code == 200
    async with services.db.tenant(bid) as s:
        ahead = await s.get(Decision, legal)
        assert ahead is not None and ahead.status == "pending"  # the one ahead is untouched, never dropped

    gus = await _person(services, bid, "gus@example.com")
    a = await _propose(services, bid, OUTREACH, gus, "Pitch Gus A")
    b = await _propose(services, bid, DEMAND, gus, "Demand letter to Gus")
    async with services.db.tenant(bid) as s:  # force a loop: each waits behind the other
        da, db = await s.get(Decision, a), await s.get(Decision, b)
        assert da is not None and db is not None
        now = utcnow().isoformat()
        da.reasons = [*da.reasons, {"code": f"{co.HOLD}{b}", "cap": "ask_first", "message": "x", "at": now}]
        db.reasons = [r for r in db.reasons if not str(r["code"]).startswith(co.HOLD)] + [
            {"code": f"{co.HOLD}{a}", "cap": "ask_first", "message": "x", "at": now}
        ]
    cut = await co.sweep(services, bid, utcnow())
    assert cut["cycles"] == 1
    async with services.db.tenant(bid) as s:
        free = [d for d in (await s.get(Decision, a), await s.get(Decision, b)) if d and not await co.blocking(s, d)]
        assert len(free) >= 1  # the loop is gone: someone can go
        events = await s.scalar(
            select(func.count()).select_from(LedgerEvent).where(LedgerEvent.type == "spine.coordinator.resolved")
        )
        assert events and events >= 3  # holds, a release and a cycle are all on record
