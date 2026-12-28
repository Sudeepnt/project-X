"""The whole floor, and one department's board, read from the records (see the package's own words).

A piece of work keeps one key while it moves: the id of the record it is about (a ticket, a bill), else "decision:<id>"
or "job:<id>". A screen follows the key, so a card can be seen moving from one column to the next.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import start_of_day_utc, today_in, utcnow
from projectx.spine.bench.models import HelpItem
from projectx.spine.bench.review import sendable, standing, with_us
from projectx.spine.brain.words import department
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.models import DECISION_KINDS, Decision
from projectx.spine.executives import ROLES, role
from projectx.spine.floor import agents, people
from projectx.spine.jobs.models import Job
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.modules import WorkItem, modules
from projectx.spine.packs.registry import PACKS
from projectx.spine.policy.actions import all_actions, get_action
from projectx.spine.tenancy.areas import OF_ADDRESS
from projectx.spine.tenancy.models import Business

MOMENT = timedelta(seconds=60)  # work is often done in a blink; for a minute after, it still counts as going on
LOOK_BACK = 400  # events read to find what each agent did last
SHOWN = 14  # cards of one column
YOURS_SHOWN = 40  # what waits for the business can be answered from here, so more of it is
OUTSIDE_SHOWN = 6
DONE_SHOWN = 20
DONE = ("executed", "done")
# What each department is for, said until it has a goal of its own.
HERE_FOR = {
    "gtm": "Bring in people who want what you sell, and turn them into customers",
    "finance": "Get paid on time and keep the books right",
    "ops": "Every customer hears back, and the work is delivered when promised",
    "people": "Hire well, and look after the people who work here",
    "legal": "Every promise on paper, and nothing runs out by surprise",
    "compliance": "Nothing is filed late",
    "product": "A website that is always up and keeps getting better",
    "strategy": "Know what is coming before it happens",
    "network": "Find businesses worth working with",
    agents.OWN: "Take the small things off your hands",
}


@dataclass(frozen=True)
class Reader:
    """Who is reading. `names`: they may see titles, which can name a customer: the business, never our people."""

    names: bool = True
    private: bool = True  # may see pay, candidates and reviews
    areas: list[str] | None = None
    own: tuple[ColumnElement[bool], ...] = field(default=())  # the decisions they may see

    def may_see(self, module: str) -> bool:
        return not self.areas or OF_ADDRESS.get(module) in self.areas


@dataclass
class Last:
    at: datetime
    words: str
    now: bool = False  # it is running this moment


def _iso(at: datetime | date | None) -> str | None:
    return at.isoformat() if at else None


def _thing(key: str) -> str:
    """ "ticket:<id>" -> "<id>": the same record may go by two names, never by two ids."""
    _, _, ident = key.partition(":")
    return ident if len(ident) == 36 else key


def departments() -> list[str]:
    """Every department with a head or with agents, in the order they registered. A new one shows by itself."""
    staffed = {p.module for p in PACKS.values()}
    return [m.key for m in modules() if m.key in ROLES or m.key in staffed]


def _event_words() -> dict[str, str]:
    from projectx.spine.twin.browse import words

    return words()["events"]


async def _jobs(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> dict[str, Last]:
    """What is running this moment, and what ran last, per agent."""
    out: dict[str, Last] = {}
    since = now - timedelta(days=1)
    rows = await session.execute(
        select(Job.kind, Job.status, func.max(func.coalesce(Job.finished_at, Job.updated_at)))
        .where(
            Job.business_id == business_id,
            Job.kind.in_(tuple(agents.JOBS)),
            Job.created_at >= since,
            or_(Job.status.in_(("running", "succeeded")), (Job.status == "queued") & (Job.run_at <= now)),
        )
        .group_by(Job.kind, Job.status)
    )
    for kind, status, at in rows.tuples():
        doing = agents.JOBS[kind]
        running = status != "succeeded"
        found = Last(at, doing.now if running else doing.after, running)
        best = out.get(doing.agent)
        if best is None or (found.now, found.at) > (best.now, best.at):
            out[doing.agent] = found
    return out


def finished_work() -> ColumnElement[bool]:
    """An event that tells of something being taken off, held or gone wrong is no finished piece of work."""
    return func.coalesce(LedgerEvent.data["status"].astext, "").not_in(agents.NOT_FINISHED)


async def _done_today(session: AsyncSession, business_id: uuid.UUID, since: datetime) -> dict[str, int]:
    """How many pieces of work each agent finished today. One task that writes down three things is one piece."""
    from projectx.spine.ledger.events import all_event_types

    work = [e.key for e in all_event_types() if agents.of_event(e.key)]
    out: dict[str, int] = defaultdict(int)
    events = await session.execute(
        select(LedgerEvent.type, func.count(func.distinct(func.coalesce(LedgerEvent.correlation_id, LedgerEvent.id))))
        .where(
            LedgerEvent.business_id == business_id,
            LedgerEvent.type.in_(work),
            LedgerEvent.occurred_at >= since,
            LedgerEvent.actor_type == "agent",
            finished_work(),
        )
        .group_by(LedgerEvent.type)
    )
    for kind, n in events.tuples():
        agent = agents.of_event(kind)
        if agent:
            out[agent] += int(n)
    acted = await session.execute(
        select(Decision.action_type, func.count())
        .where(
            Decision.business_id == business_id,
            Decision.executed_at >= since,
            Decision.status.in_(DONE),
            Decision.kind.in_(DECISION_KINDS),
        )
        .group_by(Decision.action_type)
    )
    for action, n in acted.tuples():
        agent = agents.of_action(action)
        if agent:
            out[agent] += int(n)
    return out


async def _lately(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Last]:
    """The last thing each agent wrote down, however long ago (within the last few hundred events)."""
    words = _event_words()
    recent = (
        select(LedgerEvent.type, LedgerEvent.actor_type, LedgerEvent.occurred_at, LedgerEvent.data)
        .where(LedgerEvent.business_id == business_id)
        .order_by(LedgerEvent.seq.desc())
        .limit(LOOK_BACK)
        .subquery()
    )
    rows = await session.execute(
        select(recent.c.type, recent.c.occurred_at, recent.c.data)
        .where(recent.c.actor_type == "agent")
        .distinct(recent.c.type)
        .order_by(recent.c.type, recent.c.occurred_at.desc())
    )
    out: dict[str, Last] = {}
    for kind, at, data in rows.tuples():
        agent = agents.of_event(kind)
        if agent and (agent not in out or out[agent].at < at):
            out[agent] = Last(at, agents.said(kind, data, words))
    return out


async def _waiting(session: AsyncSession, business_id: uuid.UUID, reader: Reader) -> dict[str, dict[str, int]]:
    """Per agent: how many of its cards wait for the business, and how many our people have."""
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"you": 0, "us": 0})
    rows = await session.execute(
        select(
            Decision.action_type,
            func.count().filter(~with_us()),
            func.count().filter(with_us()),
        )
        .where(Decision.business_id == business_id, Decision.status == "pending", *reader.own)
        .group_by(Decision.action_type)
    )
    for action, you, us in rows.tuples():
        agent = agents.of_action(action)
        if agent:
            out[agent]["you"] += int(you)
            out[agent]["us"] += int(us)
    # What our people were asked without a card: a question to answer, an errand of the owner's.
    asked = await session.scalars(
        select(HelpItem).where(
            HelpItem.business_id == business_id,
            HelpItem.handler == "projectx",
            HelpItem.status.in_(people.OPEN),
            HelpItem.decision_id.is_(None),
        )
    )
    for i in asked:
        out[people.agent_of(i)]["us"] += 1
    return out


async def going_on(
    session: AsyncSession, business_id: uuid.UUID, now: datetime, reader: Reader, only: str | None = None
) -> list[WorkItem]:
    """What every department (or one) says it has going on or planned."""
    out: list[WorkItem] = []
    for m in modules():
        if m.at_work is None or (only and m.key != only) or not reader.may_see(m.key):
            continue
        out += await m.at_work(session, business_id, now, reader.private)
    if only in (None, agents.OWN) and not reader.areas:
        out += await _own_work(session, business_id, now)
    return out


async def _own_work(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> list[WorkItem]:
    """What the assistant and its helpers have on: the coming meetings, and the browser when it is at work."""
    from projectx.spine.browser.models import BrowserRun, BrowserScript
    from projectx.spine.calendar.models import CalendarEvent

    out: list[WorkItem] = []
    for e in await session.scalars(
        select(CalendarEvent)
        .where(
            CalendarEvent.business_id == business_id,
            CalendarEvent.status == "scheduled",
            CalendarEvent.ends_at > now,
            CalendarEvent.starts_at < now + timedelta(days=7),
        )
        .order_by(CalendarEvent.starts_at)
        .limit(SHOWN)
    ):
        on = e.starts_at <= now
        out.append(
            WorkItem(
                key=f"calendar_event:{e.id}",
                agent="spine.calendar",
                title=e.title,
                plain="A meeting",
                step="On now" if on else "On the calendar",
                column="working" if on else "next",
                at=e.starts_at,
                when="since" if on else "starts",
            )
        )
    runs = await session.execute(
        select(BrowserRun, BrowserScript.name, func.jsonb_array_length(BrowserScript.steps))
        .join(BrowserScript, BrowserScript.id == BrowserRun.script_id)
        .where(BrowserRun.business_id == business_id, BrowserRun.status == "running")
        .limit(SHOWN)
    )
    for run, name, steps in runs.tuples():
        out.append(
            WorkItem(
                key=f"browser_run:{run.id}",
                agent="spine.browser",
                title=name,
                plain="Work on a website",
                step=f"Step {min(len(run.log) + 1, steps)} of {steps}",
                at=run.started_at,
                done=len(run.log),
                of=steps,
            )
        )
    return out


# ---------------------------------------------------------------- the whole floor


def _plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def _agent_view(
    key: str,
    now: datetime,
    ran: Last | None,
    wrote: Last | None,
    wait: dict[str, int],
    on: list[WorkItem],
    done: int,
    *,
    for_client: bool,
) -> dict[str, Any]:
    busy = [w for w in on if w.column == "working" and not w.waits]
    away = [w for w in on if w.column == "working" and w.waits]
    asks = [w for w in on if w.column == "needs_you"]  # asked of the business on a page of its own, not on a card
    you = wait["you"] + len(asks)
    lately = max((x for x in (ran, wrote) if x), key=lambda x: (x.now, x.at), default=None)
    this_moment = lately is not None and (lately.now or now - lately.at < MOMENT)
    if this_moment and lately is not None:
        state, line, at = "working", lately.words, None if lately.now else lately.at
    elif busy:
        state, line, at = "working", _in_hand(busy, for_client), None
    elif you:
        who = "you" if for_client else "the client"
        state, line, at = "needs_you", f"{_plural(you, 'waits', 'wait')} for {who}", None
    elif wait["us"]:
        state, line, at = "with_us", f"{_plural(wait['us'], 'is', 'are')} with a Project X person", None
    elif away:
        state, line, at = "waiting", _in_hand(away, for_client), None
    elif lately is not None:
        state, line, at = "quiet", lately.words, lately.at
    else:
        state, line, at = "quiet", "Nothing to do yet", None
    return {
        "key": key,
        "title": agents.title(key),
        "state": state,
        "now": this_moment,
        "line": line,
        "at": _iso(at),
        "needs_you": you,
        "with_us": wait["us"],
        "in_hand": len(busy) + len(away),
        "done_today": done,
    }


def _in_hand(on: list[WorkItem], for_client: bool) -> str:
    """The first thing in hand, by name, and how many more there are."""
    first = on[0]
    line = f"{first.title if for_client else first.plain}: {first.step}" if first.step else first.title
    return line if len(on) == 1 else f"{line}, and {len(on) - 1} more"


async def pulse(session: AsyncSession, business_id: uuid.UUID, reader: Reader) -> dict[str, Any]:
    """The few numbers every page shows, and a mark that changes when anything on the floor did, so a screen asks for
    the rest only then. Two short reads."""
    you, us, last = (
        await session.execute(
            select(
                func.count().filter(~with_us()), func.count().filter(with_us()), func.max(Decision.updated_at)
            ).where(Decision.business_id == business_id, Decision.status == "pending", *reader.own)
        )
    ).one()
    seq = await session.scalar(
        select(LedgerEvent.seq).where(LedgerEvent.business_id == business_id).order_by(LedgerEvent.seq.desc()).limit(1)
    )
    running = int(
        await session.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.business_id == business_id, Job.status == "running", Job.kind.in_(tuple(agents.JOBS)))
        )
        or 0
    )
    stamp = int(last.timestamp() * 1000) if last else 0
    return {
        "needs_you": int(you),
        "with_us": int(us),
        "running": running,
        "mark": f"{seq or 0}.{running}.{stamp}.{int(you)}.{int(us)}",
    }


async def _has_a_card(session: AsyncSession, business_id: uuid.UUID, reader: Reader) -> set[str]:
    """The things that are on the board already: as a card to say yes to or being carried out, or with our people."""
    cards = select(Decision.subject_id).where(
        Decision.business_id == business_id, Decision.status.in_(("pending", "approved")), *reader.own
    )
    helped = select(HelpItem.subject_id).where(
        HelpItem.business_id == business_id,
        HelpItem.handler == "projectx",
        HelpItem.status.in_(people.OPEN),
        HelpItem.decision_id.is_(None),
    )
    return {str(i) for i in await session.scalars(cards.union(helped)) if i}


async def _read(
    session: AsyncSession, business: Business, reader: Reader, now: datetime, only: str | None = None
) -> tuple[list[dict[str, Any]], list[WorkItem]]:
    since = start_of_day_utc(today_in(business.timezone), business.timezone)
    ran = await _jobs(session, business.id, now)
    wrote = await _lately(session, business.id)
    done = await _done_today(session, business.id, since)
    wait = await _waiting(session, business.id, reader)
    on = await going_on(session, business.id, now, reader, only)
    asked = await _has_a_card(session, business.id, reader)
    by_agent: dict[str, list[WorkItem]] = defaultdict(list)
    for w in on:
        if _thing(w.key) not in asked:  # its card already says so
            by_agent[w.agent].append(w)
    nothing = {"you": 0, "us": 0}
    out = []
    for key in [*departments(), agents.OWN]:
        if (
            (only and key != only)
            or (key == agents.OWN and reader.areas)
            or not (key == agents.OWN or reader.may_see(key))
        ):
            continue
        staff = agents.in_department(key)
        # The head answers for work no agent of the department has: a decision or an event nobody listed.
        if key != agents.OWN and (key in ran or key in wrote or key in wait or key in by_agent):
            staff = [key, *staff]
        views = [
            _agent_view(
                a,
                now,
                ran.get(a),
                wrote.get(a),
                wait.get(a, nothing),
                by_agent.get(a, []),
                done.get(a, 0),
                for_client=reader.names,
            )
            for a in staff
        ]
        out.append(
            {
                "key": key,
                "name": "Your assistant" if key == agents.OWN else department(key),
                "head": None if key == agents.OWN else role(key),
                "agents": views,
                "working": sum(1 for v in views if v["state"] == "working"),
                "needs_you": sum(v["needs_you"] for v in views),
                "with_us": sum(v["with_us"] for v in views),
                "done_today": sum(v["done_today"] for v in views),
                "now": _live_line(views),
            }
        )
    return out, on


def _live_line(views: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The one line a department says about itself: what runs this moment, else what it has in hand, else the last thing
    it did."""
    rank = {"working": 3, "needs_you": 2, "with_us": 2, "waiting": 1, "quiet": 0}
    said = [v for v in views if v["line"] != "Nothing to do yet"]
    if not said:
        return None
    v = max(said, key=lambda v: (v["now"], rank[v["state"]], v["at"] or "", v["done_today"]))
    return {k: v[k] for k in ("key", "title", "state", "line", "at", "now")}


