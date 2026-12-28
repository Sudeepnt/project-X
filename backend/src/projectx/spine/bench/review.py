"""Who reviews a waiting card: the business itself, or a Project X person, this once or always.

The client has three choices on every card:
1. review it themselves (nothing goes anywhere unless they say so);
2. send this one to the Project X team, who read it, change it if needed, and say yes or no for them;
3. always send this kind of work (or everything) to the Project X team first, and the ones that wait now too if asked.

A card our people have is not waiting for the business, so everything that counts or nags leaves it out (`with_us`).
It can be taken back at any time, and it comes back by itself when the wallet can't pay for a touch or when our
person hands it over. The rules that protect money stay: a payment over the two-person line still needs a second,
different person, and a card that needs a licensed signature still waits for it.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import ColumnElement, delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict
from projectx.kernel.time import utcnow
from projectx.spine.bench import service as bench
from projectx.spine.bench import wallet
from projectx.spine.bench.models import BenchQueueItem, HelpItem, HelpRule, Operator
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.service import Actor
from projectx.spine.policy.actions import all_actions, get_action

if TYPE_CHECKING:
    from projectx.settings import Settings

AT_ONCE = 200  # the most that go over in one press of "and the ones that wait now"
RECENT = timedelta(days=90)
EVERYTHING = "*"


def with_us() -> ColumnElement[bool]:
    """For any query over decisions: a Project X person has this card, so it isn't waiting for the business."""
    return exists().where(
        HelpItem.business_id == Decision.business_id,
        HelpItem.decision_id == Decision.id,
        HelpItem.handler == "projectx",
        HelpItem.status.in_(bench.OPEN),
    )


def kind_title(scope: str) -> str:
    """A pack or an action type in the words a person would use."""
    from projectx.spine.packs.registry import PACKS

    if scope == EVERYTHING:
        return "Everything"
    if scope in PACKS:
        return PACKS[scope].title
    action = get_action(scope)
    return action.title if action else scope.rsplit(".", maxsplit=1)[-1].replace("_", " ").capitalize()


