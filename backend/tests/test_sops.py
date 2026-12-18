"""How each pack's work is done: built in, the specialist's, or the business's own; what agents read before working."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import delete, select

from projectx.kernel.ids import uuid7
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine import sops
from projectx.spine.bench.models import BenchQueueItem, HelpItem, Operator
from projectx.spine.gateway.contracts import ChatMessage, ModelRequest
from projectx.spine.gateway.models import ModelCall
from projectx.spine.memory.service import remember
from projectx.spine.packs.registry import PACKS, ship_versions
from projectx.spine.policy.actions import get_action
from projectx.spine.policy.autonomy import get_state
from projectx.spine.policy.levels import Level
from projectx.spine.twin.models import Contact
from tests.test_human_help import _operator, _staff

SUPPORT = "ops.support"
BENCH = "/api/v1/bench"


@pytest.fixture(autouse=True)
async def _no_steps_left_behind(services: Services) -> AsyncIterator[None]:
    """A specialist's steps are for every business, so they would reach the other tests."""
    yield
    async with services.db.session() as s:
        await s.execute(delete(sops.Sop))
        await s.execute(delete(sops.SopNote))


def url(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


async def _specialist(app: Any, services: Services, *modules: str) -> Any:
    staff = await _staff(app, services)
    op = await _operator(app, services, staff, "Meera")
    body = {"user_id": op.user["id"], "display_name": "Meera", "modules": list(modules)}
    res = await staff.put(f"{BENCH}/operators", json=body)
    assert res.status_code == 200 and res.json()["specialist_for"] == sorted(modules), res.text
    op.staff = staff
    return op


async def _prompt(services: Services, business: dict[str, Any], task: str) -> str:
    bid = uuid.UUID(business["id"])
    request = ModelRequest(task=task, system="Answer.", messages=[ChatMessage("user", "Hello")], cache=False)
    result = await services.gateway.run(bid, request)
    async with services.db.tenant(bid) as s:
        call = await s.get(ModelCall, result.call_ids[-1])
        assert call is not None
        return str(call.prompt["system"])


async def test_the_closest_version_of_the_steps_wins_and_agents_read_it(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    built_in = (await founder.get(url(business, f"/sops/{SUPPORT}"))).json()["in_force"]
    assert built_in == {"by": "built in", "version": 0, "steps": list(PACKS[SUPPORT].playbook)}
    assert await _prompt(services, business, "ops.answer") == "Answer.", "nothing extra for the built-in way"

    meera = await _specialist(app, services, "ops")
    body = {"steps": ["Read the order first", " Answer in  two sentences "], "change": "Answers were too long"}
    res = await meera.put(f"{BENCH}/sops/{SUPPORT}", json=body)
    assert res.status_code == 200, res.text
    read = (await founder.get(url(business, f"/sops/{SUPPORT}"))).json()["in_force"]
    assert (read["by"], read["steps"]) == ("specialist", ["Read the order first", "Answer in two sentences"])
    assert "2. Answer in two sentences" in await _prompt(services, business, "ops.answer")
    assert await _prompt(services, business, "gtm.inbox.triage") == "Answer.", "only for that pack's work"

    own = await founder.put(url(business, f"/sops/{SUPPORT}"), json={"steps": ["Always offer a call"]})
    assert own.status_code == 200 and own.json()["in_force"]["by"] == "business"
    prompt = await _prompt(services, business, "ops.answer")
    assert "Always offer a call" in prompt and "two sentences" not in prompt
    back = await founder.put(url(business, f"/sops/{SUPPORT}"), json={"steps": []})
    assert back.json()["in_force"]["by"] == "specialist"
    history = (await founder.get(url(business, f"/sops/{SUPPORT}"))).json()["your_versions"]
    assert [v["version"] for v in history] == [2, 1]


async def test_approved_lessons_reach_every_agent_not_only_the_content_writer(
    services: Services, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        await remember(
            s,
            bid,
            shelf="playbook",
            kind="playbook_rule",
            title="Never promise a delivery date",
            lesson="Never promise a delivery date",
            tags=[SUPPORT],
        )
    assert "Never promise a delivery date" in await _prompt(services, business, "ops.answer")


async def test_new_steps_have_to_earn_working_alone_again(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    action = next(a for a in PACKS["finance.billing"].actions() if a.key == "finance.send_invoice")

    async def level(set_to: Level | None = None) -> int:
        async with services.db.tenant(bid) as s:
            state = await get_state(s, bid, get_action(action.key))
            if set_to is not None:
                state.level = int(set_to)
            return state.level

    async def daily() -> None:
        async with services.db.tenant(bid) as s:
            await ship_versions(s, bid)

    await daily()
    await level(Level.RUN_AND_TELL)
    await daily()
    assert await level() == Level.RUN_AND_TELL, "nothing new, nothing changes"
    await founder.put(url(business, "/sops/finance.billing"), json={"steps": ["Invoice on the first"]})
    assert await level() == Level.ASK_FIRST, "at once for the business's own steps"
    await level(Level.RUN_AND_TELL)
    meera = await _specialist(app, services, "finance")
    await meera.put(f"{BENCH}/sops/finance.billing", json={"steps": ["Check the address"], "change": "Wrong addresses"})
    await daily()
    assert await level() == Level.ASK_FIRST


async def test_who_may_write_steps(app: Any, services: Services, founder: Any, business: dict[str, Any]) -> None:
    body = {"steps": ["x"], "change": "because"}
    assert (await founder.put(f"{BENCH}/sops/{SUPPORT}", json=body)).status_code in (403, 404)
    meera = await _specialist(app, services, "finance")
    assert (await meera.put(f"{BENCH}/sops/{SUPPORT}", json=body)).status_code == 403
    assert (await meera.put(url(business, f"/sops/{SUPPORT}"), json=body)).status_code in (403, 404)
    bad = {"user_id": meera.user["id"], "display_name": "Meera", "modules": ["cooking"]}
    assert (await meera.staff.put(f"{BENCH}/operators", json=bad)).status_code == 422
    kept = await meera.staff.put(f"{BENCH}/operators", json={"user_id": meera.user["id"], "display_name": "M"})
    assert kept.json()["specialist_for"] == ["finance"], "not mentioned, not changed"
    assert (await founder.put(url(business, "/sops/no.such"), json=body)).status_code == 404
    assert (await founder.put(url(business, f"/sops/{SUPPORT}"), json={"steps": ["x" * 501]})).status_code == 422


async def test_hand_work_leaves_a_note_without_anyone_in_it(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid, item_id = uuid.UUID(business["id"]), uuid7()
    meera = await _specialist(app, services, "ops")
    async with services.db.tenant(bid) as s:
        op = await s.scalar(select(Operator).where(Operator.user_id == uuid.UUID(meera.user["id"])))
        assert op is not None
        s.add(
            Contact(business_id=bid, email="ann@x.example", name="Ann Verghese", company="Blue Kite", stage="customer")
        )
        common = {"source": "agent", "handler": "projectx", "status": "claimed", "kind": "do", "pack": SUPPORT}
        s.add(HelpItem(id=item_id, business_id=bid, title="Refund", assignee_id=op.user_id, opened_at=None, **common))
        await s.flush()
        s.add(
            BenchQueueItem(
                item_id=item_id,
                business_id=bid,
                operator_id=op.id,
                kind="do",
                pack=SUPPORT,
                status="claimed",
                claimed_at=utcnow(),
            )
        )
    packet = await meera.get(f"{BENCH}/items/{bid}/{item_id}")
    assert packet.status_code == 200, packet.text
    assert packet.json()["how_its_done"]["steps"] == list(PACKS[SUPPORT].playbook)

    who = "Ann Verghese of Blue Kite (ann@x.example)"
    learned = f"{who} wrote to {business['name']}: ask for the order first. Tell Verghese."
    done = await meera.post(f"{BENCH}/items/{bid}/{item_id}/done", json={"note": "Refunded", "learned": learned})
    assert done.status_code == 200, done.text
    desk = (await meera.get(f"{BENCH}/sops")).json()
    support = desk["packs"][0]
    assert support["pack"] == SUPPORT, "where people left notes comes first"
    [note] = support["notes"]
    assert "ask for the order first" in note["text"]
    for private in ("Ann", "Verghese", "Blue", "Kite", "ann@", business["name"]):
        assert private not in note["text"]
    [score] = [
        o
        for o in (await meera.staff.get(f"{BENCH}/operators")).json()["operators"]
        if o["display_name"] == "Meera" and o["notes_left"]
    ]
    assert score["notes_left"] == 1 and score["specialist_for"] == ["ops"]

    body = {"steps": ["Ask for the order first"], "change": "From hand work", "notes": [note["id"]]}
    assert (await meera.put(f"{BENCH}/sops/{SUPPORT}", json=body)).status_code == 200
    after = next(p for p in (await meera.get(f"{BENCH}/sops")).json()["packs"] if p["pack"] == SUPPORT)
    assert after["notes"] == [] and after["version"] >= 1


async def test_the_desk_counts_quality_across_businesses(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    before = (await sops.quality(services, ["finance.billing"]))["finance.billing"]
    async with services.db.tenant(bid) as s:
        state = await get_state(s, bid, get_action("finance.send_invoice"))
        state.total_runs, state.total_edits, state.total_rejections, state.total_reversals = 9, 2, 1, 1
    after = (await sops.quality(services, ["finance.billing"]))["finance.billing"]
    assert {k: after[k] - before[k] for k in after} == {"ran": 9, "changed": 2, "turned_down": 1, "undone": 1}


def test_every_task_with_steps_belongs_to_a_real_pack() -> None:
    assert set(sops.TASK_PACK.values()) <= set(PACKS)