async def overview(
    session: AsyncSession, business: Business, reader: Reader, now: datetime | None = None
) -> dict[str, Any]:
    """Everybody who works for the business, and what each is on."""
    now = now or utcnow()
    since = start_of_day_utc(today_in(business.timezone), business.timezone)
    found, on = await _read(session, business, reader, now)
    ours = await people.ours(session, business.id, now, since, names=reader.names)
    team = [] if reader.areas or not reader.names else await people.own_team(session, business.id, now, since, on)
    first = (
        (
            await session.execute(
                select(Decision.id, Decision.title)
                .where(Decision.business_id == business.id, Decision.status == "pending", ~with_us(), *reader.own)
                .order_by(Decision.priority, Decision.created_at.desc())
                .limit(1)
            )
        ).first()
        if reader.names
        else None
    )
    own = next((d for d in found if d["key"] == agents.OWN), None)
    rooms = [d for d in found if d["key"] != agents.OWN]
    beat = await pulse(session, business.id, reader)
    return {
        "at": now.isoformat(),
        "mark": beat["mark"],
        "business": {"id": str(business.id), "name": business.name},
        "counts": {
            "departments": len(rooms),
            "agents": sum(len(agents.in_department(d["key"])) for d in found),
            "people": len(team),
            "our_people": len(ours["people"]),
            "working": sum(d["working"] for d in found),
            "needs_you": beat["needs_you"],
            "with_us": sum(d["with_us"] for d in found),
            "done_today": sum(d["done_today"] for d in found),
        },
        "first": {"decision_id": str(first[0]), "title": first[1]} if first else None,
        "assistant": own,
        "departments": rooms,
        "projectx": {
            "people": ours["people"],
            "waiting": ours["waiting"],
            "oldest": _iso(ours["oldest"]),
            "in_hand": sum(p["in_hand"] for p in ours["people"]),
            "done_today": sum(p["done_today"] for p in ours["people"]),
        },
        "team": team,
    }


