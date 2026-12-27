"""The businesses a Project X person looks after, each at a glance.

An operator sees only the businesses they are the named person or the backup for, staff see every active one. Anyone
else is told the business isn't there, as the help queue does.

What it shows is what is needed to help: who is on it, how much work waits and for whom, what was finished lately,
when something last happened, and the days things are due. It holds kinds, counts and dates only. Never a title or a
message (they name customers), never pay, bank balances or a customer's details: those stay with the piece of work an
operator claims (see `service.packet`). The prepaid help wallet's amounts are for staff; an operator is told only
whether it can still pay for work.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Forbidden, NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.spine.bench import wallet
from projectx.spine.bench.models import BenchQueueItem, HelpItem, Operator, OperatorAssignment
from projectx.spine.identity.models import User
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from projectx.services import Services

DONE_DAYS = 7
MAX_DATES = 20  # the soonest dates shown for one business; `dates_total` says how many there are
SHOW = ("all", "waiting", "nobody")
OPEN = ("open", "claimed")


async def _operator(session: AsyncSession, user: User) -> Operator | None:
    op: Operator | None = await session.scalar(
        select(Operator).where(Operator.user_id == user.id, Operator.status == "active")
    )
    return op


async def _people(
    session: AsyncSession, business_ids: list[uuid.UUID], *, for_staff: bool
) -> dict[uuid.UUID, dict[str, dict[str, Any]]]:
    """business -> role -> who. The operator's id is for staff, who choose people by it."""
    rows = await session.execute(
        select(OperatorAssignment.business_id, OperatorAssignment.role, Operator)
        .join(Operator, Operator.id == OperatorAssignment.operator_id)
        .where(OperatorAssignment.business_id.in_(business_ids))
    )
    out: dict[uuid.UUID, dict[str, dict[str, Any]]] = {}
    for business_id, role, op in rows:
        who: dict[str, Any] = {"name": op.display_name, "away": op.status != "active"}
        if for_staff:
            who["operator_id"] = str(op.id)
        out.setdefault(business_id, {})[role] = who
    return out


def _head(b: Business, role: str | None, people: dict[str, dict[str, Any]]) -> dict[str, Any]:
    from projectx.spine.billing.plans import plan_for

    return {
        "business_id": str(b.id),
        "name": b.name,
        "plan": b.plan,
        "plan_name": plan_for(b.plan).name,
        "country": b.country,
        "practice": b.practice_mode,
        "since": b.created_at.isoformat(),
        "my_role": role,
        "primary": people.get("primary"),
        "backup": people.get("backup"),
    }


