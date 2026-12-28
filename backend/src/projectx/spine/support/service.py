"""Asking Project X for help, and our people answering. No model, no charge, no approval: two people talking."""

from __future__ import annotations

import html
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.identity.models import User
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.notifications.service import notify
from projectx.spine.support.models import SupportMessage, SupportRequest

if TYPE_CHECKING:
    from projectx.settings import Settings

LATE_AFTER: Final = timedelta(hours=24)  # our own line for a first answer; the desk shows what is past it in red
MAX_TEXT = 10_000


class SupportChanged(EventData):
    request_id: str
    step: str  # asked | wrote | answered | solved | reopened
    kind: str
    status: str


register_event("spine.support.changed", "A request for help from Project X moved a step", SupportChanged)


async def _event(session: AsyncSession, r: SupportRequest, step: str, actor: Actor) -> None:
    await append(
        session,
        business_id=r.business_id,
        type="spine.support.changed",
        actor=actor,
        subject=("support_request", r.id),
        data={"request_id": str(r.id), "step": step, "kind": r.kind, "status": r.status},
    )


async def _say(
    session: AsyncSession, r: SupportRequest, side: str, text: str, user: User | None, name: str = ""
) -> SupportMessage:
    words = text.strip()
    if not words:
        raise ValidationFailed("Write something first")
    message = SupportMessage(
        business_id=r.business_id,
        request_id=r.id,
        side=side,
        user_id=user.id if user else None,
        author_name=(name or (user.name if user else ""))[:120],
        body=words[:MAX_TEXT],
        created_at=utcnow(),
    )
    session.add(message)
    if side != "note":
        r.last_message_at = message.created_at
    await session.flush()
    return message


async def load(
    session: AsyncSession, business_id: uuid.UUID, request_id: uuid.UUID, *, only: uuid.UUID | None = None
) -> SupportRequest:
    """`only`: a member who may see just their own."""
    r = await session.scalar(
        select(SupportRequest)
        .where(SupportRequest.id == request_id, SupportRequest.business_id == business_id)
        .with_for_update()
    )
    if r is None or (only is not None and r.asked_by != only):
        raise NotFound("Not found")
    return r


# ---------------------------------------------------------------- the business


async def ask(
    session: AsyncSession,
    business_id: uuid.UUID,
    user: User,
    *,
    subject: str,
    text: str,
    kind: str = "other",
    page: str = "",
) -> SupportRequest:
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"support-no:{business_id}"))))
    last = await session.scalar(
        select(func.coalesce(func.max(SupportRequest.number), 0)).where(SupportRequest.business_id == business_id)
    )
    now = utcnow()
    r = SupportRequest(
        business_id=business_id,
        number=int(last or 0) + 1,
        asked_by=user.id,
        kind=kind,
        subject=subject.strip()[:200],
        page=page[:300],
        status="open",
        waiting_since=now,
        last_message_at=now,
        seen_at=now,
    )
    session.add(r)
    await session.flush()
    await _say(session, r, "client", text, user)
    await _event(session, r, "asked", Actor.user(user.id))
    return r


async def write(session: AsyncSession, r: SupportRequest, user: User, text: str) -> None:
    """They wrote again: it waits for us again, also when it was solved."""
    await _say(session, r, "client", text, user)
    r.status, r.solved_at = "open", None
    r.waiting_since = r.waiting_since or r.last_message_at
    r.seen_at = r.last_message_at
    await _event(session, r, "wrote", Actor.user(user.id))


async def solve(session: AsyncSession, r: SupportRequest, actor: Actor, rating: int | None = None) -> None:
    if rating is not None:
        r.rating = rating
    if r.status == "solved":
        return
    r.status, r.solved_at, r.waiting_since = "solved", utcnow(), None
    await _event(session, r, "solved", actor)


# ---------------------------------------------------------------- our people


async def answer(
    session: AsyncSession,
    settings: Settings,
    r: SupportRequest,
    user: User,
    name: str,
    text: str,
    *,
    solved: bool = False,
) -> None:
    """Our answer. They see it in the app and by email."""
    message = await _say(session, r, "projectx", text, user, name)
    r.first_answer_at = r.first_answer_at or message.created_at
    r.waiting_since = None
    r.assignee_id = r.assignee_id or user.id
    if r.status != "solved":
        r.status = "waiting"
    await _event(session, r, "answered", Actor.user(user.id))
    if solved:
        await solve(session, r, Actor.user(user.id))
    await notify(
        session,
        r.business_id,
        user_id=r.asked_by,
        kind="projectx.answered",
        title=f"Project X answered: “{r.subject[:150]}”",
        body=message.body[:300],
        link=f"/ask-us/{r.id}",
        subject=("support_request", r.id),
    )
    asker = await session.get(User, r.asked_by)
    if asker is not None and asker.email:
        link = f"{settings.base_url}/b/{r.business_id}/ask-us/{r.id}"
        words = html.escape(message.body).replace("\n", "<br>")
        await queue_email(
            session,
            to=asker.email,
            subject=f"Project X answered: {r.subject}"[:300],
            html=f"<p>{words}</p><p>{html.escape(message.author_name)}, Project X</p>"
            f"<p><a href='{html.escape(link)}'>Read it and write back</a></p>",
            text=f"{message.body}\n\n{message.author_name}, Project X\n\nRead it and write back: {link}",
        )


async def note(session: AsyncSession, r: SupportRequest, user: User, name: str, text: str) -> None:
    await _say(session, r, "note", text, user, name)


# ---------------------------------------------------------------- views


def _iso(at: datetime | None) -> str | None:
    return at.isoformat() if at else None


def view(r: SupportRequest) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "number": r.number,
        "kind": r.kind,
        "subject": r.subject,
        "page": r.page,
        "status": r.status,
        "asked_by": str(r.asked_by),
        "created_at": _iso(r.created_at),
        "last_message_at": _iso(r.last_message_at),
        "first_answer_at": _iso(r.first_answer_at),
        "solved_at": _iso(r.solved_at),
        "rating": r.rating,
        "unread": r.status != "open" and r.last_message_at > (r.seen_at or r.created_at),
    }


async def said(session: AsyncSession, r: SupportRequest, *, notes: bool) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(SupportMessage)
        .where(SupportMessage.request_id == r.id, *(() if notes else (SupportMessage.side != "note",)))
        .order_by(SupportMessage.created_at, SupportMessage.id)
        .limit(500)
    )
    return [
        {"id": str(m.id), "side": m.side, "author_name": m.author_name, "body": m.body, "at": _iso(m.created_at)}
        for m in rows
    ]