# ---------------------------------------------------------------- one department's board


def _card(
    key: str,
    title: str,
    agent: str,
    step: str,
    *,
    at: datetime | date | None = None,
    when: str = "since",
    **more: Any,
) -> dict[str, Any]:
    return {
        "key": key,
        "title": title,
        "agent": agent,
        "agent_title": agents.title(agent),
        "step": step,
        "at": _iso(at),
        "when": when,
        "late": False,
        "waits": False,
        "done": None,
        "of": None,
        "person": None,
        "decision_id": None,
        "can_yes": False,
        "can_send": False,
        **more,
    }


def _of_item(w: WorkItem, reader: Reader, names: dict[uuid.UUID, str]) -> dict[str, Any]:
    kind, _, ident = w.key.partition(":")
    person = names.get(w.person_id) if w.person_id else None
    return _card(
        _thing(w.key),
        w.title if reader.names else w.plain,
        w.agent,
        w.step if reader.names or not w.private_step else "",
        at=w.at,
        when=w.when,
        late=w.late,
        waits=w.waits,
        done=w.done,
        of=w.of,
        person={"name": person, "side": "team"} if person and reader.names else None,
        ref={"kind": kind, "id": ident} if len(ident) == 36 else None,
    )


def action_title(action_type: str) -> str:
    action = get_action(action_type)
    return action.title if action else action_type.rsplit(".", maxsplit=1)[-1].replace("_", " ").capitalize()


