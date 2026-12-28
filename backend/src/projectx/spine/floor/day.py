"""The day as a timeline: what each department, each agent and each person did, is doing and has planned, by the hour.

Read from the same records as the boards. A piece of work with a beginning and an end keeps both; one that is only
written down when it is finished is a moment. Moments close together are one block, so a busy hour is one thing to read.
What is planned is only what a record says is planned: a meeting, a post with its hour, the assistant's next look.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import start_of_day_utc, today_in, utcnow
from projectx.spine.bench.models import HelpItem, Operator
from projectx.spine.bench.review import with_us
from projectx.spine.brain.words import department
from projectx.spine.decisions.models import DECISION_KINDS, Decision
from projectx.spine.floor import agents, board, people
from projectx.spine.jobs.models import Job
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.tenancy.models import Business

State = Literal["done", "now", "planned", "asked", "late"]
NEAR = timedelta(minutes=30)  # finished this close together: one block
READ = 3000  # records of one kind read for a day; far more than a small business makes
ITEMS = 8  # named in a block; the rest is a number
PEOPLE = 8
MEETINGS = "meetings"


@dataclass
class Bit:
    """One thing on a line, before what is close together is put into one block."""

    lane: str
    state: State
    start: datetime
    end: datetime
    title: str
    agent: str | None = None
    note: str = ""
    routine: bool = False  # a regular check or a step of the work, told only where nothing else was written down
    decision_id: str | None = None
    ref: dict[str, str] | None = None
    event: LedgerEvent | None = None


@dataclass
class Lane:
    key: str
    name: str
    kind: Literal["meetings", "agent", "department", "projectx", "team", "us"]
    extra: dict[str, Any] = field(default_factory=dict)


def blocks(bits: Iterable[Bit], *, by_agent: bool) -> list[dict[str, Any]]:
    """The bits of one line as blocks: what was done close together is one, everything else stands by itself.
    `by_agent`: the line is a department's, so a block says which agents."""
    out: list[dict[str, Any]] = []
    ordered = sorted(bits, key=lambda b: (b.start, b.end))
    for state in ("done", "now", "asked", "late", "planned"):
        group: list[Bit] = []
        for b in [b for b in ordered if b.state == state]:
            if group and not _together(group, b, apart=state == "planned" or b.lane == MEETINGS):
                out.append(_block(group, by_agent))
                group = []
            group.append(b)
        if group:
            out.append(_block(group, by_agent))
    out.sort(key=lambda b: (b["start"], b["end"]))
    return out


def _together(group: list[Bit], b: Bit, *, apart: bool) -> bool:
    """Whether a bit belongs to the block before it. A meeting and what is planned keep their own hour (`apart`): they
    are told together only when they fall on the same minutes."""
    last = max(g.end for g in group)
    if apart:
        return b.start < last or b.start == group[-1].start
    return b.start <= last + NEAR


def _block(group: list[Bit], by_agent: bool) -> dict[str, Any]:
    told = [b for b in group if not b.routine] or group
    who = list(dict.fromkeys(b.agent for b in told if b.agent))
    n = len(told)
    # What was done last speaks for the block, and what comes first for what is planned.
    told = told if group[0].state == "planned" else told[::-1]
    first = told[0]
    same = len({b.title for b in told}) == 1
    title = f"{first.title}, {n} times" if same and n > 1 else first.title
    # Who did it, unless the line says it already.
    who_did = agents.title(who[0]) if by_agent and who and who != [agents.ASSISTANT] else ""
    note = ", ".join(w for w in (who_did or (first.note if n == 1 else ""), "" if same else f"and {n - 1} more") if w)
    return {
        "key": f"{first.lane}:{first.state}:{group[0].start.isoformat()}",
        "state": first.state,
        "start": min(b.start for b in group).isoformat(),
        "end": max(b.end for b in group).isoformat(),
        "title": title,
        "note": note,
        "n": n,
        "agents": [{"key": a, "title": agents.title(a)} for a in who[:4]],
        "items": told[:ITEMS],  # turned into words once the names are known
    }


def item(b: Bit) -> dict[str, Any]:
    return {
        "at": b.start.isoformat(),
        "title": b.title,
        "note": b.note,
        "agent": b.agent,
        "agent_title": agents.title(b.agent) if b.agent else None,
        "decision_id": b.decision_id,
        "ref": b.ref,
    }


def line(lane: Lane, bits: list[Bit]) -> dict[str, Any]:
    return {
        "key": lane.key,
        "name": lane.name,
        "kind": lane.kind,
        **lane.extra,
        "blocks": blocks(bits, by_agent=lane.kind == "department"),
    }


