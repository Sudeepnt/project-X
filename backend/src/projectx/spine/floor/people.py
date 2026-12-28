"""The people on the floor: ours at work for a business, and the business's own.

What the business reads about our people: the name they go by, whether they are at their desk, what they have in hand
for this business and since when, and what they finished. Never another business's work.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.spine.bench.models import HelpItem, Operator, OperatorAssignment
from projectx.spine.decisions.models import Decision
from projectx.spine.floor import agents
from projectx.spine.identity.models import User, UserSession
from projectx.spine.modules import WorkItem
from projectx.spine.packs.registry import PACKS
from projectx.spine.tenancy.models import Membership

HERE = timedelta(minutes=10)  # a session is written down every five minutes while someone works
DAYS = 7
SHOWN = 12
OPEN = ("open", "claimed")


async def seen(session: AsyncSession, user_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    """When each person last had the product open."""
    wanted = list(set(user_ids))
    if not wanted:
        return {}
    rows = await session.execute(
        select(UserSession.user_id, func.max(UserSession.last_seen_at))
        .where(UserSession.user_id.in_(wanted), UserSession.revoked_at.is_(None))
        .group_by(UserSession.user_id)
    )
    return dict(rows.tuples().all())


def presence(last: datetime | None, now: datetime) -> dict[str, Any]:
    return {"here": last is not None and now - last < HERE, "last_here": last.isoformat() if last else None}


def agent_of(item: HelpItem) -> str:
    if item.pack and item.pack in PACKS:
        return item.pack
    return agents.of_action(item.action_type) or agents.ASSISTANT if item.action_type else agents.ASSISTANT


def job(item: HelpItem, *, names: bool) -> dict[str, Any]:
    """One piece of work a person of ours has, or had. `names`: whether the reader may see the business's own words."""
    agent = agent_of(item)
    return {
        "key": f"help:{item.id}",
        "title": item.title if names else f"{agents.title(agent)}: {KINDS.get(item.kind, 'something to do')}",
        "kind": item.kind,
        "agent": agent,
        "agent_title": agents.title(agent),
        "department": agents.department_of(agent),
        "decision_id": str(item.decision_id) if item.decision_id else None,
        "subject": {"kind": item.subject_type, "id": str(item.subject_id)}
        if item.subject_type and item.subject_id
        else None,
        "since": (item.opened_at or item.created_at).isoformat(),
        "done_at": item.finished_at.isoformat() if item.finished_at else None,
        "outcome": item.outcome,
        "minutes": round(item.handled_seconds / 60, 1) if item.status == "done" else None,
    }


KINDS = {
    "approve": "to check",
    "choose": "to choose",
    "do": "to do by hand",
    "second_approval": "a second yes",
    "finalise": "to finish",
    "take_over": "to take over",
    "ask": "a request",
    "answer": "a question to answer",
}


