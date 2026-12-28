from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import utcnow
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.areas import OF_ADDRESS

# The kind of record a link opens. A caller that knows better says so with `subject`.
_LINKED = {
    "/decisions": "decision",
    "/desk": "desk_request",
    "/goals": "goal",
    "/gtm/contacts": "contact",
    "/gtm/meetings": "calendar_event",
    "/help": "help_item",
    "/inbox?item=": "inbox_item",
    "/incidents": "incident",
    "/network/a2a/inbox": "a2a_task",
    "/network/village/deals": "village_deal",
    "/reminders": "reminder",
    "/strategy/demand": "demand_check",
    "/support": "ticket",
    "/work": "ticket",  # where questions were before Support had a page of its own
}
_ID = re.compile(r"^(.*?)/?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")


def subject_of(link: str | None) -> tuple[str, uuid.UUID] | None:
    found = _ID.match(link or "")
    kind = _LINKED.get(found[1]) if found else None
    return (kind, uuid.UUID(found[2])) if found and kind else None


async def notify(
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    kind: str,
    title: str,
    body: str = "",
    link: str | None = None,
    level: str = "info",
    user_id: uuid.UUID | None = None,
    subject: tuple[str, uuid.UUID] | None = None,
) -> Notification:
    about = subject or subject_of(link)
    note = Notification(
        business_id=business_id,
        user_id=user_id,
        kind=kind,
        level=level,
        title=title[:200],
        body=body,
        link=link,
        subject_kind=about[0] if about else None,
        subject_id=about[1] if about else None,
    )
    session.add(note)
    await session.flush()
    return note


def theirs(user_id: uuid.UUID, areas: list[str] | None = None) -> ColumnElement[bool]:
    """The notices one member sees: their own, and the shared ones about departments they may open."""
    shared: ColumnElement[bool] = Notification.user_id.is_(None)
    if areas:
        prefixes = [p for p, area in OF_ADDRESS.items() if area in areas]
        shared = and_(shared, or_(*(Notification.kind.startswith(f"{p}.", autoescape=True) for p in prefixes)))
    return or_(shared, Notification.user_id == user_id)


async def feed(
    session: AsyncSession,
    business_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    unread_only: bool = False,
    limit: int = 50,
    areas: list[str] | None = None,
) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(Notification.business_id == business_id, theirs(user_id, areas))
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    return list((await session.execute(stmt)).scalars())


async def mark_read(
    session: AsyncSession,
    business_id: uuid.UUID,
    user_id: uuid.UUID,
    ids: list[uuid.UUID] | None = None,
    areas: list[str] | None = None,
) -> int:
    stmt = update(Notification).where(
        Notification.business_id == business_id,
        Notification.read_at.is_(None),
        theirs(user_id, areas),
    )
    if ids:
        stmt = stmt.where(Notification.id.in_(ids))
    result = await session.execute(stmt.values(read_at=utcnow()))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def notification_view(n: Notification) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "kind": n.kind,
        "level": n.level,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "subject": {"kind": n.subject_kind, "id": str(n.subject_id)} if n.subject_kind and n.subject_id else None,
        "created_at": n.created_at.isoformat(),
        "read": n.read_at is not None,
    }