async def _agents_work(
    session: AsyncSession, business: Business, reader: board.Reader, now: datetime, since: datetime, until: datetime
) -> list[Bit]:
    """Everything the agents did today, have in hand this moment, asked for, or have planned for later today."""
    from projectx.spine.ledger.events import all_event_types

    out: list[Bit] = []
    here = Decision.business_id == business.id
    when = func.coalesce(Decision.executed_at, Decision.decided_at)
    carried_out = await session.execute(
        select(Decision, when)
        .where(
            here,
            *reader.own,
            Decision.status.in_(board.DONE),
            Decision.kind.in_(DECISION_KINDS),
            when >= since,
        )
        .order_by(when.desc())
        .limit(READ)
    )
    acted: set[uuid.UUID] = set()
    for d, at in carried_out.tuples():
        agent = agents.of_action(d.action_type)
        if agent:
            acted |= {d.id} | ({d.subject_id} if d.subject_id else set())
            out.append(_of_decision(d, agent, "done", at, reader))
    for d in await session.scalars(
        select(Decision)
        .where(here, *reader.own, Decision.status == "pending", ~with_us(), Decision.created_at >= since)
        .order_by(Decision.created_at.desc())
        .limit(READ)
    ):
        out.append(_of_decision(d, agents.of_action(d.action_type) or agents.ASSISTANT, "asked", d.created_at, reader))
    work = [e.key for e in all_event_types() if agents.of_event(e.key)]
    words = board._event_words()
    told: set[uuid.UUID] = set()
    for e in await session.scalars(
        select(LedgerEvent)
        .where(
            LedgerEvent.business_id == business.id,
            LedgerEvent.type.in_(work),
            LedgerEvent.occurred_at >= since,
            LedgerEvent.actor_type == "agent",
            board.finished_work(),
        )
        .order_by(LedgerEvent.occurred_at.desc())
        .limit(READ)
    ):
        # One task that writes down three things is one piece of work, and so is a card and what it did.
        if e.correlation_id and e.correlation_id in told | acted:
            continue
        if e.correlation_id:
            told.add(e.correlation_id)
        agent = agents.of_event(e.type)
        assert agent is not None
        out.append(
            Bit(agent, "done", e.occurred_at, e.occurred_at, agents.said(e.type, e.data, words), agent=agent, event=e)
        )
    began = func.greatest(Job.run_at, Job.created_at)
    ran = await session.execute(
        select(Job.id, Job.kind, Job.status, began, Job.finished_at)
        .where(
            Job.business_id == business.id,
            Job.kind.in_(tuple(agents.JOBS)),
            or_(
                and_(Job.status == "succeeded", Job.finished_at >= since),
                Job.status == "running",
                and_(Job.status == "queued", Job.run_at < until),
            ),
        )
        .order_by(began.desc())
        .limit(READ)
    )
    same: set[tuple[str, datetime]] = set()
    for _, kind, status, at, finished in ran.tuples():
        doing = agents.JOBS[kind]
        if status == "queued" and at > now:
            out.append(Bit(doing.agent, "planned", at, at, doing.now, agent=doing.agent))
        elif status == "succeeded":
            end = finished or at
            # A job that waited its turn began when it was picked up, which nobody wrote down: it is a moment then.
            start = at if timedelta(0) <= end - at < timedelta(hours=1) else end
            # The same look for four people at the same minute is one look.
            if (kind, end.replace(second=0, microsecond=0)) in same:
                continue
            same.add((kind, end.replace(second=0, microsecond=0)))
            out.append(Bit(doing.agent, "done", max(start, since), end, doing.after, agent=doing.agent, routine=True))
        else:
            out.append(Bit(doing.agent, "now", max(min(at, now), since), now, doing.now, agent=doing.agent))
    for w in await board.going_on(session, business.id, now, reader):
        on_the_clock = isinstance(w.at, datetime) and w.column == "next" and w.key.partition(":")[0] != "calendar_event"
        if on_the_clock and isinstance(w.at, datetime) and now < w.at < until:
            step = w.step if reader.names or not w.private_step else ""
            out.append(
                Bit(w.agent, "planned", w.at, w.at, w.title if reader.names else w.plain, agent=w.agent, note=step)
            )
    return out


def _of_decision(d: Decision, agent: str, state: State, at: datetime, reader: board.Reader) -> Bit:
    told = board.finished(d) if state == "done" and reader.names else "Done"
    return Bit(
        agent,
        state,
        at,
        at,
        d.title if reader.names else board.action_title(d.action_type),
        agent=agent,
        note="" if told == "Done" else told,  # the block says that much already
        decision_id=str(d.id) if reader.names else None,
    )


