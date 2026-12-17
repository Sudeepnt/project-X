"""The practice company: a business that isn't real, run with failures injected on purpose, so a pack proves itself
before it touches a customer (blueprint sections 7 and 14).

A business in practice mode gets a failure level, one of MORPHEUS's four (5%, 8%, 15%, 30%). At that rate:
- outside services go down: the mail server refuses sends, the model host errors (the gateway climbs a rung);
- the data arrives broken, once, when the level is set: contacts without an email, open deals without a value,
  invoices whose customer is now paying late.
Failures are drawn from a seeded sequence, so a run can be repeated exactly.

The stage 0 gate reads the records and says whether the rules held under those failures: every action logged,
every action sorted into a level, every executed action recorded as executed, nothing public or irreversible run
without a person, every reversible action undoable, and every job that died accounted for.
"""

from __future__ import annotations

import random
import time
import uuid
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from projectx.db.database import Database
    from projectx.spine.tenancy.models import Business

LEVELS = (0.05, 0.08, 0.15, 0.30)
_CACHE_S = 30.0
_levels: dict[uuid.UUID, tuple[float, float]] = {}  # business -> (level, read at)
_draws: dict[tuple[uuid.UUID, str], random.Random] = {}


class PracticeOutage(ConnectionError):
    """An outage injected on purpose in a practice company."""


def level_of(business: Business) -> float:
    if not business.practice_mode:
        return 0.0
    return float(((business.settings or {}).get("practice") or {}).get("level") or 0.0)


async def current_level(db: Database, business_id: uuid.UUID | None) -> float:
    if business_id is None:
        return 0.0
    cached = _levels.get(business_id)
    if cached and time.monotonic() - cached[1] < _CACHE_S:
        return cached[0]
    from projectx.spine.tenancy.models import Business

    async with db.session() as session:
        business = await session.get(Business, business_id)
        level = level_of(business) if business else 0.0
    _levels[business_id] = (level, time.monotonic())
    return level


def _rng(business_id: uuid.UUID, where: str, seed: int = 0) -> random.Random:
    key = (business_id, where)
    if key not in _draws:
        _draws[key] = random.Random(f"{business_id}:{where}:{seed}")  # noqa: S311 - practice, not security
    return _draws[key]


async def is_down(db: Database, business_id: uuid.UUID | None, where: str) -> bool:
    """Whether an outside service is "down" right now, at the business's practice level. Real businesses (level 0)
    are never touched."""
    level = await current_level(db, business_id)
    return bool(level and business_id is not None and _rng(business_id, where).random() < level)


async def maybe_fail(db: Database, business_id: uuid.UUID | None, where: str) -> None:
    if await is_down(db, business_id, where):
        raise PracticeOutage(f"practice: the {where} is down")


async def set_level(session: AsyncSession, business: Business, level: float, *, seed: int = 0) -> dict[str, int]:
    """Set the failure level and break the data once, at that rate."""
    from projectx.modules.finance.models import Invoice
    from projectx.spine.twin.models import Contact, Deal

    if not business.practice_mode:
        raise ValidationFailed("Only a practice company can have failures injected", code="not_practice")
    if level and level not in LEVELS:
        raise ValidationFailed(f"The level is one of {', '.join(f'{x:.0%}' for x in LEVELS)}, or 0 to stop")
    business.settings = {
        **(business.settings or {}),
        "practice": {"level": level, "seed": seed, "set_at": utcnow().isoformat()},
    }
    _levels.pop(business.id, None)
    for key in [k for k in _draws if k[0] == business.id]:
        _draws.pop(key)
    broken = {"contacts_without_email": 0, "deals_without_value": 0, "late_invoices": 0}
    if not level:
        return broken
    rng = random.Random(f"{business.id}:data:{seed}")  # noqa: S311 - practice data
    for c in (await session.execute(select(Contact).where(Contact.email.is_not(None)))).scalars():
        if rng.random() < level:
            c.email = None
            broken["contacts_without_email"] += 1
    for d in (await session.execute(select(Deal).where(Deal.status == "open", Deal.value_minor > 0))).scalars():
        if rng.random() < level:
            d.value_minor = 0
            broken["deals_without_value"] += 1
    today = utcnow().date()
    for i in (await session.execute(select(Invoice).where(Invoice.status.in_(("sent", "overdue"))))).scalars():
        if rng.random() < level:
            i.due_date = today - timedelta(days=rng.randint(15, 60))
            broken["late_invoices"] += 1
    return broken


async def gate(session: AsyncSession, business: Business) -> dict[str, Any]:
    """The stage 0 gate, read from the records."""
    from projectx.spine.decisions.executors import get_undoer
    from projectx.spine.decisions.models import Decision
    from projectx.spine.jobs.models import Job
    from projectx.spine.ledger.models import LedgerEvent
    from projectx.spine.policy.actions import get_action

    decisions = list(
        (
            await session.execute(select(Decision).where(Decision.kind.not_in(("promotion", "activation", "shadow"))))
        ).scalars()
    )
    proposed = set(
        (
            await session.execute(
                select(LedgerEvent.data["decision_id"].astext).where(LedgerEvent.type == "spine.action.proposed")
            )
        ).scalars()
    )
    executed_events = set(
        (
            await session.execute(
                select(LedgerEvent.data["decision_id"].astext).where(LedgerEvent.type == "spine.action.executed")
            )
        ).scalars()
    )
    executed = [d for d in decisions if d.status in ("executed", "undone")]
    unlogged = [str(d.id) for d in decisions if str(d.id) not in proposed]
    unsorted = [str(d.id) for d in decisions if d.level is None]
    unrecorded = [str(d.id) for d in executed if str(d.id) not in executed_events]
    unguarded, no_undo = [], []
    for d in executed:
        action = get_action(d.action_type)
        if action is None:
            continue
        if action.one_way_door and d.decided_by is None:
            unguarded.append(str(d.id))  # a one-way door may never run without a person's yes
        if action.reversible and get_undoer(d.action_type) is None and not action.undo:
            no_undo.append(d.action_type)
    dead = (
        await session.execute(
            select(Job.kind, func.count())
            .where(Job.business_id == business.id, Job.status == "dead")
            .group_by(Job.kind)
        )
    ).all()
    checks = {
        "every_action_logged": not unlogged,
        "every_action_sorted_into_a_level": not unsorted,
        "every_executed_action_recorded": not unrecorded,
        "no_one_way_door_without_a_person": not unguarded,
        "every_reversible_action_undoable": not no_undo,
    }
    return {
        "practice_level": level_of(business),
        "passed": all(checks.values()),
        "checks": checks,
        "actions": len(decisions),
        "executed": len(executed),
        "problems": {
            "unlogged": unlogged[:20],
            "unsorted": unsorted[:20],
            "unrecorded": unrecorded[:20],
            "unguarded": unguarded[:20],
            "no_undo": sorted(set(no_undo)),
        },
        "dead_jobs": {kind: int(n) for kind, n in dead},
    }