def _of_decision(
    d: Decision, reader: Reader, step: str, at: datetime | None, taken: set[str], **more: Any
) -> dict[str, Any]:
    about = str(d.subject_id) if d.subject_id else None
    key = about if about and about not in taken else f"decision:{d.id}"
    taken.add(key)
    return _card(
        key,
        d.title if reader.names else action_title(d.action_type),
        agents.of_action(d.action_type) or agents.ASSISTANT,
        step,
        at=at,
        decision_id=str(d.id),
        # One yes for several at once is only for plain cards: nothing to choose, no money going out.
        can_yes=reader.names and decisions.plain(d) and not more.get("with_us"),
        # The other two choices, right on the card: our people may answer it.
        can_send=reader.names and d.status == "pending" and sendable(d) and not more.get("with_us"),
        cost_minor=d.cost_minor if reader.names else None,
        currency=d.currency if reader.names else None,
        **{k: v for k, v in more.items() if k != "with_us"},
    )


def finished(d: Decision) -> str:
    if d.status == "rejected":
        return "Turned down"
    if d.status == "undone":
        return "Done, then undone"
    if d.status == "failed":
        return "Did not work"
    return "Done alone, and told you" if d.kind == "auto" else "Done"


async def _names_of(session: AsyncSession, events: Iterable[LedgerEvent]) -> dict[tuple[str, uuid.UUID], str]:
    """What the business calls each thing the events are about, one question per kind."""
    from projectx.spine.twin import objects
    from projectx.spine.twin.object_view import label

    wanted: dict[str, set[uuid.UUID]] = defaultdict(set)
    for e in events:
        if e.subject_type and e.subject_id:
            wanted[e.subject_type].add(e.subject_id)
    out: dict[tuple[str, uuid.UUID], str] = {}
    for kind, ids in wanted.items():
        t = objects.kind_of(kind)
        if t is None:
            continue
        for path in t.models:
            keys = objects.key_columns(path)
            if len(keys) != 1 or not objects.may_see(objects.table(path).name, "editor"):
                continue
            for row in await session.scalars(select(objects.model(path)).where(keys[0].in_(ids))):
                name = label(t, row)
                if not name.startswith(f"{t.title}, "):  # a thing with no name of its own is told by what happened
                    out[(kind, getattr(row, keys[0].key))] = name
    # A post carries no name of its own: it is one platform's copy of a piece of writing.
    if wanted.get("post"):
        from projectx.modules.gtm.models import ContentItem, Post

        titles = await session.execute(
            select(Post.id, ContentItem.title)
            .join(ContentItem, ContentItem.id == Post.content_id)
            .where(Post.id.in_(wanted["post"]))
        )
        out |= {("post", post_id): title for post_id, title in titles.tuples() if title}
    return out


