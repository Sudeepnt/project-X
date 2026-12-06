"""The weekly playbook update: lessons come only from misses that keep happening (tested against the history itself),
the whole week is one decision card, a yes ships them where agents recall them, undo restores the version before, and
a rejected set isn't proposed again until it changes."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine import playbooks as pb
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.packs.registry import PACKS
from projectx.spine.policy.actions import get_action

ACTION = "finance.send_reminder"


def _cases(spec: list[tuple[int, str]], now: datetime) -> list[pb.Case]:
    return [pb.Case(now - timedelta(days=d), ACTION, o) for d, o in spec]


def test_a_lesson_needs_a_recurring_miss_in_both_halves_and_different_weeks() -> None:
    now = utcnow()
    since = now - timedelta(days=pb.WINDOW_DAYS)
    wins = [(d, "win") for d in (85, 75, 65, 55, 45, 35, 25, 15, 8, 2)]
    steady = _cases([(80, "too_salesy"), (50, "too_salesy"), (10, "too_salesy"), *wins], now)
    rules, test = pb.propose_rules(steady, since=since, until=now)
    assert [r["id"] for r in rules] == [f"{ACTION}:too_salesy"] and rules[0]["support"] == 3
    assert "too salesy" in rules[0]["text"] and test["kept"] == 1 and test["decisions"] == 13
    one_off = _cases([(10, "wrong_facts"), *wins], now)
    assert pb.propose_rules(one_off, since=since, until=now)[0] == []  # once is not a pattern
    only_late = _cases([(10, "bad_timing"), (9, "bad_timing"), (3, "bad_timing"), *wins], now)
    assert pb.propose_rules(only_late, since=since, until=now)[0] == []  # one week, one half: not tested
    rare = _cases([(80, "edited"), (10, "edited"), *wins * 3], now)
    assert pb.propose_rules(rare, since=since, until=now)[0] == []  # under a fifth of its decisions
    assert pb.propose_rules([], since=since, until=now)[0] == []


async def _seed(services: Services, bid: uuid.UUID, spec: list[tuple[int, str]]) -> None:
    now = utcnow()
    async with services.db.tenant(bid) as s:
        for days, outcome in spec:
            at = now - timedelta(days=days)
            d = Decision(
                business_id=bid,
                action_type=ACTION,
                kind="approval",
                level=2,
                title=f"Remind {days}",
                requested_by="pack:finance.collections",
                payload={},
                created_at=at,
                decided_at=at,
                status={"win": "executed", "edited": "executed", "reversed": "undone", "failed": "failed"}.get(
                    outcome, "rejected"
                ),
                edited=outcome == "edited",
                reason_code=outcome if outcome not in ("win", "edited", "reversed", "failed") else None,
            )
            s.add(d)


WINS = [(d, "win") for d in (85, 76, 66, 56, 46, 36, 26, 16, 9, 3)]


async def test_a_week_of_history_becomes_one_card_and_a_yes_ships_the_lessons(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    pack = get_action(ACTION)
    assert pack is not None and pack.pack in PACKS
    await _seed(services, bid, [(80, "too_salesy"), (50, "too_salesy"), (10, "too_salesy"), (30, "edited"), *WINS])
    ran = await pb.update_week(services, bid, utcnow())
    assert ran["proposed"] == 1 and ran["decision_id"]
    again = await pb.update_week(services, bid, utcnow())
    assert again["proposed"] == 0  # the same set is already waiting

    card = (await founder.get(f"/api/v1/b/{bid}/playbooks")).json()
    waiting = card["waiting_for_a_yes"][0]
    assert waiting["pack"] == pack.pack and len(waiting["lessons"]) == 1 and waiting["tested"]["decisions"] == 14
    assert card["in_force"] == []

    decision = ran["decision_id"]
    approved = await founder.post(f"/api/v1/b/{bid}/decisions/{decision}/approve", json={})
    assert approved.status_code == 200, approved.text
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        notes = await pb.lessons_for(s, bid, pack.pack)
        assert "too salesy" in notes and notes.startswith("How things are done here")
    forced = (await founder.get(f"/api/v1/b/{bid}/playbooks/{pack.pack}")).json()
    assert forced["versions"][0]["status"] == "shipped" and forced["steps"] and "too salesy" in forced["notes"]
    assert (await pb.update_week(services, bid, utcnow()))["proposed"] == 0  # nothing new to say

    undone = await founder.post(f"/api/v1/b/{bid}/decisions/{decision}/undo", json={})
    assert undone.status_code in (200, 202), undone.text
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        assert await pb.lessons_for(s, bid, pack.pack) == ""
        v = await s.scalar(select(pb.PlaybookVersion).where(pb.PlaybookVersion.pack_key == pack.pack))
        assert v is not None and v.status == "reverted"


async def test_a_rejected_set_is_not_proposed_again_until_it_changes(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _seed(services, bid, [(80, "off_brand"), (45, "off_brand"), (20, "off_brand"), (8, "off_brand"), *WINS])
    first = await pb.update_week(services, bid, utcnow())
    assert first["proposed"] == 1
    no = await founder.post(
        f"/api/v1/b/{bid}/decisions/{first['decision_id']}/reject", json={"reason_code": "not_needed"}
    )
    assert no.status_code == 200, no.text
    assert (await pb.update_week(services, bid, utcnow()))["proposed"] == 0  # the founder said no to this set
    await _seed(services, bid, [(70, "wrong_facts"), (38, "wrong_facts"), (15, "wrong_facts"), (6, "wrong_facts")])
    changed = await pb.update_week(services, bid, utcnow())
    assert changed["proposed"] == 1  # the set is different now (off brand and wrong facts)
    async with services.db.tenant(bid) as s:
        latest = (
            (await s.execute(select(pb.PlaybookVersion).order_by(pb.PlaybookVersion.version.desc()))).scalars().first()
        )
        assert latest is not None and {r["miss"] for r in latest.rules} == {"off_brand", "wrong_facts"}
        statuses = [
            v.status
            for v in (await s.execute(select(pb.PlaybookVersion).order_by(pb.PlaybookVersion.version))).scalars()
        ]
        assert statuses == ["rejected", "proposed"]


async def test_the_weekly_schedule_runs_once_per_business_per_week(
    services: Services, business: dict[str, Any]
) -> None:
    from projectx.spine.jobs.models import Job

    bid = uuid.UUID(business["id"])
    now = utcnow()
    await pb.weekly(services, now)
    await pb.weekly(services, now + timedelta(hours=6))  # woken again the same week
    async with services.db.session() as s:
        jobs = list(
            (await s.execute(select(Job).where(Job.kind == "spine.playbooks.update", Job.business_id == bid))).scalars()
        )
    assert len(jobs) == 1
