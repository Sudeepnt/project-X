"""Every correction becomes a test case and training data.

When a person changes what an agent proposed, says no, grades a shadow draft as wrong or undoes an action, the case is
kept: what was proposed, what it should have been, and why. It is used twice:

- As a test, on every later proposal of the same kind (`repeats`). Proposing the same wrong value again, or exactly the
  thing that was turned down, always asks and says what happened last time. A case retires by itself once a person has
  approved the same value without changing it.
- As training data (`own_models`): the corrected answer, not the original one, is what our own models learn from.

Deterministic: values are compared, nothing is judged by a model.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound
from projectx.kernel.time import utcnow
from projectx.spine.activation.models import PackCase
from projectx.spine.decisions.models import Decision
from projectx.spine.policy.actions import get_action
from projectx.spine.policy.engine import Violation

REMEMBER = timedelta(days=365)


def _plain(value: Any) -> bool:
    """Worth comparing: a number, a date, a word or a text. Not a switch, an empty value or an id."""
    if isinstance(value, bool) or value in (None, "", 0):
        return False
    if isinstance(value, str):
        try:
            uuid.UUID(value)
        except ValueError:
            return True
        return False
    return isinstance(value, int | float)


async def keep(
    session: AsyncSession,
    d: Decision,
    source: str,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    reason_code: str | None = None,
    note: str | None = None,
) -> PackCase | None:
    """One case per decision; a later correction of the same one (edited, then undone) replaces it."""
    action = get_action(d.action_type)
    if action is None or action.pack is None:
        return None
    case = await session.scalar(select(PackCase).where(PackCase.decision_id == d.id).with_for_update())
    if case is None:
        case = PackCase(business_id=d.business_id, decision_id=d.id, pack=action.pack, action_type=d.action_type)
        session.add(case)
    case.source, case.subject_type, case.subject_id = source, d.subject_type, d.subject_id
    case.before, case.after = dict(before if before is not None else d.payload or {}), dict(after or {})
    case.reason_code, case.note, case.correlation_id = reason_code, note or "", d.correlation_id
    await session.flush()
    return case


def changed(old: dict[str, Any], new: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The fields that differ: (as they were, as they became)."""
    keys = [k for k in new if old.get(k) != new[k]]
    return {k: old.get(k) for k in keys}, {k: new[k] for k in keys}


async def _accepted_since(session: AsyncSession, case: PackCase, key: str, value: Any) -> bool:
    """Has a person approved this very value, unchanged, after correcting it once?"""
    rows = (
        await session.execute(
            select(Decision.payload).where(
                Decision.action_type == case.action_type,
                Decision.status.in_(("executed", "done")),
                Decision.edited.is_(False),
                Decision.decided_by.is_not(None),
                Decision.decided_at > case.created_at,
            )
        )
    ).scalars()
    return any((payload or {}).get(key) == value for payload in rows)


async def repeats(
    session: AsyncSession, action_type: str, payload: dict[str, Any], subject: tuple[str, uuid.UUID] | None
) -> tuple[Violation, ...]:
    """The test each proposal takes: is this a mistake a person already corrected?"""
    cases = (
        await session.execute(
            select(PackCase)
            .where(
                PackCase.action_type == action_type,
                PackCase.retired.is_(False),
                PackCase.created_at >= utcnow() - REMEMBER,
            )
            .order_by(PackCase.created_at.desc())
            .limit(300)
        )
    ).scalars()
    found: dict[str, Violation] = {}
    for case in cases:
        when = f"{case.created_at:%d %b}".lstrip("0")
        if case.after:
            for key, right in case.after.items():
                wrong = case.before.get(key)
                if key in found or not _plain(wrong) or payload.get(key) != wrong or right == wrong:
                    continue
                if not await _accepted_since(session, case, key, wrong):
                    to = f" to {str(right)[:60]!r}" if _plain(right) else ""
                    said = f"On {when} you changed {key.replace('_', ' ')} from {str(wrong)[:60]!r}{to}."
                    found[key] = Violation("corrected_before", said, hard=False)
        elif case.source == "rejected" and "" not in found and case.before == payload:
            same = subject is not None and (case.subject_type, case.subject_id) == subject
            if same or subject is None:
                why = f": {case.note}" if case.note else ""
                found[""] = Violation("rejected_before", f"You said no to exactly this on {when}{why}.", hard=False)
    return tuple(found.values())[:3]


async def retire(session: AsyncSession, case_id: uuid.UUID) -> None:
    case = await session.get(PackCase, case_id, with_for_update=True)
    if case is None:
        raise NotFound("That correction is not here any more")
    case.retired = True


def view(case: PackCase) -> dict[str, Any]:
    return {
        "id": str(case.id),
        "pack": case.pack,
        "action_type": case.action_type,
        "source": case.source,
        "decision_id": str(case.decision_id),
        "proposed": case.before,
        "should_have_been": case.after,
        "reason_code": case.reason_code,
        "note": case.note,
        "at": case.created_at.isoformat(),
        "retired": case.retired,
    }