async def _names(session: AsyncSession, user_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """What a business sees our people called."""
    wanted = {u for u in user_ids if u is not None}
    if not wanted:
        return {}
    rows = await session.execute(select(Operator.user_id, Operator.display_name).where(Operator.user_id.in_(wanted)))
    return dict(rows.tuples().all())


async def standing(
    session: AsyncSession, business_id: uuid.UUID, decision_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """Per card: who has it now, or that a Project X person answered it. Cards nobody else touched are left out."""
    if not decision_ids:
        return {}
    items = (
        await session.scalars(
            select(HelpItem)
            .where(HelpItem.business_id == business_id, HelpItem.decision_id.in_(decision_ids))
            .order_by(HelpItem.created_at)
        )
    ).all()
    names = await _names(session, (i.assignee_id if i.handler == "projectx" else i.finished_by for i in items))
    ours = [i.id for i in items if i.handler == "projectx"]
    rows = await session.execute(
        select(BenchQueueItem.item_id, BenchQueueItem.created_at).where(BenchQueueItem.item_id.in_(ours))
    )
    sent = dict(rows.tuples().all())
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for i in items:
        assert i.decision_id is not None
        if i.status in bench.OPEN:
            since = sent.get(i.id, i.created_at)
            out[i.decision_id] = {
                "with": {"founder": "you", "team": "team"}.get(i.handler, "projectx"),
                "person": names.get(i.assignee_id) if i.handler == "projectx" and i.assignee_id else None,
                "in_hand": i.status == "claimed",
                "since": since.isoformat(),
                "always": i.routed_by == "rule",
                "handed_back": i.returned_reason if i.handler == "founder" else None,
                "answered_by_us": False,
            }
        elif i.finished_as == "projectx":
            out[i.decision_id] = {
                "with": None,
                "person": names.get(i.finished_by) if i.finished_by else None,
                "in_hand": False,
                "since": None,
                "always": i.routed_by == "rule",
                "handed_back": None,
                "answered_by_us": True,
            }
    return out


async def _item(session: AsyncSession, business_id: uuid.UUID, d: Decision, *, lock: bool = False) -> HelpItem | None:
    stmt = (
        select(HelpItem)
        .where(HelpItem.business_id == business_id, HelpItem.decision_id == d.id, HelpItem.status.in_(bench.OPEN))
        .order_by(HelpItem.created_at.desc())
        .limit(1)
    )
    found: HelpItem | None = await session.scalar(stmt.with_for_update() if lock else stmt)
    return found


def _waiting_like(business_id: uuid.UUID, scope: str, but: uuid.UUID | None = None) -> list[ColumnElement[bool]]:
    """The cards of this kind that wait for the business now."""
    where: list[ColumnElement[bool]] = [
        HelpItem.business_id == business_id,
        HelpItem.status == "open",
        HelpItem.handler == "founder",
        HelpItem.kind != "second_approval",
        exists().where(Decision.id == HelpItem.decision_id, Decision.status == "pending"),
    ]
    alone = [a.key for a in all_actions() if a.own_login]
    if alone:
        where.append(func.coalesce(HelpItem.action_type, "").not_in(alone))
    if scope != EVERYTHING:
        where.append((HelpItem.pack == scope) | (HelpItem.pack.is_(None) & (HelpItem.action_type == scope)))
    if but is not None:
        where.append(HelpItem.id != but)
    return where


async def _count(session: AsyncSession, where: list[ColumnElement[bool]]) -> int:
    return int(await session.scalar(select(func.count()).select_from(HelpItem).where(*where)) or 0)


def _sendable(d: Decision) -> bool:
    return bench.DECISION_KIND.get(d.kind) is not None and not bench.theirs_alone(d.action_type)


async def choices(
    session: AsyncSession, settings: Settings, business_id: uuid.UUID, d: Decision, *, whole: bool, admin: bool
) -> dict[str, Any] | None:
    """What the three choices say on one card. None when only the business itself can answer it (what the AI may do
    alone, whether a department goes live). `whole`: this person may open the whole business."""
    if d.status != "pending" or not _sendable(d):
        return None
    item = await _item(session, business_id, d)
    pack = item.pack if item else getattr(get_action(d.action_type), "pack", None)
    scope = pack or d.action_type
    rule = await bench.rule_for(session, business_id, d.action_type, pack)
    money = wallet.view(await wallet.get(session, business_id), settings)
    but = item.id if item else None
    second = item is not None and item.kind == "second_approval"
    return {
        "may_send": whole,
        "may_always": whole and admin and not second,
        "price_minor": money["touch_price_minor"],
        "currency": money["currency"],
        "enough_for": money["touches_left"],
        "can_top_up": money["can_top_up"],
        "scope": scope,
        "kind": kind_title(scope),
        "waiting_like_it": await _count(session, _waiting_like(business_id, scope, but)),
        "waiting_in_all": await _count(session, _waiting_like(business_id, EVERYTHING, but)),
        "rule": {"scope": rule.scope, "kind": kind_title(rule.scope), "to": rule.handler} if rule else None,
    }


@dataclass(frozen=True)
class Sent:
    sent: int
    left: int  # of the same kind, still with the business because the wallet ran out
    scope: str | None  # the standing rule that was set


async def send(
    session: AsyncSession,
    settings: Settings,
    business_id: uuid.UUID,
    d: Decision,
    by: uuid.UUID,
    *,
    to: str,
    always: bool = False,
    everything: bool = False,
    waiting_too: bool = False,
) -> Sent:
    """The client's choice on one card. Sending needs money for this touch: unlike work that arrives by a rule, it
    says so instead of quietly staying."""
    if d.status != "pending":
        raise Conflict(f"This is already {d.status}")
    if to != "me" and not _sendable(d):
        raise Conflict("Only someone in the business can answer this one", code="yours_only")
    item = await _item(session, business_id, d, lock=True)
    if item is None:  # an old card, or one whose work was dropped: it needs a person again
        item = await bench.raise_item(
            session,
            business_id,
            source="decision",
            kind=bench.DECISION_KIND[d.kind],
            title=d.title,
            details=d.summary,
            action_type=d.action_type,
            decision_id=d.id,
            priority=d.priority,
            actor=Actor.user(by),
            send_to="founder",
        )
    handler = "founder" if to == "me" else to
    scope = None
    if always:
        scope = EVERYTHING if everything else bench.scope_for(item)
    moving = handler == "projectx" and item.handler != "projectx"
    if moving and not wallet.can_pay_touch(await wallet.ensure(session, business_id, settings)):
        raise Conflict(
            "There isn't enough in your help balance for this. Add some, or review it yourself.", code="wallet_empty"
        )
    if scope is not None:
        await bench.set_rule(session, business_id, scope, handler, None, by)
        # An older choice about a narrower kind would win over this one, for the very card they pressed it on.
        await session.execute(
            delete(HelpRule).where(
                HelpRule.business_id == business_id,
                HelpRule.scope.in_({d.action_type, item.pack or d.action_type} - {scope}),
            )
        )
    await bench.for_founder(session, business_id, item.id, to, by)
    sent = 1 if handler == "projectx" else 0
    left = 0
    if scope is not None and waiting_too and handler == "projectx":
        where = _waiting_like(business_id, scope, item.id)
        others = (
            await session.scalars(
                select(HelpItem)
                .where(*where)
                .order_by(HelpItem.priority, HelpItem.created_at)
                .limit(AT_ONCE)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for other in others:
            if not wallet.can_pay_touch(await wallet.get(session, business_id)):
                break
            await bench.route(session, other, "projectx", routed_by="rule", actor=Actor.user(by), quiet=True)
            sent += 1
        await session.flush()
        left = await _count(session, where)
    return Sent(sent, left, scope)


async def kinds(session: AsyncSession, business_id: uuid.UUID) -> list[dict[str, Any]]:
    """The kinds of work this business has seen lately, or has a rule for, with who reviews each and what waits: their
    own choices first, then what waits most."""
    rules = {
        r.scope: r for r in (await session.scalars(select(HelpRule).where(HelpRule.business_id == business_id))).all()
    }
    rows = await session.execute(
        select(
            func.coalesce(HelpItem.pack, HelpItem.action_type),
            func.count().filter(
                HelpItem.status == "open",
                HelpItem.handler == "founder",
                exists().where(Decision.id == HelpItem.decision_id, Decision.status == "pending"),
            ),
        )
        .where(
            HelpItem.business_id == business_id,
            HelpItem.decision_id.is_not(None),
            HelpItem.created_at > utcnow() - RECENT,
        )
        .group_by(func.coalesce(HelpItem.pack, HelpItem.action_type))
    )
    waiting = {scope: int(n) for scope, n in rows if scope}
    base = rules.get(EVERYTHING)

    def row(scope: str, n: int) -> dict[str, Any]:
        own = rules.get(scope)
        rule = own or base
        return {
            "scope": scope,
            "title": kind_title(scope),
            "to": rule.handler if rule else "founder",
            "assignee_id": str(rule.assignee_id) if rule and rule.assignee_id else None,
            "own_rule": own is not None,
            "waiting": n,
        }

    each = [row(s, waiting.get(s, 0)) for s in (set(waiting) | set(rules)) - {EVERYTHING}]
    return [
        row(EVERYTHING, sum(waiting.values())),
        *sorted(each, key=lambda k: (not k["own_rule"], -k["waiting"], k["title"])),
    ]


__all__ = ["choices", "kind_title", "kinds", "send", "standing", "with_us"]