async def ours(
    session: AsyncSession, business_id: uuid.UUID, now: datetime, since: datetime, *, names: bool = True
) -> dict[str, Any]:
    """The Project X people at work for this business, what waits for them, and what they finished lately."""
    parts: dict[uuid.UUID, str] = {}
    known: dict[uuid.UUID, Operator] = {}
    for role, op in (
        await session.execute(
            select(OperatorAssignment.role, Operator)
            .join(Operator, Operator.id == OperatorAssignment.operator_id)
            .where(OperatorAssignment.business_id == business_id)
            .order_by(OperatorAssignment.role.desc())
        )
    ).tuples():
        known[op.user_id] = op
        parts.setdefault(op.user_id, role)
    items = (
        await session.scalars(
            select(HelpItem)
            .where(
                HelpItem.business_id == business_id,
                (HelpItem.handler == "projectx") & HelpItem.status.in_(OPEN)
                | (HelpItem.finished_as == "projectx") & (HelpItem.finished_at >= now - timedelta(days=DAYS)),
            )
            .order_by(HelpItem.created_at.desc())
            .limit(500)
        )
    ).all()
    whose = {
        i.assignee_id if i.status == "claimed" else i.finished_by for i in items if i.status in ("claimed", "done")
    }
    missing = [u for u in whose if u is not None and u not in known]
    if missing:
        for op in await session.scalars(select(Operator).where(Operator.user_id.in_(missing))):
            known[op.user_id] = op
    last = await seen(session, known)
    hand: dict[uuid.UUID, list[HelpItem]] = defaultdict(list)
    done: dict[uuid.UUID, list[HelpItem]] = defaultdict(list)
    waiting = []
    for i in items:
        if i.status == "open":
            waiting.append(i)
        elif i.status == "claimed" and i.assignee_id is not None:
            hand[i.assignee_id].append(i)
        elif i.status == "done" and i.finished_by is not None:
            done[i.finished_by].append(i)
    people = []
    for user_id, op in known.items():
        if op.status != "active" and not hand[user_id] and not done[user_id]:
            continue
        finished = sorted(done[user_id], key=lambda i: i.finished_at or now, reverse=True)
        people.append(
            {
                "id": str(op.id),
                "name": op.display_name,
                "part": {"primary": "looks_after", "backup": "stands_in"}.get(parts.get(user_id, ""), "helps"),
                "away": op.status != "active",
                **presence(last.get(user_id), now),
                "doing": [job(i, names=names) for i in hand[user_id][:SHOWN]],
                "in_hand": len(hand[user_id]),
                "done_today": sum(1 for i in finished if i.finished_at and i.finished_at >= since),
                "done_week": len(finished),
                "minutes_week": round(sum(i.handled_seconds for i in finished) / 60),
                "latest": job(finished[0], names=names) if finished else None,
            }
        )
    people.sort(key=lambda p: ({"looks_after": 0, "stands_in": 1}.get(str(p["part"]), 2), str(p["name"])))
    return {
        "people": people,
        "waiting": len(waiting),
        "oldest": min((i.created_at for i in waiting), default=None),
        "items": items,
    }


async def own_team(
    session: AsyncSession, business_id: uuid.UUID, now: datetime, since: datetime, going_on: list[WorkItem]
) -> list[dict[str, Any]]:
    """The business's own people: what each has in hand, and how much they got done today, from the records."""
    members = (
        await session.execute(
            select(User.id, User.name, Membership.role, Membership.areas)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.business_id == business_id, User.is_active.is_(True))
            .order_by(Membership.created_at)
        )
    ).tuples()
    who = {uid: (name, role, areas) for uid, name, role, areas in members}
    hand: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for w in going_on:
        if w.person_id in who and w.person_id is not None:
            hand[w.person_id].append({"key": w.key, "title": w.title, "step": w.step, "department": _dept(w.agent)})
    for i in await session.scalars(
        select(HelpItem)
        .where(HelpItem.business_id == business_id, HelpItem.handler == "team", HelpItem.status.in_(OPEN))
        .order_by(HelpItem.created_at)
        .limit(200)
    ):
        if i.assignee_id in who and i.assignee_id is not None:
            hand[i.assignee_id].append(
                {
                    "key": f"decision:{i.decision_id}" if i.decision_id else f"help:{i.id}",
                    "title": i.title,
                    "step": "Waits for their answer",
                    "department": agents.department_of(agent_of(i)),
                }
            )
    answered = dict(
        (
            await session.execute(
                select(Decision.decided_by, func.count())
                .where(Decision.business_id == business_id, Decision.decided_at >= since)
                .group_by(Decision.decided_by)
            )
        )
        .tuples()
        .all()
    )
    last = await seen(session, who)
    return [
        {
            "id": str(uid),
            "name": name,
            "role": role,
            "areas": areas,
            **presence(last.get(uid), now),
            "doing": hand[uid][:SHOWN],
            "in_hand": len(hand[uid]),
            "answered_today": int(answered.get(uid, 0)),
        }
        for uid, (name, role, areas) in who.items()
    ]


def _dept(agent: str) -> str:
    return agents.department_of(agent)


