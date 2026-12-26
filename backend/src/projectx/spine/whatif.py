"""Asking the simulation: the one front door.

Every surface that lets someone ask a what-if calls `ask` here and reads the answer with `answer`: the What if page,
the cockpit's box, the employee desk, and later a chat channel or voice. None of them talks to the engine itself, so
who may ask, what is kept, what it may cost and how the words reach a model are decided in one place.

Asking is two steps. `ask` stores the question with a status and queues a job; it answers at once. `answer` returns
the question as it stands: `queued` or `running` while the job works, then `answered` (with the engine's numbers),
`needs_more` (one thing the person has to say), `cannot` (it can't be simulated, with what is missing) or `failed`.

What can be asked is a registry (`modules/strategy/engine/whatifs.py`): each department adds the what-ifs for the
numbers it owns, and they appear here without this file changing.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from projectx.services import Services

AskedAs = Literal["member", "operator", "staff"]


async def ask(
    services: Services,
    business_id: uuid.UUID,
    *,
    text: str = "",
    what: dict[str, Any] | None = None,
    asked_by: uuid.UUID,
    asked_as: AskedAs = "member",
    surface: str = "what_if",
) -> dict[str, Any]:
    """Ask a what-if about a business, in words (`text`) or as exact settings from a button (`what`).

    The caller has already established who is asking: `asked_as` is "member" for someone in the business, and
    "operator" or "staff" for one of our own people, who must first pass `may_ask_from_desk`. `surface` names where
    it was asked (what_if, cockpit, desk, ...). The question is kept whatever becomes of it."""
    from projectx.modules.strategy.engine import questions

    return await questions.ask(
        services, business_id, text=text, what=what, asked_by=asked_by, asked_as=asked_as, surface=surface
    )


async def answer(
    session: AsyncSession, question_id: uuid.UUID, *, user_id: uuid.UUID, role: str | None
) -> dict[str, Any]:
    """The question as it stands, for the person looking. `session` is the business's own; `role` is the member's
    role, or None for one of our own people at the desk (who see only what the desk asked)."""
    from projectx.modules.strategy.engine import questions

    return await questions.read(session, question_id, questions.Viewer(user_id, role))


def can_ask() -> list[dict[str, str]]:
    """What the simulation can be asked today, with a question to try for each."""
    from projectx.modules.strategy.engine import whatifs

    return whatifs.ideas()