async def _assistant(
    session: AsyncSession, business_id: uuid.UUID, now: datetime, until: datetime, names: bool
) -> list[Bit]:
    """When the assistant means to look at the owner's day next. One look for several people at once is one look."""
    from projectx.spine.context.models import AgentWakeup

    seen: set[tuple[datetime, str]] = set()
    out = []
    for w in await session.scalars(
        select(AgentWakeup)
        .where(
            AgentWakeup.business_id == business_id,
            AgentWakeup.status == "pending",
            AgentWakeup.wake_at > now,
            AgentWakeup.wake_at < until,
        )
        .order_by(AgentWakeup.wake_at)
        .limit(100)
    ):
        why = (w.reason if names else "") or "A look at your day"  # the reason may name who a meeting is with
        if (w.wake_at, why) in seen:
            continue
        seen.add((w.wake_at, why))
        out.append(Bit(agents.ASSISTANT, "planned", w.wake_at, w.wake_at, why, agent=agents.ASSISTANT))
    return out


async def _meetings(
    session: AsyncSession, business_id: uuid.UUID, now: datetime, since: datetime, until: datetime, names: bool
) -> list[Bit]:
    from projectx.spine.calendar.models import CalendarEvent

    out = []
    for e in await session.scalars(
        select(CalendarEvent)
        .where(
            CalendarEvent.business_id == business_id,
            CalendarEvent.status == "scheduled",
            CalendarEvent.ends_at > since,
            CalendarEvent.starts_at < until,
        )
        .order_by(CalendarEvent.starts_at)
        .limit(60)
    ):
        state: State = "done" if e.ends_at <= now else "now" if e.starts_at <= now else "planned"
        out.append(
            Bit(
                MEETINGS,
                state,
                max(e.starts_at, since),
                min(e.ends_at, until),
                e.title if names else "A meeting",
                note=(e.location or "") if names else "",
                ref={"kind": "meeting", "id": str(e.id)} if names else None,
            )
        )
    return out


async def _our_people(
    session: AsyncSession, business_id: uuid.UUID, reader: board.Reader, now: datetime, since: datetime
) -> list[tuple[Lane, list[Bit]]]:
    """A line for each Project X person who did something for this business today, or has something in hand."""
    found = await people.ours(session, business_id, now, since, names=reader.names)
    hidden: set[uuid.UUID] = set()
    items: list[HelpItem] = found["items"]
    if reader.own:
        ids = {i.decision_id for i in items if i.decision_id}
        hidden = ids - set(await session.scalars(select(Decision.id).where(Decision.id.in_(ids), *reader.own)))
    whose = {
        i.id: i.assignee_id if i.status == "claimed" else i.finished_by
        for i in items
        if i.status in ("claimed", "done") and i.decision_id not in hidden
    }
    shown = [uuid.UUID(p["id"]) for p in found["people"]]
    operators = await session.execute(select(Operator.user_id, Operator.id).where(Operator.id.in_(shown)))
    lane_of = {user: str(op) for user, op in operators.tuples()}
    bits: dict[str, list[Bit]] = defaultdict(list)
    for i in items:
        user = whose.get(i.id)
        lane = lane_of.get(user) if user else None
        if lane is None:
            continue
        j = people.job(i, names=reader.names)
        about = {"decision_id": j["decision_id"], "ref": j["subject"]} if reader.names else {}
        if i.status == "claimed":
            start = max(i.opened_at or i.updated_at, since)
            bits[lane].append(Bit(lane, "now", start, now, j["title"], agent=j["agent"], **about))
        elif i.finished_at and i.finished_at >= since:
            # What it took, not how long it lay there: the minutes they had it open.
            start = max(i.finished_at - timedelta(seconds=i.handled_seconds), since)
            said = people.OUTCOME.get(i.outcome or "", "Done")
            bits[lane].append(Bit(lane, "done", start, i.finished_at, j["title"], agent=j["agent"], note=said, **about))
    out = []
    for p in found["people"][:PEOPLE]:
        mine = bits.get(p["id"], [])
        if mine or p["here"]:
            out.append((Lane(p["id"], p["name"], "projectx", {k: p[k] for k in ("here", "last_here", "away")}), mine))
    return out


