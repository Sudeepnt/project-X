"""Asking Project X for help: the business's side, and the desk where our people answer.

The desk's support page has two halves. What our clients ask us is written to us, so its words are shown to the people
who look after that client. What a client's own customers ask is the client's: kinds, counts and times only, and a
question's words only once somebody has taken it (spine/bench).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import AuthDep, BusinessDep, ServicesDep
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.bench import clients
from projectx.spine.bench.models import BenchQueueItem, Operator
from projectx.spine.identity.models import User
from projectx.spine.ledger.service import Actor
from projectx.spine.support import service as support
from projectx.spine.support.models import SupportRequest
from projectx.spine.tenancy.models import Business
from projectx.spine.tenancy.service import role_at_least

router = APIRouter(prefix="/api/v1/b/{business_id}/ask-us", tags=["help from Project X"])
desk_router = APIRouter(prefix="/api/v1/bench/support", tags=["human help: Project X operators"])

Kind = Literal["problem", "how", "bill", "idea", "other"]


# ---------------------------------------------------------------- the business


def _own(ctx: BusinessDep) -> uuid.UUID | None:
    """The owner and admins see every question the business asked us; anyone else their own."""
    return None if role_at_least(ctx.role, "admin") and not ctx.areas else ctx.user.id


@router.get("")
async def my_questions(ctx: BusinessDep, cursor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    n = clamp_limit(limit)
    S = SupportRequest
    stmt = select(S).where(S.business_id == ctx.business_id)
    if (own := _own(ctx)) is not None:
        stmt = stmt.where(S.asked_by == own)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where((S.last_message_at < ts) | ((S.last_message_at == ts) & (S.id < last_id)))
    rows = list(await ctx.session.scalars(stmt.order_by(S.last_message_at.desc(), S.id.desc()).limit(n + 1)))
    more = len(rows) > n
    rows = rows[:n]
    found = await ctx.session.execute(select(User.id, User.name).where(User.id.in_({r.asked_by for r in rows})))
    names: dict[uuid.UUID, str] = {row[0]: row[1] for row in found.all()}
    return {
        "items": [{**support.view(r), "asked_by_name": names.get(r.asked_by, "")} for r in rows],
        "next_cursor": encode_cursor(rows[-1].last_message_at, rows[-1].id) if more else None,
    }


class AskIn(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=support.MAX_TEXT)
    kind: Kind = "other"
    page: str = Field(default="", max_length=300)


async def _whole(ctx: BusinessDep, r: SupportRequest) -> dict[str, Any]:
    return {**support.view(r), "messages": await support.said(ctx.session, r, notes=False)}


@router.post("", status_code=201)
async def ask(body: AskIn, ctx: BusinessDep) -> dict[str, Any]:
    """Free: a question to the people behind Project X. Any member may ask."""
    r = await support.ask(
        ctx.session,
        ctx.business_id,
        ctx.user,
        subject=body.subject,
        text=body.text,
        kind=body.kind,
        page=body.page,
    )
    return await _whole(ctx, r)


@router.get("/{request_id}")
async def one(request_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    r = await support.load(ctx.session, ctx.business_id, request_id, only=_own(ctx))
    seen = await _whole(ctx, r)
    if r.asked_by == ctx.user.id:
        r.seen_at = utcnow()
    return seen


class SayIn(BaseModel):
    text: str = Field(min_length=1, max_length=support.MAX_TEXT)


@router.post("/{request_id}/reply")
async def reply(request_id: uuid.UUID, body: SayIn, ctx: BusinessDep) -> dict[str, Any]:
    r = await support.load(ctx.session, ctx.business_id, request_id, only=_own(ctx))
    await support.write(ctx.session, r, ctx.user, body.text)
    return await _whole(ctx, r)


class SolvedIn(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)


@router.post("/{request_id}/solved")
async def solved(request_id: uuid.UUID, body: SolvedIn, ctx: BusinessDep) -> dict[str, Any]:
    r = await support.load(ctx.session, ctx.business_id, request_id, only=_own(ctx))
    await support.solve(ctx.session, r, Actor.user(ctx.user.id), body.rating)
    return await _whole(ctx, r)


# ---------------------------------------------------------------- the desk

READ_AT_ONCE = 200  # businesses; the answer says how many there are, and the rest are found by name
SHOWN = 100
SOLVED_DAYS = 14


def _minutes(now: datetime, since: datetime | None) -> int | None:
    return int((now - since).total_seconds() // 60) if since else None


async def _customers(session: AsyncSession, now: datetime) -> dict[str, Any]:
    """How a client's own customers are being served, in numbers."""
    from projectx.modules.ops.models import Ticket

    row = (
        await session.execute(
            select(
                func.count().filter(Ticket.status == "open"),
                func.count().filter(Ticket.status == "open", Ticket.sla_due_at < now),
                func.min(Ticket.waiting_since).filter(Ticket.status == "open"),
                func.min(Ticket.sla_due_at).filter(Ticket.status == "open", Ticket.sla_due_at >= now),
                func.count().filter(Ticket.solved_at >= now - timedelta(days=7)),
            )
        )
    ).one()
    return {
        "open": int(row[0]),
        "late": int(row[1]),
        "oldest_minutes": _minutes(now, row[2]),
        "next_due_minutes": int((row[3] - now).total_seconds() // 60) if row[3] else None,
        "solved_week": int(row[4]),
    }


@desk_router.get("")
async def desk(
    auth: AuthDep, services: ServicesDep, search: str = "", show: Literal["open", "solved"] = "open"
) -> dict[str, Any]:
    """Everyone who waits for an answer, across the businesses this person looks after."""
    async with services.db.session() as session:
        found, total = await clients.looked_after(session, auth.user, search=search, limit=READ_AT_ONCE)
        ours = await session.execute(
            select(BenchQueueItem.business_id, func.count())
            .where(
                BenchQueueItem.business_id.in_([b.id for b, _ in found]),
                BenchQueueItem.pack == "ops.support",
                BenchQueueItem.status.in_(("open", "claimed")),
            )
            .group_by(BenchQueueItem.business_id)
        )
        with_us: dict[uuid.UUID, int] = {row[0]: int(row[1]) for row in ours.all()}
    now = utcnow()
    gate = asyncio.Semaphore(8)

    async def read(business: Business, role: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        async with gate, services.db.tenant(business.id) as session:
            S = SupportRequest
            stmt = (
                select(S).where(S.status != "solved").order_by(S.last_message_at.desc())
                if show == "open"
                else select(S)
                .where(S.status == "solved", S.solved_at >= now - timedelta(days=SOLVED_DAYS))
                .order_by(S.solved_at.desc())
            )
            asks = [
                {
                    **support.view(r),
                    "business_id": str(business.id),
                    "business": business.name,
                    "waiting_minutes": _minutes(now, r.waiting_since),
                    "late": r.waiting_since is not None and now - r.waiting_since > support.LATE_AFTER,
                    "mine": r.assignee_id == auth.user.id,
                    "taken": r.assignee_id is not None,
                }
                for r in await session.scalars(stmt.limit(SHOWN))
            ]
            row = {
                "business_id": str(business.id),
                "name": business.name,
                "practice": business.practice_mode,
                "my_role": role,
                "with_us": with_us.get(business.id, 0),
                **await _customers(session, now),
            }
            return asks, row

    read_all = await asyncio.gather(*(read(b, role) for b, role in found))
    asks = [a for some, _ in read_all for a in some]
    # who waits for us first, longest wait first; then what is with them, newest first
    asks.sort(key=lambda a: a["last_message_at"], reverse=True)
    if show == "open":
        asks.sort(key=lambda a: (a["status"] != "open", -(a["waiting_minutes"] or 0)))
    rows = [row for _, row in read_all]
    busy = sorted(
        (r for r in rows if r["open"] or r["with_us"]), key=lambda r: (-r["late"], -(r["oldest_minutes"] or 0))
    )
    return {
        "asks": asks[:SHOWN],
        "customers": busy,
        "totals": {
            "to_answer": sum(1 for a in asks if a["status"] == "open"),
            "late": sum(1 for a in asks if a["late"]),
            "customers_waiting": sum(r["open"] for r in rows),
            "customers_late": sum(r["late"] for r in rows),
            "with_us": sum(with_us.values()),
        },
        "businesses": total,
        "read": len(found),
        "late_after_hours": int(support.LATE_AFTER.total_seconds() // 3600),
    }


async def _name(session: AsyncSession, user: User) -> str:
    """The name clients know them by."""
    found = await session.scalar(select(Operator.display_name).where(Operator.user_id == user.id))
    return found or user.name


async def _open(services: Services, user: User, business_id: uuid.UUID) -> tuple[Business, str]:
    async with services.db.session() as session:
        business = await clients.their_client(session, user, business_id)
        name = await _name(session, user)
        session.expunge(business)
        return business, name


async def _for_us(session: AsyncSession, business: Business, r: SupportRequest, me: User) -> dict[str, Any]:
    await session.flush()
    asker = await session.get(User, r.asked_by)
    holder = await _name(session, u) if r.assignee_id and (u := await session.get(User, r.assignee_id)) else None
    return {
        **support.view(r),
        "business_id": str(business.id),
        "business": business.name,
        "asked_by_name": asker.name if asker else "",
        "waiting_minutes": _minutes(utcnow(), r.waiting_since),
        "mine": r.assignee_id == me.id,
        "taken_by": holder,
        "messages": await support.said(session, r, notes=True),
    }


@desk_router.get("/{business_id}/{request_id}")
async def desk_one(
    business_id: uuid.UUID, request_id: uuid.UUID, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    business, _ = await _open(services, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        return await _for_us(session, business, await support.load(session, business_id, request_id), auth.user)


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=support.MAX_TEXT)
    solved: bool = False


@desk_router.post("/{business_id}/{request_id}/answer")
async def desk_answer(
    business_id: uuid.UUID, request_id: uuid.UUID, body: AnswerIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    business, name = await _open(services, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        r = await support.load(session, business_id, request_id)
        await support.answer(session, services.settings, r, auth.user, name, body.text, solved=body.solved)
        return await _for_us(session, business, r, auth.user)


@desk_router.post("/{business_id}/{request_id}/note")
async def desk_note(
    business_id: uuid.UUID, request_id: uuid.UUID, body: SayIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    """For our own people. The client never sees it."""
    business, name = await _open(services, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        r = await support.load(session, business_id, request_id)
        await support.note(session, r, auth.user, name, body.text)
        return await _for_us(session, business, r, auth.user)


class TakeIn(BaseModel):
    mine: bool = True


@desk_router.post("/{business_id}/{request_id}/take")
async def desk_take(
    business_id: uuid.UUID, request_id: uuid.UUID, body: TakeIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    """I have this one (or: someone else may)."""
    business, _ = await _open(services, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        r = await support.load(session, business_id, request_id)
        r.assignee_id = auth.user.id if body.mine else None
        return await _for_us(session, business, r, auth.user)


@desk_router.post("/{business_id}/{request_id}/solved")
async def desk_solved(
    business_id: uuid.UUID, request_id: uuid.UUID, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    business, _ = await _open(services, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        r = await support.load(session, business_id, request_id)
        await support.solve(session, r, Actor.user(auth.user.id))
        return await _for_us(session, business, r, auth.user)