async def room(
    session: AsyncSession, business: Business, reader: Reader, module: str, now: datetime | None = None
) -> dict[str, Any] | None:
    """One department: its goal, what it learned, who works there, and its board. None when there is no such one, or it
    isn't the reader's to see."""
    if module not in (*departments(), agents.OWN) or not (module == agents.OWN or reader.may_see(module)):
        return None
    if module == agents.OWN and reader.areas:
        return None
    now = now or utcnow()
    since = start_of_day_utc(today_in(business.timezone), business.timezone)
    found, on = await _read(session, business, reader, now, module)
    if not found:
        return None
    head = found[0]
    mine = actions_of(module)
    in_room = (Decision.business_id == business.id, Decision.action_type.in_(mine), *reader.own)
    pending = list(
        await session.scalars(
            select(Decision)
            .where(*in_room, Decision.status == "pending")
            .order_by(Decision.priority, Decision.created_at.desc())
            .limit(200)
        )
    )
    has = await standing(session, business.id, [d.id for d in pending])
    names = await _team_names(session, business.id, on) if reader.names else {}
    taken: set[str] = set()
    columns: dict[str, list[dict[str, Any]]] = {k: [] for k in ("next", "working", "with_us", "needs_you", "done")}
    for d in pending:
        who = has.get(d.id, {})
        if who.get("with") == "projectx":
            columns["with_us"].append(
                _of_decision(
                    d,
                    reader,
                    "Being checked now" if who["in_hand"] else "In line for a Project X person",
                    datetime.fromisoformat(who["since"]) if who.get("since") else d.created_at,
                    taken,
                    person={"name": who["person"], "side": "projectx"} if who.get("person") else None,
                    with_us=True,
                )
            )
        else:
            step = "Something only a person can do" if d.kind == "manual_task" else "Waits for your yes"
            if who.get("with") == "team":
                step = "With someone on your team"
            elif who.get("handed_back"):
                step = "Handed back to you"
            columns["needs_you"].append(
                _of_decision(d, reader, step if reader.names else "Waits for the client", d.created_at, taken)
            )
    # Work without a card that our people have: a question to answer, something the owner asked for.
    help_items = await session.scalars(
        select(HelpItem)
        .where(
            HelpItem.business_id == business.id,
            HelpItem.handler == "projectx",
            HelpItem.status.in_(people.OPEN),
            HelpItem.decision_id.is_(None),
        )
        .order_by(HelpItem.created_at)
        .limit(50)
    )
    ours = await people.ours(session, business.id, now, since, names=reader.names)
    called = {j["key"]: p["name"] for p in ours["people"] for j in p["doing"]}
    for i in help_items:
        j = people.job(i, names=reader.names)
        if j["department"] != module:
            continue
        key = str(i.subject_id) if i.subject_id else j["key"]
        taken.add(key)
        name = called.get(j["key"])
        columns["with_us"].append(
            _card(
                key,
                j["title"],
                j["agent"],
                "Being worked on now" if i.status == "claimed" else "In line for a Project X person",
                at=i.opened_at or i.created_at,
                person={"name": name, "side": "projectx"} if name else None,
                ref={"kind": i.subject_type, "id": str(i.subject_id)} if i.subject_id else None,
            )
        )
    for d in await session.scalars(
        select(Decision)
        .where(*in_room, Decision.status == "approved")
        .order_by(Decision.updated_at.desc())
        .limit(SHOWN)
    ):
        columns["working"].append(_of_decision(d, reader, "Being carried out", d.decided_at or d.updated_at, taken))
    jobs = await session.scalars(
        select(Job)
        .where(
            Job.business_id == business.id,
            Job.kind.in_([k for k, v in agents.JOBS.items() if agents.department_of(v.agent) == module]),
            or_(Job.status == "running", (Job.status == "queued") & (Job.run_at <= now)),
            Job.created_at >= now - timedelta(days=1),
        )
        .order_by(Job.created_at)
        .limit(SHOWN)
    )
    for job in jobs:
        doing = agents.JOBS[job.kind]
        columns["working"].append(
            _card(
                f"job:{job.id}",
                doing.now,
                doing.agent,
                "Right now" if job.status == "running" else "Next in line",
                at=job.created_at,
                live=job.status == "running",
            )
        )
    for w in on:
        if agents.department_of(w.agent) != module or _thing(w.key) in taken:
            continue
        taken.add(_thing(w.key))
        columns[w.column].append(_of_item(w, reader, names))
    # Under way here, then what is under way but waits for someone outside (a customer, a supplier): counted apart, so
    # "2 working" means two.
    busy = [c for c in columns["working"] if not c["waits"]]
    outside = [c for c in columns["working"] if c["waits"]]
    totals = {k: len(v) for k, v in columns.items()} | {"working": len(busy), "outside": len(outside)}
    columns["working"] = [*busy[:SHOWN], *outside[:OUTSIDE_SHOWN]]
    columns["done"] = await _done(session, business, reader, module, mine, in_room, since, taken)
    totals["done"] = head["done_today"]
    here = [p for p in ours["people"] if any(j["department"] == module for j in p["doing"])]
    return {
        "at": now.isoformat(),
        **head,
        "goal": await _goal(session, business, module),
        "learned": await _learned(session, business.id, module, now),
        "columns": columns
        | {k: columns[k][:n] for k, n in (("next", SHOWN), ("with_us", SHOWN), ("needs_you", YOURS_SHOWN))},
        "totals": totals,
        "our_people": [{k: p[k] for k in ("id", "name", "part", "here", "last_here")} for p in here],
    }


