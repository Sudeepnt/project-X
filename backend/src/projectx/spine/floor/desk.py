"""The floor as our own people see it: every one of us at work and on what, and every client's departments.

As with the rest of the desk, it shows kinds, counts and times, never a customer's name or a message's words. An
operator sees the businesses they look after and the colleagues they share them with; staff see everyone.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any, cast

from fastapi import APIRouter
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import AuthDep, ServicesDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import is_valid_timezone, utcnow
from projectx.spine.bench import clients
from projectx.spine.bench.models import BenchQueueItem, Operator, OperatorAssignment
from projectx.spine.floor import agents, board, day, people
from projectx.spine.jobs.models import Job
from projectx.spine.packs.registry import PACKS
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/bench/floor", tags=["human help: Project X operators"])

CLIENTS = 100  # read at once; the answer says how many there are
DAY = timedelta(days=1)
WEEK = timedelta(days=7)
HAND = 8


def _what(item: BenchQueueItem) -> tuple[str, str]:
    agent = item.pack if item.pack in PACKS else agents.ASSISTANT
    return agent, f"{agents.title(agent) if item.pack else 'A request'}: {people.KINDS.get(item.kind, 'to do')}"


async def _our_people(
    session: AsyncSession,
    now: datetime,
    mine: uuid.UUID | None,
    business_ids: list[uuid.UUID],
    names: dict[uuid.UUID, str],
) -> list[dict[str, Any]]:
    """`mine`: the operator who asks, who sees themselves and those they share a client with; None: staff, everyone."""
    assigned = list(await session.scalars(select(OperatorAssignment)))
    looks_after: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    first: dict[uuid.UUID, uuid.UUID] = {}
    for a in assigned:
        looks_after[a.operator_id].add(a.business_id)
        if a.role == "primary":
            first[a.business_id] = a.operator_id
    ops = list(await session.scalars(select(Operator).order_by(Operator.display_name)))
    if mine is not None:
        ours = set(business_ids)
        ops = [o for o in ops if o.id == mine or looks_after[o.id] & ours]
    items = list(
        await session.scalars(
            select(BenchQueueItem).where(
                or_(BenchQueueItem.status.in_(("open", "claimed")), BenchQueueItem.closed_at >= now - WEEK)
            )
        )
    )
    last = await people.seen(session, [o.user_id for o in ops])
    out = []
    for o in ops:
        own = [i for i in items if i.operator_id == o.id]
        hand = sorted((i for i in own if i.status == "claimed"), key=lambda i: i.claimed_at or i.created_at)
        done = [i for i in own if i.outcome == "done" and i.closed_at]
        waiting = [i for i in items if i.status == "open" and first.get(i.business_id) == o.id]
        if o.status != "active" and not hand:
            continue
        seconds = [i.handled_seconds for i in done if i.handled_seconds]
        out.append(
            {
                "id": str(o.id),
                "name": o.display_name,
                "me": o.id == mine,
                "away": o.status != "active",
                **people.presence(last.get(o.user_id), now),
                "clients": len(looks_after[o.id]),
                "room_for": o.capacity,
                "waiting": len(waiting),
                "oldest": min((i.created_at for i in waiting), default=now).isoformat() if waiting else None,
                "in_hand": len(hand),
                "doing": [
                    {
                        "key": f"help:{i.item_id}",
                        "title": _what(i)[1],
                        "agent": _what(i)[0],
                        # A client they don't look after themselves is not theirs to know about.
                        "business": names.get(i.business_id, "Another client"),
                        "since": (i.claimed_at or i.created_at).isoformat(),
                        "due": i.due_at.isoformat() if i.due_at else None,
                        "late": i.due_at is not None and i.due_at < now,
                    }
                    for i in hand[:HAND]
                ],
                "done_today": sum(1 for i in done if i.closed_at and i.closed_at >= now - DAY),
                "done_week": len(done),
                "minutes_each": round(sum(seconds) / len(seconds) / 60, 1) if seconds else None,
            }
        )
    out.sort(key=lambda p: (not p["me"], not p["here"], -int(str(p["in_hand"])), str(p["name"])))
    return out


async def _client_rows(
    session: AsyncSession, now: datetime, found: list[tuple[Business, str | None]]
) -> list[dict[str, Any]]:
    ids = [b.id for b, _ in found]
    ran: dict[uuid.UUID, dict[str, Any]] = defaultdict(
        lambda: {"done": 0, "running": 0, "at": None, "line": None, "agent": None}
    )
    rows = await session.execute(
        select(
            Job.business_id,
            Job.kind,
            Job.status,
            func.count(),
            func.max(func.coalesce(Job.finished_at, Job.updated_at)),
        )
        .where(
            Job.business_id.in_(ids),
            Job.kind.in_(tuple(agents.JOBS)),
            Job.created_at >= now - DAY,
            Job.status.in_(("running", "succeeded")),
        )
        .group_by(Job.business_id, Job.kind, Job.status)
    )
    for business_id, kind, status, n, at in rows.tuples():
        if business_id is None:
            continue
        row, doing, running = ran[business_id], agents.JOBS[kind], status == "running"
        row["running" if running else "done"] += int(n)
        if row["at"] is None or running or (at > row["at"] and not row["running"]):
            row |= {"at": at, "line": doing.now if running else doing.after, "agent": doing.agent}
            ran[business_id] = row
    queue: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: {"open": 0, "claimed": 0})
    for business_id, status, n in await session.execute(
        select(BenchQueueItem.business_id, BenchQueueItem.status, func.count())
        .where(BenchQueueItem.business_id.in_(ids), BenchQueueItem.status.in_(("open", "claimed")))
        .group_by(BenchQueueItem.business_id, BenchQueueItem.status)
    ):
        queue[business_id][status] = int(n)
    who = dict(
        (
            await session.execute(
                select(OperatorAssignment.business_id, Operator.display_name)
                .join(Operator, Operator.id == OperatorAssignment.operator_id)
                .where(OperatorAssignment.business_id.in_(ids), OperatorAssignment.role == "primary")
            )
        )
        .tuples()
        .all()
    )
    rows_out = [
        {
            "business_id": str(b.id),
            "name": b.name,
            "practice": b.practice_mode,
            "my_role": role,
            "person": who.get(b.id),
            "waiting": queue[b.id]["open"],
            "in_hand": queue[b.id]["claimed"],
            "running": ran[b.id]["running"],
            "done_day": ran[b.id]["done"],
            "agent": ran[b.id]["agent"],
            "agent_title": agents.title(ran[b.id]["agent"]) if ran[b.id]["agent"] else None,
            "line": agents.theirs(ran[b.id]["line"]),
            "at": ran[b.id]["at"].isoformat() if ran[b.id]["at"] else None,
        }
        for b, role in found
    ]
    # What waits for us comes first, then what is being done, then whose agents were at it last.
    rows_out.sort(key=lambda r: str(r["at"] or ""), reverse=True)
    rows_out.sort(key=lambda r: (-int(str(r["waiting"])), -int(str(r["in_hand"])), -int(str(r["running"]))))
    return rows_out


@router.get("")
async def floor(auth: AuthDep, services: ServicesDep, search: str = "") -> dict[str, Any]:
    """Every one of us, on what and for whom; and every client, with what its agents did in the last day."""
    now = utcnow()
    async with services.db.session() as session:
        found, total = await clients.looked_after(session, auth.user, search=search, limit=CLIENTS)
        me = await session.scalar(select(Operator.id).where(Operator.user_id == auth.user.id))
        ids = [b.id for b, _ in found]
        if auth.user.is_staff:
            names = dict((await session.execute(select(Business.id, Business.name))).tuples().all())
        else:
            names = {b.id: b.name for b, _ in found}
        ours = await _our_people(session, now, None if auth.user.is_staff else me, ids, names)
        rows = await _client_rows(session, now, found)
    if auth.user.is_staff and me is not None:
        for p in ours:
            p["me"] = p["id"] == str(me)
        ours.sort(key=lambda p: not p["me"])
    return {
        "at": now.isoformat(),
        "staff": auth.user.is_staff,
        "people": ours,
        "clients": rows,
        "total": total,
        "counts": {
            "here": sum(1 for p in ours if p["here"]),
            "in_hand": sum(p["in_hand"] for p in ours),
            "waiting": sum(r["waiting"] for r in rows),
            "done_today": sum(p["done_today"] for p in ours),
            "running": sum(r["running"] for r in rows),
        },
    }


@router.get("/day")
async def our_day(auth: AuthDep, services: ServicesDep, tz: str = "UTC") -> dict[str, Any]:
    """Today by the hour for each of us: what we did and for whom, what we have in hand, and what is wanted by when.
    `tz`: where the reader sits, which is what "today" means here."""
    now = utcnow()
    today, since, until = day.day_of(tz)
    async with services.db.session() as session:
        found, _ = await clients.looked_after(session, auth.user, limit=CLIENTS)
        me = await session.scalar(select(Operator.id).where(Operator.user_id == auth.user.id))
        ids = [b.id for b, _ in found]
        if auth.user.is_staff:
            names = dict((await session.execute(select(Business.id, Business.name))).tuples().all())
        else:
            names = {b.id: b.name for b, _ in found}
        ours = await _our_people(session, now, None if auth.user.is_staff else me, ids, names)
        first = dict(
            (
                await session.execute(
                    select(OperatorAssignment.business_id, OperatorAssignment.operator_id).where(
                        OperatorAssignment.role == "primary"
                    )
                )
            )
            .tuples()
            .all()
        )
        items = await session.scalars(
            select(BenchQueueItem).where(
                or_(
                    BenchQueueItem.status == "claimed",
                    BenchQueueItem.closed_at >= since,
                    (BenchQueueItem.status == "open") & (BenchQueueItem.due_at < until),
                )
            )
        )
        bits = _bits(items, first, names, now, since)
    lanes = [
        day.line(
            day.Lane(
                p["id"], p["name"], "us", {k: p[k] for k in ("me", "here", "last_here", "away", "waiting", "in_hand")}
            ),
            bits.get(p["id"], []),
        )
        for p in ours
    ]
    if auth.user.is_staff and bits.get(NOBODY):  # a client nobody looks after
        lanes.append(day.line(day.Lane(NOBODY, "Nobody has it yet", "us"), bits[NOBODY]))
    for lane in lanes:
        for block in lane["blocks"]:
            block["items"] = [day.item(b) for b in block["items"]]
    return {
        "at": now.isoformat(),
        "day": today.isoformat(),
        "timezone": tz if is_valid_timezone(tz) else "UTC",
        "from": since.isoformat(),
        "until": until.isoformat(),
        "lanes": lanes,
    }


NOBODY = "nobody"


def _bits(
    items: Iterable[BenchQueueItem],
    first: dict[uuid.UUID, uuid.UUID],
    names: dict[uuid.UUID, str],
    now: datetime,
    since: datetime,
) -> dict[str, list[day.Bit]]:
    """Each piece of work on the line of whoever did it, has it, or should take it next."""
    out: dict[str, list[day.Bit]] = defaultdict(list)
    for i in items:
        agent, what = _what(i)
        whose = i.operator_id if i.status != "open" else first.get(i.business_id)
        lane = str(whose) if whose else NOBODY
        client = names.get(i.business_id)
        if client is None and lane == NOBODY:
            continue
        bit = day.Bit(lane, "done", now, now, what, agent=agent, note=client or "Another client")
        if i.status == "claimed":
            bit.state, bit.start = "now", max(i.claimed_at or now, since)
        elif i.status == "open" and i.due_at:
            bit.state = "late" if i.due_at <= now else "planned"
            bit.start = bit.end = max(i.due_at, since)
        elif i.closed_at and i.outcome == "done":
            bit.end = i.closed_at
            bit.start = max(i.closed_at - timedelta(seconds=i.handled_seconds or 0), since)
        else:  # taken back by the client, or handed back
            continue
        out[lane].append(bit)
    return out


FROM_OUTSIDE = board.Reader(names=False, private=False)


@router.get("/{business_id}")
async def client(business_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """One client's floor, without a customer's name or a message's words."""
    async with services.db.session() as session:
        business = await clients.their_client(session, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        return cast("dict[str, Any]", agents.theirs(await board.overview(session, business, FROM_OUTSIDE)))


@router.get("/{business_id}/day")
async def client_day(
    business_id: uuid.UUID, auth: AuthDep, services: ServicesDep, module: str | None = None
) -> dict[str, Any]:
    async with services.db.session() as session:
        business = await clients.their_client(session, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        found = await day.day(session, business, FROM_OUTSIDE, module)
    if found is None:
        raise NotFound("No department by that name")
    return cast("dict[str, Any]", agents.theirs(found))


@router.get("/{business_id}/{module}")
async def client_department(
    business_id: uuid.UUID, module: str, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    async with services.db.session() as session:
        business = await clients.their_client(session, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        found = await board.room(session, business, FROM_OUTSIDE, module)
    if found is None:
        raise NotFound("No department by that name")
    return cast("dict[str, Any]", agents.theirs(found))