async def room(
    session: AsyncSession, business_id: uuid.UUID, now: datetime, since: datetime, own: tuple[Any, ...]
) -> dict[str, Any]:
    """What our people do for this business, as a board: in line, in hand, back with the business, done."""
    from projectx.spine.bench.models import HelpRule
    from projectx.spine.bench.review import kind_title

    found = await ours(session, business_id, now, since)
    items: list[HelpItem] = found["items"]
    by_user = {i: p["name"] for p in found["people"] for i in [j["key"] for j in p["doing"]]}
    finished_by = dict(
        (
            await session.execute(
                select(Operator.user_id, Operator.display_name).where(
                    Operator.user_id.in_({i.finished_by for i in items if i.finished_by} or {uuid.UUID(int=0)})
                )
            )
        )
        .tuples()
        .all()
    )
    back = (
        await session.scalars(
            select(HelpItem)
            .where(
                HelpItem.business_id == business_id,
                HelpItem.handler == "founder",
                HelpItem.status == "open",
                HelpItem.returned_reason.is_not(None),
            )
            .order_by(HelpItem.updated_at.desc())
            .limit(SHOWN)
        )
    ).all()
    if own:  # someone let into some departments, or who may not see pay
        ids = {i.decision_id for i in [*items, *back] if i.decision_id}
        rows = await session.scalars(select(Decision.id).where(Decision.id.in_(ids), *own))
        seen_ids = set(rows)
        items = [i for i in items if i.decision_id is None or i.decision_id in seen_ids]
        back = [i for i in back if i.decision_id is None or i.decision_id in seen_ids]

    def card(i: HelpItem, step: str, at: datetime | None, who: str | None, **more: Any) -> dict[str, Any]:
        j = job(i, names=True)
        return {
            **{k: j[k] for k in ("title", "agent", "agent_title", "decision_id")},
            "key": f"decision:{i.decision_id}" if i.decision_id else j["key"],
            "step": step,
            "at": at.isoformat() if at else None,
            "when": "since",
            "late": False,
            "done": None,
            "of": None,
            "person": {"name": who, "side": "projectx"} if who else None,
            "can_yes": False,
            "ref": j["subject"],
            **more,
        }

    done = sorted((i for i in items if i.status == "done"), key=lambda i: i.finished_at or now, reverse=True)
    waiting = [i for i in items if i.status == "open"]
    in_hand = [i for i in items if i.status == "claimed"]
    rules = await session.scalars(
        select(HelpRule.scope).where(HelpRule.business_id == business_id, HelpRule.handler == "projectx")
    )
    columns = {
        "next": [card(i, "In line", i.created_at, None) for i in reversed(waiting)][:SHOWN],
        "working": [card(i, "In their hands now", i.opened_at, by_user.get(f"help:{i.id}")) for i in in_hand][:SHOWN],
        "needs_you": [card(i, i.returned_reason or "", i.updated_at, None) for i in back],
        "done": [
            card(
                i,
                OUTCOME.get(i.outcome or "", "Done"),
                i.finished_at,
                finished_by.get(i.finished_by) if i.finished_by else None,
                minutes=round(i.handled_seconds / 60, 1),
                earlier=i.finished_at is not None and i.finished_at < since,
                outcome="done",
            )
            for i in done[:20]
        ],
    }
    return {
        "at": now.isoformat(),
        "key": "projectx",
        "name": "Project X people",
        "head": None,
        "people": found["people"],
        "always": [kind_title(s) for s in rules],
        "columns": columns,
        "totals": {
            "next": len(waiting),
            "working": len(in_hand),
            "needs_you": len(back),
            "done": sum(1 for i in done if i.finished_at and i.finished_at >= since),
        },
        "week": {
            "done": len(done),
            "minutes": round(sum(i.handled_seconds for i in done) / 60),
        },
    }


OUTCOME = {
    "approved": "Said yes for you",
    "edited": "Changed it, then said yes",
    "rejected": "Said no for you",
    "done": "Done for you",
    "answered": "Answered for you",
}