def actions_of(module: str) -> list[str]:
    return [a.key for a in all_actions() if agents.department_of(agents.of_action(a.key) or agents.ASSISTANT) == module]


async def _team_names(session: AsyncSession, business_id: uuid.UUID, on: list[WorkItem]) -> dict[uuid.UUID, str]:
    from projectx.spine.identity.models import User
    from projectx.spine.tenancy.models import Membership

    ids = {w.person_id for w in on if w.person_id}
    if not ids:
        return {}
    rows = await session.execute(
        select(User.id, User.name)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.business_id == business_id, User.id.in_(ids))
    )
    return dict(rows.tuples().all())


async def _done(
    session: AsyncSession,
    business: Business,
    reader: Reader,
    module: str,
    mine: list[str],
    in_room: tuple[ColumnElement[bool], ...],
    since: datetime,
    taken: set[str],
) -> list[dict[str, Any]]:
    """What the department finished, newest first: the cards that were carried out, and the work its agents wrote down.
    `earlier` marks what was finished before today, shown so a quiet morning isn't an empty column."""
    from projectx.spine.ledger.events import all_event_types

    week = since - timedelta(days=6)
    out: list[tuple[datetime, dict[str, Any]]] = []
    when = func.coalesce(Decision.executed_at, Decision.decided_at, Decision.updated_at)
    closed = await session.execute(
        select(Decision, when)
        .where(
            *in_room,
            Decision.status.in_((*DONE, "undone", "failed")),
            Decision.kind.in_(DECISION_KINDS),
            when >= week,
        )
        .order_by(when.desc())
        .limit(DONE_SHOWN)
    )
    decided = list(closed.tuples())
    has = await standing(session, business.id, [d.id for d, _ in decided])
    for d, at in decided:
        person = has.get(d.id, {}).get("person")
        out.append(
            (
                at,
                _of_decision(
                    d,
                    reader,
                    finished(d) if reader.names or d.kind != "auto" else "Done alone",
                    at,
                    taken,
                    outcome=d.status,
                    person={"name": person, "side": "projectx"} if person else None,
                ),
            )
        )
    work = [e.key for e in all_event_types() if agents.department_of(agents.of_event(e.key) or "-") == module]
    words = _event_words()
    events = list(
        await session.scalars(
            select(LedgerEvent)
            .where(
                LedgerEvent.business_id == business.id,
                LedgerEvent.type.in_(work),
                LedgerEvent.occurred_at >= week,
                LedgerEvent.actor_type == "agent",
                finished_work(),
            )
            .order_by(LedgerEvent.occurred_at.desc())
            .limit(DONE_SHOWN * 2)
        )
    )
    called = await _names_of(session, events) if reader.names else {}
    # One task that wrote down three things is one card, and so is one thing that was worked on three times.
    shown: set[uuid.UUID | None] = {d.subject_id for d, _ in decided}
    for e in events:
        if (e.correlation_id and e.correlation_id in shown) or (e.subject_id and e.subject_id in shown):
            continue
        shown |= {e.correlation_id, e.subject_id}
        agent = agents.of_event(e.type)
        assert agent is not None
        name = called.get((e.subject_type or "", e.subject_id)) if e.subject_id else None
        said = agents.said(e.type, e.data, words)
        out.append(
            (
                e.occurred_at,
                _card(
                    f"event:{e.id}",
                    name or said,
                    agent,
                    said if name else "Done",
                    at=e.occurred_at,
                    outcome="done",
                    ref={"kind": e.subject_type, "id": str(e.subject_id)} if reader.names and e.subject_id else None,
                ),
            )
        )
    out.sort(key=lambda x: x[0], reverse=True)
    return [{**card, "earlier": at < since} for at, card in out[:DONE_SHOWN]]


