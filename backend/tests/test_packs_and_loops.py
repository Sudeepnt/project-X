"""Packs have all seven parts, every loop has a pack and a trigger that really fires, closure is read from one
business's records, a new pack version drops autonomy one level, and the worker loads every scheduled job."""

from __future__ import annotations

import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import update

from projectx.services import Services
from projectx.spine.desk.models import KINDS
from projectx.spine.ledger.service import Actor, append
from projectx.spine.modules import load_modules
from projectx.spine.packs import registry
from projectx.spine.policy.actions import get_action
from projectx.spine.policy.autonomy import get_state
from projectx.spine.policy.levels import Level
from projectx.spine.policy.models import AutonomyState

load_modules()  # packs read the actions and events the departments register
TESTS = Path(__file__).parent


def test_every_pack_has_its_seven_parts_and_ships_only_with_existing_tests() -> None:
    load_modules()  # as the app does: every module registers its events before a proof is looked up
    for pack in registry.PACKS.values():
        assert pack.loop in registry.LOOPS, pack.key
        assert len(pack.playbook) >= 3, f"{pack.key}: a playbook is steps, not a sentence"
        assert pack.proofs, f"{pack.key}: no verifier"
        assert pack.handshake is None or pack.handshake in KINDS, pack.key
        assert re.fullmatch(r"\d+\.\d+\.\d+", pack.version) and pack.changelog[-1][0] == pack.version, pack.key
        assert pack.tests, f"{pack.key}: a pack ships only with tests"
        for t in pack.tests:
            file, name = t.split("::")
            assert re.search(rf"def {name}\(", (TESTS / file).read_text()), f"{pack.key}: missing test {t}"
        for proof in pack.proofs:
            from projectx.spine.ledger.events import get_event_type

            get_event_type(proof.event)  # proofs are real ledger events
        for action in pack.actions():
            assert get_action(action.key) is action


def test_every_loop_has_a_pack_and_starts_by_itself() -> None:
    for loop in registry.LOOPS.values():
        assert any(p.loop == loop.key for p in registry.PACKS.values()), f"{loop.key}: no pack closes it"
        assert any(registry.trigger_registered(t) for t in loop.triggers), f"{loop.key}: nothing starts it"
    assert len(registry.LOOPS) == 12


def test_stages_follow_the_lowest_level_of_a_packs_actions() -> None:
    assert registry.stage_of([int(Level.DRAFT), int(Level.RUN)]) == "draft"
    assert registry.stage_of([int(Level.ASK_FIRST), int(Level.RUN)]) == "supervised"
    assert registry.stage_of([int(Level.RUN_AND_TELL), int(Level.RUN)]) == "trusted"


async def test_a_loop_is_closed_only_from_the_records_and_unproven_work_shows(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    before = (await founder.get(f"/api/v1/b/{bid}/loops")).json()
    cash = next(i for i in before["items"] if i["key"] == "invoice_to_cash")
    assert cash["closed"] is False and cash["checks"]["starts_by_itself"] is True
    assert cash["checks"]["in_the_record"] is False

    async with services.db.tenant(bid) as s:
        for _ in range(2):  # the agent says it sent two invoices...
            await append(
                s,
                business_id=bid,
                type="spine.action.executed",
                actor=Actor.agent("finance"),
                data={"action_type": "finance.send_invoice", "decision_id": str(uuid.uuid4())},
            )
        await append(  # ...the records prove one was paid
            s,
            business_id=bid,
            type="finance.invoice.paid",
            actor=Actor.agent("finance"),
            data={"invoice_id": str(uuid.uuid4()), "status": "paid", "total_minor": 5000, "currency": "INR"},
        )
        action = get_action("finance.send_invoice")
        assert action is not None
        state = await get_state(s, bid, action)
        state.total_runs += 1  # the result moved the next run (earned autonomy counts it)

    after = (await founder.get(f"/api/v1/b/{bid}/loops")).json()
    cash = next(i for i in after["items"] if i["key"] == "invoice_to_cash")
    assert cash["closed"] is True, cash
    assert after["closed"] >= 1 and after["of"] == 12
    billing = (await founder.get(f"/api/v1/b/{bid}/packs/finance.billing")).json()
    assert billing["parts"]["verifier"]["claimed"] == 2 and billing["parts"]["verifier"]["proven"] == 1
    assert billing["parts"]["verifier"]["unproven"] == 1  # "marked done" that the records don't show
    assert billing["parts"]["handshake"] == "accounting" and billing["stage"] in ("supervised", "trusted")
    assert set(billing["parts"]) == {
        "playbook",
        "playbook_by",
        "tools",
        "policy",
        "verifier",
        "memory",
        "handshake",
        "version",
    }
    assert len((await founder.get(f"/api/v1/b/{bid}/packs")).json()["items"]) == len(registry.PACKS)


async def test_a_new_pack_version_drops_its_actions_one_level_once(
    services: Services, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        action = get_action("finance.send_reminder")
        assert action is not None and action.pack == "finance.collections"
        await get_state(s, bid, action)
        await s.execute(
            update(AutonomyState)
            .where(AutonomyState.business_id == bid, AutonomyState.action_type == action.key)
            .values(level=int(Level.RUN), pack_version="0.9.0")
        )
    async with services.db.tenant(bid) as s:
        changed = await registry.ship_versions(s, bid)
        assert "finance.send_reminder" in changed
    async with services.db.tenant(bid) as s:
        state = await get_state(s, bid, action)
        assert state.level == int(Level.RUN_AND_TELL) and state.pack_version == "1.0.0"
        assert "finance.send_reminder" not in await registry.ship_versions(s, bid)  # same version: nothing moves


def test_the_worker_loads_every_scheduled_job_and_handler() -> None:
    """The worker process only calls load_modules(); a schedule declared in a file it never imports never runs."""
    src = Path(__file__).parents[1] / "src"
    declared = sorted(
        str(p.relative_to(src)).removesuffix(".py").replace("/", ".")
        for p in src.rglob("*.py")
        if re.search(r"^@(periodic|job)\(", p.read_text(), re.M)
    )
    code = (
        "import sys\nfrom projectx.spine.modules import load_modules\nload_modules()\n"
        f"missing = [m for m in {declared!r} if m not in sys.modules]\nprint(missing)\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)  # noqa: S603
    assert out.stdout.strip() == "[]", out.stdout + out.stderr
