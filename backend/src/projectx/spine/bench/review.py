"""Who reviews a waiting card: the business itself, or a Project X person, this once or always.

The client has three choices on every card:
1. review it themselves (nothing goes anywhere unless they say so);
2. send this one to the Project X team, who read it, change it if needed, and say yes or no for them;
3. always send this kind of work (or everything) to the Project X team first, and the ones that wait now too if asked.

Each is one press, on the thing itself, so every list carries what the three say (`choices_for`), everything that waits
can go in one press (`send_all`), and each of them can be taken back exactly as it was (`take_back`).

A card our people have is not waiting for the business, so everything that counts or nags leaves it out (`with_us`).
It can be taken back at any time, and it comes back by itself when the wallet can't pay for a touch or when our
person hands it over. The rules that protect money stay: a payment over the two-person line still needs a second,
different person, and a card that needs a licensed signature still waits for it.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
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

AT_ONCE = 1000  # the most that go over in one press of "and the ones that wait now"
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
                "when_paid": i.handler == "founder" and i.routed_by in bench.ONCE_PAID,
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
                "when_paid": False,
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


def _waiting_like(business_id: uuid.UUID, scope: str, hidden: Collection[str] = ()) -> list[ColumnElement[bool]]:
    """The cards of this kind that wait for the business now. `hidden`: actions the person asking may not see."""
    where: list[ColumnElement[bool]] = [
        HelpItem.business_id == business_id,
        HelpItem.status == "open",
        HelpItem.handler == "founder",
        HelpItem.kind != "second_approval",
        exists().where(Decision.id == HelpItem.decision_id, Decision.status == "pending"),
    ]
    alone = {a.key for a in all_actions() if bench.theirs_alone(a.key)} | set(hidden)
    if alone:
        where.append(func.coalesce(HelpItem.action_type, "").not_in(alone))
    if scope != EVERYTHING:
        where.append((HelpItem.pack == scope) | (HelpItem.pack.is_(None) & (HelpItem.action_type == scope)))
    return where


async def _count(session: AsyncSession, where: list[ColumnElement[bool]]) -> int:
    return int(await session.scalar(select(func.count()).select_from(HelpItem).where(*where)) or 0)


def sendable(d: Decision) -> bool:
    """Our people may answer it for them. Not what the AI may do alone, and not what is done signed in as them."""
    return bench.DECISION_KIND.get(d.kind) is not None and not bench.theirs_alone(d.action_type)


async def choices_for(
    session: AsyncSession,
    settings: Settings,
    business_id: uuid.UUID,
    cards: Sequence[Decision],
    *,
    whole: bool,
    admin: bool,
) -> dict[uuid.UUID, dict[str, Any]]:
    """What the three choices say on each of these cards, in a few reads however many there are. A card is left out when
    only the business itself can answer it (what the AI may do alone, whether a department goes live).
    `whole`: this person may open the whole business."""
    ours = [d for d in cards if d.status == "pending" and sendable(d)]
    if not ours:
        return {}
    items: dict[uuid.UUID, HelpItem] = {}
    for i in await session.scalars(
        select(HelpItem)
        .where(
            HelpItem.business_id == business_id,
            HelpItem.decision_id.in_([d.id for d in ours]),
            HelpItem.status.in_(bench.OPEN),
        )
        .order_by(HelpItem.created_at)
    ):
        assert i.decision_id is not None
        items[i.decision_id] = i
    rules = {r.scope: r for r in await session.scalars(select(HelpRule).where(HelpRule.business_id == business_id))}
    kind = func.coalesce(HelpItem.pack, HelpItem.action_type)
    rows = await session.execute(
        select(kind, func.count()).where(*_waiting_like(business_id, EVERYTHING)).group_by(kind)
    )
    waiting = {scope: int(n) for scope, n in rows if scope}
    money = _money(await wallet.means(session, business_id), settings)
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for d in ours:
        item = items.get(d.id)
        pack = item.pack if item else getattr(get_action(d.action_type), "pack", None)
        scope = pack or d.action_type
        rule = next((rules[s] for s in (d.action_type, pack, EVERYTHING) if s in rules), None)
        second = item is not None and item.kind == "second_approval"
        itself = item is not None and item.status == "open" and item.handler == "founder" and not second
        out[d.id] = {
            "may_send": whole,
            "may_always": whole and admin and not second,
            **money,
            "scope": scope,
            "kind": kind_title(scope),
            "waiting_like_it": max(0, waiting.get(scope, 0) - itself),
            "waiting_in_all": max(0, sum(waiting.values()) - itself),
            "rule": {"scope": rule.scope, "kind": kind_title(rule.scope), "to": rule.handler} if rule else None,
        }
    return out


def _money(has: wallet.Means, settings: Settings) -> dict[str, Any]:
    money = wallet.view(has, settings)
    return {
        "included": money["included"],
        "price_minor": money["touch_price_minor"],
        "currency": money["currency"],
        "enough_for": money["touches_left"],
        "can_top_up": money["can_top_up"],
    }


async def terms(
    session: AsyncSession,
    settings: Settings,
    business_id: uuid.UUID,
    *,
    whole: bool,
    admin: bool,
    hidden: Collection[str] = (),
) -> dict[str, Any]:
    """What sending costs, whether there is enough for it, and how many could go now: beside every list of cards."""
    has = await wallet.means(session, business_id)
    everything = await session.scalar(
        select(HelpRule.handler).where(HelpRule.business_id == business_id, HelpRule.scope == EVERYTHING)
    )
    return {
        **_money(has, settings),
        "topup_options_minor": wallet.view(has, settings)["topup_options_minor"],
        "may_send": whole,
        "may_always": whole and admin,
        "waiting": await _count(session, _waiting_like(business_id, EVERYTHING, hidden)) if whole else 0,
        "everything": everything or "founder",
    }


@dataclass(frozen=True)
class Sent:
    """What one press did, and how to put it back exactly as it was."""

    cards: list[uuid.UUID] = field(default_factory=list)  # the ones that went over
    left: list[uuid.UUID] = field(default_factory=list)  # the balance ran out: they go as soon as there is money
    scope: str | None = None  # the standing choice that was set
    before: list[dict[str, Any]] = field(default_factory=list)  # the standing choices it took the place of

    @property
    def sent(self) -> int:
        return len(self.cards)

    def view(self) -> dict[str, Any]:
        undo = {"ids": [str(c) for c in (*self.cards, *self.left)], "scope": self.scope, "before": self.before}
        return {
            "sent": self.sent,
            "left": len(self.left),
            "scope": self.scope,
            "kind": kind_title(self.scope) if self.scope else None,
            "undo": undo,
        }


EMPTY = "Your plan's checks for this month are used, and your help balance is empty. Add some, or review it yourself."


async def _stand(
    session: AsyncSession, business_id: uuid.UUID, scope: str, handler: str, by: uuid.UUID, instead_of: set[str]
) -> list[dict[str, Any]]:
    """Set the standing choice for `scope`. Narrower ones that would win over it go; all it replaced is returned."""
    before = await bench.rules_at(session, business_id, instead_of | {scope})
    await session.execute(
        delete(HelpRule).where(HelpRule.business_id == business_id, HelpRule.scope.in_(instead_of - {scope}))
    )
    await bench.set_rule(session, business_id, scope, handler, None, by)
    return before


async def _send_waiting(
    session: AsyncSession,
    business_id: uuid.UUID,
    scope: str,
    by: uuid.UUID,
    *,
    routed_by: str,
    hidden: Collection[str] = (),
) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """The ones of this kind that wait now, the most urgent first: those that went over, and those the balance didn't
    reach, which go as soon as there is money."""
    items = (
        await session.scalars(
            select(HelpItem)
            .where(*_waiting_like(business_id, scope, hidden))
            .order_by(HelpItem.priority, HelpItem.created_at)
            .limit(AT_ONCE)
            .with_for_update(skip_locked=True)
        )
    ).all()
    room = (await wallet.means(session, business_id)).covers
    went: list[uuid.UUID] = []
    left: list[uuid.UUID] = []
    for item in items:
        assert item.decision_id is not None
        if room is None or len(went) < room:
            await bench.route(session, item, "projectx", routed_by=routed_by, actor=Actor.user(by), quiet=True)
            went.append(item.decision_id)
        else:
            item.routed_by = "wallet_empty" if routed_by == "rule" else "when_paid"
            left.append(item.decision_id)
    await session.flush()
    return went, left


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
    when_paid: bool = False,
) -> Sent:
    """The client's choice on one card. Sending needs money for this touch: unlike work that arrives by a rule, it
    says so instead of quietly staying. `when_paid`: they are adding money now, so it goes over once that is in."""
    if d.status != "pending":
        raise Conflict(f"This is already {d.status}")
    if to != "me" and not sendable(d):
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
    paid = not moving or (await wallet.means(session, business_id)).can_pay
    if not paid and not when_paid:
        raise Conflict(EMPTY, code="wallet_empty")
    before: list[dict[str, Any]] = []
    if scope is not None:
        # An older choice about a narrower kind would win over this one, for the very card they pressed it on.
        narrower = {d.action_type, item.pack or d.action_type}
        before = await _stand(session, business_id, scope, handler, by, narrower)
    cards: list[uuid.UUID] = []
    left: list[uuid.UUID] = []
    if paid:
        await bench.for_founder(session, business_id, item.id, to, by)
        cards += [d.id] if moving else []
    else:
        item.routed_by = "when_paid"
        left.append(d.id)
    if scope is not None and waiting_too and handler == "projectx":
        others, stay = await _send_waiting(session, business_id, scope, by, routed_by="rule")
        cards += others
        left = list(dict.fromkeys([*left, *stay]))
    return Sent(cards, left, scope, before)


async def send_all(
    session: AsyncSession,
    settings: Settings,
    business_id: uuid.UUID,
    by: uuid.UUID,
    *,
    always: bool = False,
    when_paid: bool = False,
    hidden: Collection[str] = (),
) -> Sent:
    """Everything that waits, in one press, and with `always` everything from now on. "Always everything" means that:
    the kinds they had kept for themselves go too (what they gave to a colleague stays there)."""
    if not when_paid and not (await wallet.means(session, business_id)).can_pay:
        raise Conflict(EMPTY, code="wallet_empty")
    before: list[dict[str, Any]] = []
    if always:
        kept = await session.scalars(
            select(HelpRule.scope).where(
                HelpRule.business_id == business_id, HelpRule.handler == "founder", HelpRule.scope != EVERYTHING
            )
        )
        before = await _stand(session, business_id, EVERYTHING, "projectx", by, set(kept))
    routed_by = "rule" if always else "founder"
    cards, left = await _send_waiting(session, business_id, EVERYTHING, by, routed_by=routed_by, hidden=hidden)
    return Sent(cards, left, EVERYTHING if always else None, before)


async def take_back(
    session: AsyncSession,
    business_id: uuid.UUID,
    by: uuid.UUID,
    cards: Sequence[uuid.UUID],
    *,
    scope: str | None = None,
    before: Sequence[dict[str, Any]] = (),
) -> int:
    """Undo a press: the cards our people haven't answered come back, and the standing choices are what they were."""
    items = (
        await session.scalars(
            select(HelpItem)
            .where(
                HelpItem.business_id == business_id,
                HelpItem.decision_id.in_(cards),
                HelpItem.status.in_(bench.OPEN),
                (HelpItem.handler == "projectx") | HelpItem.routed_by.in_(bench.ONCE_PAID),
            )
            .with_for_update()
        )
    ).all()
    for item in items:
        await bench.for_founder(session, business_id, item.id, "me", by)
    if scope is not None:
        await session.execute(delete(HelpRule).where(HelpRule.business_id == business_id, HelpRule.scope == scope))
        for old in before:
            await bench.set_rule(session, business_id, old["scope"], old["to"], old.get("assignee_id"), by)
    return len(items)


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


__all__ = [
    "choices_for",
    "kind_title",
    "kinds",
    "send",
    "send_all",
    "sendable",
    "standing",
    "take_back",
    "terms",
    "with_us",
]