async def _goal(session: AsyncSession, business: Business, module: str) -> dict[str, Any]:
    """The goal the owner set for this department; until there is one, what the department is for."""
    from projectx.modules.gtm.models import Goal
    from projectx.modules.strategy.models import Objective

    if module == "gtm":
        goal = await session.scalar(
            select(Goal.title).where(Goal.business_id == business.id, Goal.status == "active").limit(1)
        )
        if goal:
            return {"text": goal, "set": True}
    aims = await session.execute(
        select(Objective.title, Objective.metric)
        .where(Objective.business_id == business.id, Objective.status == "active")
        .order_by(Objective.due_date)
    )
    for title, metric in aims.tuples():
        if metric.split(".")[0] == module:
            return {"text": title, "set": True}
    return {"text": HERE_FOR.get(module, "Do its part of the work well"), "set": False}


async def _learned(session: AsyncSession, business_id: uuid.UUID, module: str, now: datetime) -> list[dict[str, Any]]:
    """The lessons in use in this department, newest first."""
    from projectx.spine.playbooks import PlaybookVersion

    rows = await session.scalars(
        select(PlaybookVersion)
        .where(
            PlaybookVersion.business_id == business_id,
            PlaybookVersion.status == "shipped",
            PlaybookVersion.pack_key.in_(agents.in_department(module)),
        )
        .order_by(PlaybookVersion.shipped_at.desc().nulls_last())
    )
    out: list[dict[str, Any]] = []
    for v in rows:
        fresh = v.shipped_at is not None and now - v.shipped_at < timedelta(days=7)
        out += [
            {"text": str(r["text"]), "agent": v.pack_key, "new": fresh}
            for r in v.rules
            if isinstance(r, dict) and r.get("text")
        ]
    return out[:8]