async def _own_team(
    session: AsyncSession, business_id: uuid.UUID, reader: board.Reader, since: datetime
) -> list[tuple[Lane, list[Bit]]]:
    """The business's own people, by what they answered today."""
    from projectx.spine.identity.models import User
    from projectx.spine.tenancy.models import Membership

    rows = await session.execute(
        select(Decision, User.id, User.name)
        .join(User, User.id == Decision.decided_by)
        .join(Membership, and_(Membership.user_id == User.id, Membership.business_id == business_id))
        .where(Decision.business_id == business_id, Decision.decided_at >= since, *reader.own)
        .order_by(Decision.decided_at.desc())
        .limit(500)
    )
    lanes: dict[uuid.UUID, tuple[Lane, list[Bit]]] = {}
    for d, uid, name in rows.tuples():
        if d.decided_at is None:
            continue
        lane = lanes.setdefault(uid, (Lane(str(uid), name, "team"), []))
        said = "Said no" if d.status == "rejected" else "Said yes"
        agent = agents.of_action(d.action_type)
        lane[1].append(
            Bit(str(uid), "done", d.decided_at, d.decided_at, d.title, agent=agent, note=said, decision_id=str(d.id))
        )
    return list(lanes.values())[:PEOPLE]


async def day(
    session: AsyncSession,
    business: Business,
    reader: board.Reader,
    module: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Today, from midnight to midnight where the business is. Without `module`: a line for the meetings, the
    assistant, every department that has something today, our people and the business's own. With it: a line for each
    of its agents. None when there is no such department, or it isn't the reader's to see."""
    now = now or utcnow()
    today = today_in(business.timezone)
    since = start_of_day_utc(today, business.timezone)
    until = start_of_day_utc(today + timedelta(days=1), business.timezone)
    if module is not None:
        known = module in board.departments() and reader.may_see(module)
        if not (known or (module == agents.OWN and not reader.areas)):
            return None
    work = await _agents_work(session, business, reader, now, since, until)
    if not reader.areas:
        work += await _assistant(session, business.id, now, until, reader.names)
    lanes: list[tuple[Lane, list[Bit]]] = []
    if module is None:
        rooms: dict[str, list[Bit]] = defaultdict(list)
        for b in work:
            rooms[agents.department_of(b.lane)].append(b)
        if not reader.areas:
            met = await _meetings(session, business.id, now, since, until, reader.names)
            if met:
                lanes.append((Lane(MEETINGS, "Meetings", "meetings"), met))
            own = rooms.get(agents.OWN, [])
            lanes.append((Lane(agents.OWN, "Your assistant" if reader.names else "Their assistant", "department"), own))
        for key in board.departments():
            if reader.may_see(key) and rooms.get(key):
                lanes.append((Lane(key, department(key), "department"), rooms[key]))
        lanes += await _our_people(session, business.id, reader, now, since)
        if reader.names:
            lanes += await _own_team(session, business.id, reader, since)
    else:
        rows: dict[str, list[Bit]] = defaultdict(list)
        for b in work:
            if agents.department_of(b.lane) == module:
                rows[b.lane].append(b)
        staff = [module, *agents.in_department(module)] if module != agents.OWN else agents.in_department(module)
        for key in staff:
            if rows.get(key):
                lanes.append((Lane(key, agents.title(key), "agent"), rows[key]))
    view = [line(lane, bits) for lane, bits in lanes]
    await _name(session, reader, view)
    return {
        "at": now.isoformat(),
        "day": today.isoformat(),
        "timezone": business.timezone,
        "from": since.isoformat(),
        "until": until.isoformat(),
        "lanes": view,
    }


async def _name(session: AsyncSession, reader: board.Reader, view: list[dict[str, Any]]) -> None:
    """Turn what each block lists into words, with the names the business gave its things (never for our people)."""
    events = [b.event for lane in view for block in lane["blocks"] for b in block["items"] if b.event is not None]
    called = await board._names_of(session, events) if reader.names and events else {}
    for lane in view:
        for block in lane["blocks"]:
            for b in block["items"]:
                e = b.event
                name = called.get((e.subject_type or "", e.subject_id)) if e is not None and e.subject_id else None
                if e is not None and name:
                    b.note, b.title = b.title, name
                    b.ref = {"kind": e.subject_type or "", "id": str(e.subject_id)}
            if block["n"] == 1 and block["items"][0].title != block["title"]:
                only = block["items"][0]
                block["title"] = only.title
                block["note"] = block["note"] or only.note
            block["items"] = [item(b) for b in block["items"]]


def day_of(timezone: str) -> tuple[date, datetime, datetime]:
    """Today for someone sitting in `timezone`: the date, and when it starts and ends."""
    today = today_in(timezone)
    return today, start_of_day_utc(today, timezone), start_of_day_utc(today + timedelta(days=1), timezone)