async def listing(
    session: AsyncSession,
    user: User,
    *,
    search: str = "",
    show: str = "all",
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """The businesses this person looks after, newest first. Read from the queue's numbers, never a business's
    records, so it stays quick with many businesses."""
    if show not in SHOW:
        raise ValidationFailed(f"Show one of: {', '.join(SHOW)}")
    op = await _operator(session, user)
    if op is None and not user.is_staff:
        raise Forbidden("This is for Project X people")
    roles: dict[uuid.UUID, str] = {}
    if op is not None:
        for a in await session.scalars(select(OperatorAssignment).where(OperatorAssignment.operator_id == op.id)):
            roles[a.business_id] = a.role
    q = select(Business).where(Business.status == "active")
    if not user.is_staff:
        q = q.where(Business.id.in_(list(roles)))
    if search.strip():
        q = q.where(Business.name.icontains(search.strip()[:80], autoescape=True))
    if show == "waiting":
        q = q.where(Business.id.in_(select(BenchQueueItem.business_id).where(BenchQueueItem.status == "open")))
    elif show == "nobody":
        q = q.where(
            Business.id.not_in(select(OperatorAssignment.business_id).where(OperatorAssignment.role == "primary"))
        )
    if cursor:
        at, last = decode_cursor(cursor)
        q = q.where(or_(Business.created_at < at, and_(Business.created_at == at, Business.id < last)))
    size = clamp_limit(limit)
    found = list(await session.scalars(q.order_by(Business.created_at.desc(), Business.id.desc()).limit(size + 1)))
    page = found[:size]
    ids = [b.id for b in page]
    people = await _people(session, ids, for_staff=user.is_staff)
    now = utcnow()
    work: dict[uuid.UUID, dict[str, Any]] = {}
    for business_id, status, n, oldest in await session.execute(
        select(BenchQueueItem.business_id, BenchQueueItem.status, func.count(), func.min(BenchQueueItem.created_at))
        .where(BenchQueueItem.business_id.in_(ids), BenchQueueItem.status.in_(OPEN))
        .group_by(BenchQueueItem.business_id, BenchQueueItem.status)
    ):
        row = work.setdefault(business_id, {})
        row["waiting" if status == "open" else "in_hand"] = int(n)
        if status == "open":
            row["oldest_minutes"] = int((now - oldest).total_seconds() // 60)
    done: dict[uuid.UUID, int] = {}
    for business_id, n in await session.execute(
        select(BenchQueueItem.business_id, func.count())
        .where(
            BenchQueueItem.business_id.in_(ids),
            BenchQueueItem.outcome == "done",
            BenchQueueItem.closed_at >= now - timedelta(days=DONE_DAYS),
        )
        .group_by(BenchQueueItem.business_id)
    ):
        done[business_id] = int(n)
    return {
        "items": [
            {
                **_head(b, roles.get(b.id), people.get(b.id, {})),
                "waiting": 0,
                "in_hand": 0,
                "oldest_minutes": None,
                **work.get(b.id, {}),
                "done_lately": done.get(b.id, 0),
            }
            for b in page
        ],
        "done_days": DONE_DAYS,
        "staff": user.is_staff,
        "next_cursor": encode_cursor(page[-1].created_at, page[-1].id) if len(found) > size else None,
    }


async def looked_after(
    session: AsyncSession, user: User, *, search: str = "", limit: int = 200
) -> tuple[list[tuple[Business, str | None]], int]:
    """The active businesses this person may help (staff: every one) with their part in each, and how many there are in
    all. Their own clients come first, then the newest: when there are more than `limit`, the caller has to say so."""
    op = await _operator(session, user)
    if op is None and not user.is_staff:
        raise Forbidden("This is for Project X people")
    q = (
        select(Business, OperatorAssignment.role)
        .outerjoin(
            OperatorAssignment,
            and_(
                OperatorAssignment.business_id == Business.id,
                OperatorAssignment.operator_id == (op.id if op is not None else None),
            ),
        )
        .where(Business.status == "active")
    )
    if not user.is_staff:
        q = q.where(OperatorAssignment.role.is_not(None))
    if search.strip():
        q = q.where(Business.name.icontains(search.strip(), autoescape=True))
    # Someone who is both its person and the backup is there once, as its person.
    once = q.add_columns(
        func.row_number().over(partition_by=Business.id, order_by=OperatorAssignment.role.desc()).label("nth")
    ).subquery()
    total = int(await session.scalar(select(func.count()).select_from(once).where(once.c.nth == 1)) or 0)
    rows = await session.execute(
        select(Business, once.c.role)
        .join(once, once.c.id == Business.id)
        .where(once.c.nth == 1)
        .order_by(once.c.role.is_(None), Business.created_at.desc(), Business.id)
        .limit(limit)
    )
    return [(b, role) for b, role in rows], total


async def their_client(session: AsyncSession, user: User, business_id: uuid.UUID) -> Business:
    """The business, for someone who looks after it. Anyone else is told it isn't there."""
    op = await _operator(session, user)
    business = await session.get(Business, business_id)
    mine = op is not None and await session.scalar(
        select(OperatorAssignment.role)
        .where(OperatorAssignment.operator_id == op.id, OperatorAssignment.business_id == business_id)
        .limit(1)
    )
    if business is None or business.status != "active" or (not mine and not user.is_staff):
        raise NotFound("Business not found")
    return business


async def _due(session: AsyncSession, now: datetime) -> tuple[list[dict[str, Any]], int]:
    """What this business has a day for, soonest first: answers its customers wait for, work it has to hand over, and
    filings. The kind and the day only: titles often name a customer."""
    from projectx.modules.compliance.service import ComplianceItem
    from projectx.modules.ops.models import Project, Task, Ticket

    found: list[tuple[datetime, str]] = []
    replies = select(Ticket.sla_due_at).where(Ticket.status == "open", Ticket.sla_due_at.is_not(None))
    work = select(Project.due_on).where(Project.status == "active", Project.due_on.is_not(None))
    steps = (
        select(Task.due_on)
        .join(Project, Project.id == Task.project_id)
        .where(Project.status == "active", Task.milestone.is_(True), Task.status != "done", Task.due_on.is_not(None))
    )
    filings = select(ComplianceItem.due_date).where(ComplianceItem.status.in_(("due", "missed")))
    total = 0
    for kind, q in (("reply", replies), ("project", work), ("milestone", steps), ("filing", filings)):
        total += int(await session.scalar(select(func.count()).select_from(q.subquery())) or 0)
        column = q.selected_columns[0]
        for day in await session.scalars(q.order_by(column).limit(MAX_DATES)):
            # a day without a time is due when that day ends
            at = day if isinstance(day, datetime) else datetime.combine(day, time.max, tzinfo=UTC)
            found.append((at, kind))
    found.sort()
    return (
        [
            {
                "kind": kind,
                "day": at.date().isoformat(),
                "at": at.isoformat() if kind == "reply" else None,
                "late": at < now,
            }
            for at, kind in found[:MAX_DATES]
        ],
        total,
    )


async def one(services: Services, user: User, business_id: uuid.UUID) -> dict[str, Any]:
    """One business at a glance, for the people who look after it."""
    from projectx.spine.packs.registry import PACKS

    now = utcnow()
    async with services.db.session() as session:
        business = await session.get(Business, business_id)
        op = await _operator(session, user)
        role = None
        if op is not None:
            role = await session.scalar(
                select(OperatorAssignment.role).where(
                    OperatorAssignment.operator_id == op.id, OperatorAssignment.business_id == business_id
                )
            )
        if business is None or business.status != "active" or (role is None and not user.is_staff):
            raise NotFound("Business not found")
        people = (await _people(session, [business_id], for_staff=user.is_staff)).get(business_id, {})
        out = _head(business, role, people)

    def pack_title(key: str | None) -> str | None:
        return PACKS[key].title if key in PACKS else None

    async with services.db.tenant(business_id) as session:
        waiting = (
            await session.execute(
                select(HelpItem.handler, HelpItem.kind, HelpItem.pack, func.count(), func.min(HelpItem.created_at))
                .where(HelpItem.business_id == business_id, HelpItem.status.in_(OPEN))
                .group_by(HelpItem.handler, HelpItem.kind, HelpItem.pack)
                .order_by(func.min(HelpItem.created_at))
            )
        ).all()
        done = (
            await session.execute(
                select(HelpItem.finished_as, HelpItem.kind, HelpItem.pack, func.count())
                .where(
                    HelpItem.business_id == business_id,
                    HelpItem.status == "done",
                    HelpItem.finished_at >= now - timedelta(days=DONE_DAYS),
                )
                .group_by(HelpItem.finished_as, HelpItem.kind, HelpItem.pack)
                .order_by(func.count().desc())
            )
        ).all()
        last = await session.scalar(
            select(LedgerEvent.occurred_at)
            .where(LedgerEvent.business_id == business_id)
            .order_by(LedgerEvent.seq.desc())
            .limit(1)
        )
        dates, dates_total = await _due(session, now)
        purse = await wallet.get(session, business_id)
        entries = await wallet.entries(session, business_id, limit=20) if user.is_staff else []
    seen = wallet.view(purse, services.settings)
    help_wallet: dict[str, Any] = {
        "state": "empty" if not wallet.can_pay_touch(purse) else "low" if seen["low"] else "enough"
    }
    if user.is_staff:
        help_wallet |= {k: seen[k] for k in ("currency", "balance_minor", "held_minor", "available_minor")}
        help_wallet |= {"touch_price_minor": seen["touch_price_minor"], "touches_left": seen["touches_left"]}
        help_wallet["entries"] = [
            {k: e[k] for k in ("id", "kind", "amount_minor", "balance_after", "note", "at")} for e in entries
        ]
    return {
        **out,
        "staff": user.is_staff,
        "done_days": DONE_DAYS,
        "waiting": [
            {
                "for": handler,
                "kind": kind,
                "work": pack_title(pack),
                "count": int(n),
                "oldest_minutes": int((now - oldest).total_seconds() // 60),
            }
            for handler, kind, pack, n, oldest in waiting
        ],
        "done_lately": [
            {"by": by, "kind": kind, "work": pack_title(pack), "count": int(n)} for by, kind, pack, n in done
        ],
        "last_activity_at": last.isoformat() if last else None,
        "dates": dates,
        "dates_total": dates_total,
        "wallet": help_wallet,
    }
