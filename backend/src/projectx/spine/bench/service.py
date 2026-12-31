"""Human help: routing, handling and measuring every place the work needs a person.

Where items come from:
- a decision card that waits for a person (approve, choose, or a draft-only task to do by hand);
- an action that failed after it was approved ("take over");
- an agent that asks for a person to finalise its work (a scanned bill it read, an email it drafted);
- the founder, asking for help with anything.

Who handles one: the founder decides, per item or as a standing rule ("always send this to ..."):
- the founder themselves (the default: nothing goes to another person without the founder's say);
- a named person on their team (an editor or above, because they may approve);
- a Project X operator, paid per touch from the prepaid wallet. With an empty wallet the item comes back to the
  founder, and the founder is told why and when it goes over.

Operators see only what the queue shows (business, pack, kind, waiting time) until they claim an item, and then
only that item and its decision card, never the rest of the business. Every step is in the ledger. A touch is
charged only when an operator finishes it; handing it back, or the founder doing it first, releases the hold.

Minutes: each item records how long its handler worked on it, from opening to finishing (capped, so a tab left
open overnight doesn't count). With the time people spend in the product, that gives the number the business is
run by: human minutes per business per month.
"""

from __future__ import annotations

import statistics
import uuid
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.bench import wallet
from projectx.spine.bench.models import (
    HANDLERS,
    BenchQueueItem,
    HelpItem,
    HelpRule,
    Operator,
    OperatorAssignment,
)
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.models import Notification
from projectx.spine.notifications.service import notify
from projectx.spine.policy.actions import get_action, yes_words
from projectx.spine.tenancy.areas import about_pay
from projectx.spine.tenancy.models import Business, Membership
from projectx.spine.tenancy.service import role_at_least

if TYPE_CHECKING:
    from projectx.services import Services
    from projectx.settings import Settings
    from projectx.spine.decisions.models import Decision

SYSTEM = Actor.system("help")
MINUTES_CAP = 30  # one touch counts at most this long, so a tab left open overnight doesn't inflate the number
LOW_TOUCHES = wallet.LOW_TOUCHES
DUE_SOON = timedelta(hours=1)  # wanted this soon: everyone on the desk sees it, and it goes to the top
DECISION_KIND = {"approval": "approve", "choice": "choose", "manual_task": "do"}
OPEN = ("open", "claimed")
# It stayed with the business only because the balance was empty: sent by a standing choice, or by a press of theirs.
ONCE_PAID = ("wallet_empty", "when_paid")
BY_HAND = ("do", "finalise", "take_over", "ask", "answer")


class HelpChanged(EventData):
    item_id: str
    step: str  # raised | routed | claimed | done | returned | withdrawn | cancelled
    kind: str
    handler: str
    routed_by: str | None = None
    pack: str | None = None
    action_type: str | None = None
    outcome: str | None = None
    handled_seconds: int | None = None
    charge_minor: int | None = None
    included: bool | None = None  # one of the checks the plan includes, so nothing was charged


register_event("spine.help.changed", "A piece of work that needs a person moved a step", HelpChanged)


async def _event(session: AsyncSession, item: HelpItem, step: str, actor: Actor, **extra: Any) -> None:
    await append(
        session,
        business_id=item.business_id,
        type="spine.help.changed",
        actor=actor,
        subject=("help_item", item.id),
        data={
            "item_id": str(item.id),
            "step": step,
            "kind": item.kind,
            "handler": item.handler,
            "routed_by": item.routed_by,
            "pack": item.pack,
            "action_type": item.action_type,
            **extra,
        },
    )


# ---------------------------------------------------------------- rules


def theirs_alone(action_type: str | None) -> bool:
    """Done by hand while signed in as the business, or asked for by our own people: they can't answer it for them."""
    action = get_action(action_type) if action_type else None
    return action is not None and (action.own_login or action.theirs_only)


def scope_for(item: HelpItem) -> str:
    """The narrowest standing rule an "always" on this item creates: its pack, else its action type, else *."""
    return item.pack or item.action_type or "*"


async def rule_for(
    session: AsyncSession, business_id: uuid.UUID, action_type: str | None, pack: str | None
) -> HelpRule | None:
    scopes = [s for s in (action_type, pack, "*") if s]
    rows = {
        r.scope: r
        for r in (
            await session.scalars(
                select(HelpRule).where(HelpRule.business_id == business_id, HelpRule.scope.in_(scopes))
            )
        ).all()
    }
    return next((rows[s] for s in scopes if s in rows), None)


async def rules_at(session: AsyncSession, business_id: uuid.UUID, scopes: Iterable[str]) -> list[dict[str, Any]]:
    """The standing choices for these kinds of work as they are now, to put them back if a press is undone."""
    stmt = select(HelpRule).where(HelpRule.business_id == business_id, HelpRule.scope.in_(set(scopes)))
    return [
        {"scope": r.scope, "to": r.handler, "assignee_id": str(r.assignee_id) if r.assignee_id else None}
        for r in (await session.scalars(stmt)).all()
    ]


async def set_rule(
    session: AsyncSession,
    business_id: uuid.UUID,
    scope: str,
    handler: str,
    assignee_id: uuid.UUID | None,
    by: uuid.UUID,
) -> HelpRule:
    if handler not in HANDLERS:
        raise ValidationFailed("Send it to founder, team or projectx")
    if handler == "team":
        await _require_team_member(session, business_id, assignee_id)
    else:
        assignee_id = None
    await session.execute(
        insert(HelpRule)
        .values(business_id=business_id, scope=scope[:100], handler=handler, assignee_id=assignee_id, set_by=by)
        .on_conflict_do_update(
            index_elements=[HelpRule.business_id, HelpRule.scope],
            set_={"handler": handler, "assignee_id": assignee_id, "set_by": by, "updated_at": func.now()},
        )
    )
    rule = await session.scalar(
        select(HelpRule)
        .where(HelpRule.business_id == business_id, HelpRule.scope == scope[:100])
        .execution_options(populate_existing=True)
    )
    assert rule is not None
    return rule


async def delete_rule(session: AsyncSession, business_id: uuid.UUID, scope: str) -> None:
    rule = await session.scalar(select(HelpRule).where(HelpRule.business_id == business_id, HelpRule.scope == scope))
    if rule is None:
        raise NotFound("No rule for that")
    await session.delete(rule)


async def _require_team_member(session: AsyncSession, business_id: uuid.UUID, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        raise ValidationFailed("Pick the person on your team")
    membership = await session.get(Membership, (user_id, business_id))
    if membership is None or not role_at_least(membership.role, "editor"):
        raise ValidationFailed("That person needs to be on the team as an editor or above to handle work")


# ---------------------------------------------------------------- raising and routing


async def raise_item(
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    source: str,
    kind: str,
    title: str,
    details: str = "",
    action_type: str | None = None,
    pack: str | None = None,
    decision_id: uuid.UUID | None = None,
    priority: int = 50,
    actor: Actor = SYSTEM,
    send_to: str | None = None,
    assignee_id: uuid.UUID | None = None,
    subject: tuple[str, uuid.UUID] | None = None,
    due_at: datetime | None = None,
) -> HelpItem:
    """Record that the work needs a person, and send it to whoever the founder's rules say (the founder by default)."""
    if pack is None and action_type:
        action = get_action(action_type)
        pack = action.pack if action else None
    item = HelpItem(
        business_id=business_id,
        source=source,
        kind=kind,
        title=title[:200],
        details=details,
        pack=pack,
        action_type=action_type,
        decision_id=decision_id,
        subject_type=subject[0] if subject else None,
        subject_id=subject[1] if subject else None,
        due_at=due_at,
        priority=priority,
        handler="founder",
        routed_by="default",
        status="open",
    )
    session.add(item)
    await session.flush()
    await _event(session, item, "raised", actor)
    handler, routed_by = "founder", "default"
    if send_to is not None:
        handler, routed_by = send_to, "founder"
    elif kind != "second_approval":
        rule = await rule_for(session, business_id, action_type, pack)
        action = get_action(action_type) if action_type else None
        ours = rule is not None and rule.handler == "projectx" and theirs_alone(action_type)
        if rule is not None and not ours and not (action is not None and action.theirs_only):
            handler, assignee_id, routed_by = rule.handler, rule.assignee_id, "rule"
    # A decision card already told the founder, and a founder who asked needs no telling; an agent's ask does.
    quiet = handler == "founder" and (decision_id is not None or source == "founder")
    await route(session, item, handler, assignee_id, routed_by=routed_by, actor=actor, quiet=quiet)
    return item


async def route(
    session: AsyncSession,
    item: HelpItem,
    handler: str,
    assignee_id: uuid.UUID | None = None,
    *,
    routed_by: str,
    actor: Actor,
    quiet: bool = False,
) -> HelpItem:
    """Hand the item to a handler. Leaving an operator releases its hold; reaching one sets a touch aside."""
    if handler not in HANDLERS:
        raise ValidationFailed("Send it to founder, team or projectx")
    if item.status not in OPEN:
        raise Conflict(f"This is already {item.status}")
    if handler == "projectx" and theirs_alone(item.action_type):
        raise Conflict("Only your own team can answer this one, so it can't go to the Project X team.")
    if handler == "team":
        await _require_team_member(session, item.business_id, assignee_id)
    else:
        assignee_id = None
    if item.handler == "projectx":
        if handler == "projectx":
            return item  # already with Project X: nothing to move, nothing to hold twice
        await _leave_projectx(session, item, "withdrawn", "Taken back before a Project X person finished it")
    if handler == "projectx":
        if not await wallet.hold(session, item):
            by_rule = routed_by == "rule"
            handler, routed_by = "founder", "wallet_empty" if by_rule else "when_paid"
            if not by_rule or not await _told_today(session, item.business_id, "help.wallet_empty"):
                await notify(
                    session,
                    item.business_id,
                    kind="help.wallet_empty",
                    level="warning",
                    title="Work you send to Project X is staying with you for now"
                    if by_rule
                    else f"“{item.title}” stays with you for now",
                    body=await wallet.why_not(session, item.business_id),
                    link="/help" if by_rule else f"/help/{item.id}",
                )
            quiet = True
        else:
            due_at = await _due(session, item)
            await session.execute(
                insert(BenchQueueItem)
                .values(
                    item_id=item.id,
                    business_id=item.business_id,
                    kind=item.kind,
                    pack=item.pack,
                    priority=item.priority,
                    status="open",
                    due_at=due_at,
                )
                .on_conflict_do_update(
                    index_elements=[BenchQueueItem.item_id],
                    set_={
                        "status": "open",
                        "due_at": due_at,
                        "operator_id": None,
                        "claimed_at": None,
                        "closed_at": None,
                        "outcome": None,
                        "handled_seconds": 0,
                        "created_at": func.now(),
                    },
                )
            )
    item.handler, item.assignee_id, item.routed_by = handler, assignee_id, routed_by
    item.status, item.opened_at = "open", None
    await _event(session, item, "routed", actor)
    if not quiet:
        if handler == "team":
            await notify(
                session,
                item.business_id,
                user_id=assignee_id,
                kind="help.assigned",
                title=f"Over to you: {item.title}",
                body=item.details[:300],
                link=f"/help/{item.id}",
            )
        elif handler == "founder":
            await notify(
                session,
                item.business_id,
                kind="help.needed",
                title=f"Needs a person: {item.title}",
                body=item.details[:300],
                link=f"/help/{item.id}",
            )
    return item


async def _due(session: AsyncSession, item: HelpItem) -> datetime | None:
    if item.decision_id is None:
        return item.due_at
    from projectx.spine.decisions.models import Decision

    due: datetime | None = await session.scalar(
        select(func.coalesce(Decision.wanted_by, Decision.expires_at)).where(Decision.id == item.decision_id)
    )
    return due


async def _told_today(session: AsyncSession, business_id: uuid.UUID, kind: str) -> bool:
    return bool(
        await session.scalar(
            select(Notification.id)
            .where(
                Notification.business_id == business_id,
                Notification.kind == kind,
                Notification.created_at > utcnow() - timedelta(days=1),
            )
            .limit(1)
        )
    )


async def _leave_projectx(session: AsyncSession, item: HelpItem, outcome: str, note: str) -> None:
    """The item leaves the operator queue without an operator finishing it: release the hold."""
    await wallet.give_back(session, item, note)
    await _close_queue(session, item.id, outcome, 0)


async def _close_queue(session: AsyncSession, item_id: uuid.UUID, outcome: str, seconds: int) -> None:
    row = await session.get(BenchQueueItem, item_id, with_for_update=True)
    if row is not None and row.status != "closed":
        row.status, row.outcome, row.closed_at, row.handled_seconds = "closed", outcome, utcnow(), seconds


async def send_once_paid(session: AsyncSession, business_id: uuid.UUID) -> int:
    """There is money again, or the plan's new checks came: what stayed only for want of them goes over now, the most
    urgent first, without another press. What a standing choice would have sent goes only while that choice stands."""
    room = (await wallet.means(session, business_id)).covers
    if room == 0:
        return 0
    items = (
        await session.scalars(
            select(HelpItem)
            .where(
                HelpItem.business_id == business_id,
                HelpItem.status == "open",
                HelpItem.handler == "founder",
                HelpItem.routed_by.in_(ONCE_PAID),
            )
            .order_by(HelpItem.priority, HelpItem.created_at)
            .limit(200)
            .with_for_update(skip_locked=True)
        )
    ).all()
    went = 0
    for item in items:
        if room is not None and went >= room:
            break
        asked = item.routed_by == "when_paid"
        if not asked:
            rule = await rule_for(session, business_id, item.action_type, item.pack)
            if rule is None or rule.handler != "projectx":
                continue
        await route(session, item, "projectx", routed_by="founder" if asked else "rule", actor=SYSTEM, quiet=True)
        went += 1
    return went


async def for_founder(
    session: AsyncSession,
    business_id: uuid.UUID,
    item_id: uuid.UUID,
    to: str,
    by: uuid.UUID,
    *,
    assignee_id: uuid.UUID | None = None,
    always: bool = False,
) -> tuple[HelpItem, str | None]:
    """The founder's buttons: do it myself, give it to someone on my team, send it to a Project X person,
    optionally "always" for this kind of work. Returns the item and the scope of any rule set."""
    item = await load(session, business_id, item_id, lock=True)
    to = {"me": "founder"}.get(to, to)
    scope = None
    if always:
        scope = scope_for(item)
        await set_rule(session, business_id, scope, to, assignee_id, by)
    if item.handler == "projectx" and item.status == "claimed" and to != "projectx":
        await _event(session, item, "withdrawn", Actor.user(by))
    await route(session, item, to, assignee_id, routed_by="founder", actor=Actor.user(by), quiet=to == "founder")
    return item, scope


async def load(session: AsyncSession, business_id: uuid.UUID, item_id: uuid.UUID, *, lock: bool = False) -> HelpItem:
    stmt = select(HelpItem).where(HelpItem.id == item_id, HelpItem.business_id == business_id)
    if lock:
        stmt = stmt.with_for_update()
    item = await session.scalar(stmt)
    if item is None:
        raise NotFound("Not found")
    return item


# ---------------------------------------------------------------- finishing


def _seconds(item: HelpItem, now: datetime) -> int:
    if item.opened_at is None:
        return 0
    return max(0, min(int((now - item.opened_at).total_seconds()), MINUTES_CAP * 60))


async def _finish(
    session: AsyncSession,
    item: HelpItem,
    by: uuid.UUID | None,
    outcome: str,
    *,
    note: str | None = None,
) -> None:
    """Close an item. It is charged only when the operator who claimed it is the one who finished it."""
    now = utcnow()
    by_operator = item.handler == "projectx" and item.status == "claimed" and by is not None and by == item.assignee_id
    if by_operator:
        finished_as = "projectx"
    elif by is None:
        finished_as = None
    else:
        membership = await session.get(Membership, (by, item.business_id))
        finished_as = "founder" if membership is not None and membership.role == "owner" else "team"
    seconds = _seconds(item, now) if by is not None else 0
    if item.handler == "projectx":
        if by_operator:
            await wallet.charge(
                session,
                item.business_id,
                item.id,
                item.charge_minor,
                low_touches=LOW_TOUCHES,
            )
            await _close_queue(session, item.id, "done", seconds)
        else:
            await _leave_projectx(session, item, "withdrawn", "Finished by the business before a Project X person")
    item.status, item.finished_at, item.finished_by = "done" if outcome != "cancelled" else "cancelled", now, by
    item.finished_as, item.outcome, item.handled_seconds = finished_as, outcome, seconds
    if note:
        item.note = note[:5000]
    await _event(
        session,
        item,
        "done" if outcome != "cancelled" else "cancelled",
        Actor.user(by) if by else SYSTEM,
        outcome=outcome,
        handled_seconds=seconds,
        charge_minor=item.charge_minor if by_operator else 0,
        included=bool(item.included_in) if by_operator else None,
    )


async def finish(
    session: AsyncSession, business_id: uuid.UUID, item_id: uuid.UUID, by: uuid.UUID, *, note: str | None = None
) -> HelpItem:
    """Mark an item without a decision card done (the founder or their team did it)."""
    item = await load(session, business_id, item_id, lock=True)
    if item.status not in OPEN:
        raise Conflict(f"This is already {item.status}")
    if await _card_pending(session, item):
        raise Conflict("Approve, reject or finish its decision card instead", code="use_decision")
    await _finish(session, item, by, "done", note=note)
    return item


async def _card_pending(session: AsyncSession, item: HelpItem) -> bool:
    if item.decision_id is None:
        return False
    from projectx.spine.decisions.models import Decision

    status = await session.scalar(select(Decision.status).where(Decision.id == item.decision_id))
    return status == "pending"


async def cancel(session: AsyncSession, business_id: uuid.UUID, item_id: uuid.UUID, by: uuid.UUID) -> HelpItem:
    item = await load(session, business_id, item_id, lock=True)
    if item.status not in OPEN:
        raise Conflict(f"This is already {item.status}")
    if await _card_pending(session, item):
        raise Conflict("Reject its decision card instead", code="use_decision")
    await _finish(session, item, None, "cancelled")
    item.finished_by = by
    return item


async def opened(session: AsyncSession, item: HelpItem, user_id: uuid.UUID) -> None:
    """The handler looked at it: start its clock (once)."""
    if item.status not in OPEN or item.opened_at is not None:
        return
    mine = (
        (item.handler == "founder")
        or (item.handler == "team" and item.assignee_id == user_id)
        or (item.handler == "projectx" and item.status == "claimed" and item.assignee_id == user_id)
    )
    if mine:
        item.opened_at = utcnow()


# ---------------------------------------------------------------- hooks from decision cards and agents


async def on_decision_raised(session: AsyncSession, business_id: uuid.UUID, d: Decision) -> str | None:
    """Returns who has it now, so the founder is told only about what waits for them."""
    kind = DECISION_KIND.get(d.kind)
    if kind is None:
        return None
    item = await raise_item(
        session,
        business_id,
        source="decision",
        kind=kind,
        title=d.title,
        details=d.summary,
        action_type=d.action_type,
        decision_id=d.id,
        priority=d.priority,
        actor=Actor.agent(d.requested_by or "agent"),
    )
    return item.handler


async def on_decision_moved(session: AsyncSession, d: Decision) -> None:
    """The card is wanted at another time: our people's list follows."""
    await session.execute(
        update(BenchQueueItem)
        .where(
            BenchQueueItem.status != "closed",
            BenchQueueItem.item_id.in_(select(HelpItem.id).where(HelpItem.decision_id == d.id)),
        )
        .values(due_at=d.wanted_by or d.expires_at)
    )


async def on_decision_closed(
    session: AsyncSession, business_id: uuid.UUID, d: Decision, by: uuid.UUID | None, outcome: str
) -> None:
    """A decision card was approved, rejected, finished, cancelled or expired: close its open items."""
    items = (
        await session.scalars(
            select(HelpItem)
            .where(HelpItem.business_id == business_id, HelpItem.decision_id == d.id, HelpItem.status.in_(OPEN))
            .with_for_update()
        )
    ).all()
    for item in items:
        waited_for_us = item.handler == "projectx"
        await _finish(session, item, by, outcome)
        if waited_for_us and outcome == "expired":
            await notify(
                session,
                business_id,
                kind="help.missed",
                level="warning",
                title=f"Not reviewed in time: {d.title}",
                body="The Project X team didn't get to this before its time, so it didn't happen. You weren't charged.",
                link=f"/decisions/{d.id}",
            )


async def on_first_approval(session: AsyncSession, business_id: uuid.UUID, d: Decision, by: uuid.UUID) -> None:
    """Above the two-person line, the first approval closes this touch and a second one goes to the founder."""
    await on_decision_closed(session, business_id, d, by, "first_approval")
    await raise_item(
        session,
        business_id,
        source="decision",
        kind="second_approval",
        title=f"Second approval: {d.title}",
        details="One person approved this payment. A different person must confirm it before it goes.",
        action_type=d.action_type,
        decision_id=d.id,
        priority=min(d.priority, 20),
        actor=Actor.user(by),
    )


async def on_decision_failed(session: AsyncSession, business_id: uuid.UUID, d: Decision, error: str) -> None:
    """An approved action could not be completed: a person takes over."""
    await raise_item(
        session,
        business_id,
        source="agent",
        kind="take_over",
        title=f"Take over: {d.title}",
        details=f"The agent couldn't finish this. What went wrong: {error[:500]}",
        action_type=d.action_type,
        decision_id=d.id,
        priority=min(d.priority, 30),
    )


async def on_decision_undone(session: AsyncSession, business_id: uuid.UUID, d: Decision) -> None:
    """What an operator approved was reversed later: it counts against their accuracy."""
    item_ids = (
        await session.scalars(
            select(HelpItem.id).where(
                HelpItem.business_id == business_id, HelpItem.decision_id == d.id, HelpItem.finished_as == "projectx"
            )
        )
    ).all()
    for item_id in item_ids:
        row = await session.get(BenchQueueItem, item_id, with_for_update=True)
        if row is not None:
            row.later_undone = True


async def request_help(
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    title: str,
    details: str = "",
    kind: str = "finalise",
    action_type: str | None = None,
    pack: str | None = None,
    agent: str = "agent",
    priority: int = 50,
) -> HelpItem:
    """For packs and agents: "a person should finalise this" (a scanned bill, a drafted email, a stuck step)."""
    if kind not in ("finalise", "take_over"):
        raise ValidationFailed("Agents ask for finalise or take_over")
    return await raise_item(
        session,
        business_id,
        source="agent",
        kind=kind,
        title=title,
        details=details,
        action_type=action_type,
        pack=pack,
        priority=priority,
        actor=Actor.agent(agent),
    )


# ---------------------------------------------------------------- views


def item_view(item: HelpItem) -> dict[str, Any]:
    return {
        "id": str(item.id),
        "source": item.source,
        "kind": item.kind,
        "title": item.title,
        "details": item.details,
        "pack": item.pack,
        "action_type": item.action_type,
        "decision_id": str(item.decision_id) if item.decision_id else None,
        "subject": {"type": item.subject_type, "id": str(item.subject_id)} if item.subject_id else None,
        "priority": item.priority,
        "handler": item.handler,
        "assignee_id": str(item.assignee_id) if item.assignee_id else None,
        "routed_by": item.routed_by,
        "status": item.status,
        "returned_reason": item.returned_reason,
        "opened_at": item.opened_at.isoformat() if item.opened_at else None,
        "finished_at": item.finished_at.isoformat() if item.finished_at else None,
        "finished_as": item.finished_as,
        "outcome": item.outcome,
        "handled_seconds": item.handled_seconds,
        "note": item.note,
        "charge_minor": item.charge_minor,
        "currency": item.currency,
        "included": item.included_in is not None,
        "created_at": item.created_at.isoformat(),
    }


async def list_items(
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    status: str | None = None,
    mine: uuid.UUID | None = None,
    hidden: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """`hidden`: the actions the person asking may not see (what people are paid)."""
    stmt = select(HelpItem).where(HelpItem.business_id == business_id)
    if hidden:
        stmt = stmt.where(func.coalesce(HelpItem.action_type, "").not_in(list(hidden)))
    if status == "open":
        stmt = stmt.where(HelpItem.status.in_(OPEN))
    elif status:
        stmt = stmt.where(HelpItem.status == status)
    if mine is not None:
        stmt = stmt.where(HelpItem.handler == "team", HelpItem.assignee_id == mine)
    rows = (await session.scalars(stmt.order_by(HelpItem.priority, HelpItem.created_at.desc()).limit(500))).all()
    return [item_view(i) for i in rows]


# ---------------------------------------------------------------- the one number


def _month_bounds(month: str) -> tuple[date, date]:
    try:
        start = datetime.strptime(month, "%Y-%m").date()
    except ValueError:
        raise ValidationFailed("Month looks like 2026-12") from None
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return start, end


def _previous(month: str) -> str:
    start, _ = _month_bounds(month)
    return (start - timedelta(days=1)).strftime("%Y-%m")


async def minutes_in(session: AsyncSession, business_id: uuid.UUID, month: str) -> dict[str, Any]:
    from projectx.spine.dashboard import FounderActivity

    start, end = _month_bounds(month)
    in_product = int(
        await session.scalar(
            select(func.coalesce(func.sum(FounderActivity.seconds), 0)).where(
                FounderActivity.business_id == business_id, FounderActivity.day >= start, FounderActivity.day < end
            )
        )
        or 0
    )
    lo = datetime.combine(start, datetime.min.time()).replace(tzinfo=utcnow().tzinfo)
    hi = datetime.combine(end, datetime.min.time()).replace(tzinfo=utcnow().tzinfo)
    rows = (
        await session.execute(
            select(
                HelpItem.finished_as,
                HelpItem.pack,
                func.count(),
                func.coalesce(func.sum(HelpItem.handled_seconds), 0),
                func.coalesce(func.sum(HelpItem.charge_minor), 0),
            )
            .where(
                HelpItem.business_id == business_id,
                HelpItem.status == "done",
                HelpItem.finished_at >= lo,
                HelpItem.finished_at < hi,
            )
            .group_by(HelpItem.finished_as, HelpItem.pack)
        )
    ).all()
    by_who: dict[str, dict[str, int]] = {}
    by_pack: dict[str, dict[str, int]] = {}
    projectx_seconds = 0
    spent = 0
    for who, pack, count, seconds, charged in rows:
        w = by_who.setdefault(who or "nobody", {"touches": 0, "seconds": 0})
        w["touches"] += int(count)
        w["seconds"] += int(seconds)
        p = by_pack.setdefault(pack or "other", {"touches": 0, "seconds": 0, "projectx_touches": 0})
        p["touches"] += int(count)
        p["seconds"] += int(seconds)
        if who == "projectx":
            projectx_seconds += int(seconds)
            spent += int(charged)
            p["projectx_touches"] += int(count)
    return {
        "month": month,
        # People's time in the product already includes the items the founder and team handled there,
        # so only the operators' time is added on top: nothing is counted twice.
        "human_minutes": round((in_product + projectx_seconds) / 60, 1),
        "founder_and_team_minutes_in_product": round(in_product / 60, 1),
        "projectx_minutes": round(projectx_seconds / 60, 1),
        "touches": {
            k: {"touches": v["touches"], "minutes": round(v["seconds"] / 60, 1)} for k, v in sorted(by_who.items())
        },
        "by_pack": [
            {
                "pack": k,
                "touches": v["touches"],
                "minutes": round(v["seconds"] / 60, 1),
                "projectx_touches": v["projectx_touches"],
            }
            for k, v in sorted(by_pack.items(), key=lambda kv: -kv[1]["seconds"])
        ],
        "wallet_spent_minor": spent,
    }


async def the_one_number(session: AsyncSession, business_id: uuid.UUID, month: str) -> dict[str, Any]:
    """Human minutes per business per month, with the two months before it so the trend is a fact."""
    this = await minutes_in(session, business_id, month)
    before = [await minutes_in(session, business_id, m) for m in (_previous(month), _previous(_previous(month)))]
    trend = [{"month": m["month"], "human_minutes": m["human_minutes"]} for m in reversed(before)]
    previous = before[0]["human_minutes"]
    return {
        **this,
        "previous_months": trend,
        "change_minutes": round(this["human_minutes"] - previous, 1),
        "falling": this["human_minutes"] < previous if previous > 0 else None,
    }


# ---------------------------------------------------------------- operators (Project X people)


async def operator_for(session: AsyncSession, user_id: uuid.UUID) -> Operator:
    op = await session.scalar(select(Operator).where(Operator.user_id == user_id))
    if op is None or op.status != "active":
        raise Forbidden("This is for Project X operators")
    return op


async def _assigned(session: AsyncSession, business_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, uuid.UUID]]:
    if not business_ids:
        return {}
    out: dict[uuid.UUID, dict[str, uuid.UUID]] = {}
    for a in (
        await session.scalars(select(OperatorAssignment).where(OperatorAssignment.business_id.in_(business_ids)))
    ).all():
        out.setdefault(a.business_id, {})[a.role] = a.operator_id
    return out


def pack_title(pack: str | None) -> str | None:
    from projectx.spine.packs.registry import PACKS

    return PACKS[pack].title if pack in PACKS else None


def due_soon(row: BenchQueueItem, now: datetime) -> bool:
    return row.due_at is not None and row.due_at <= now + DUE_SOON


def _visible(
    row: BenchQueueItem, op: Operator, roles: dict[str, uuid.UUID], now: datetime, backup_after: timedelta
) -> bool:
    """The named operator sees it at once, the backup after a while, and anyone when nobody is named, it has waited
    too long, or it is wanted within the hour."""
    if row.status == "claimed":
        return row.operator_id == op.id
    age = now - row.created_at
    if not roles or roles.get("primary") == op.id or due_soon(row, now):
        return True
    if roles.get("backup") == op.id and age >= backup_after:
        return True
    return age >= backup_after * 2


async def queue(session: AsyncSession, op: Operator, settings: Settings) -> list[dict[str, Any]]:
    now = utcnow()
    rows = (
        await session.scalars(
            select(BenchQueueItem)
            .where(BenchQueueItem.status.in_(("open", "claimed")))
            .order_by(BenchQueueItem.priority, BenchQueueItem.created_at)
            .limit(1000)
        )
    ).all()
    roles = await _assigned(session, list({r.business_id for r in rows}))
    backup_after = timedelta(minutes=settings.help_backup_after_minutes)
    visible = [r for r in rows if _visible(r, op, roles.get(r.business_id, {}), now, backup_after)]
    visible.sort(key=lambda r: not due_soon(r, now))  # what is about to run out first; the rest keeps its order
    names = {
        b.id: b.name
        for b in (
            await session.scalars(select(Business).where(Business.id.in_({r.business_id for r in visible})))
        ).all()
    }
    return [
        {
            "item_id": str(r.item_id),
            "business_id": str(r.business_id),
            "business": names.get(r.business_id),
            "kind": r.kind,
            "pack": r.pack,
            "priority": r.priority,
            "status": r.status,
            "mine": r.operator_id == op.id,
            "role": next((role for role, oid in roles.get(r.business_id, {}).items() if oid == op.id), None),
            "about": pack_title(r.pack),
            "waiting_minutes": int((now - r.created_at).total_seconds() // 60),
            "due_minutes": int((r.due_at - now).total_seconds() // 60) if r.due_at else None,
        }
        for r in visible
    ]


async def claim(services: Services, op: Operator, business_id: uuid.UUID, item_id: uuid.UUID) -> HelpItem:
    now = utcnow()
    async with services.db.session() as glob:
        row = await glob.get(BenchQueueItem, item_id, with_for_update=True)
        if row is None or row.business_id != business_id:
            raise NotFound("Not found")
        roles = (await _assigned(glob, [business_id])).get(business_id, {})
        if row.status != "open":
            raise Conflict("Someone already has this one")
        if not _visible(row, op, roles, now, timedelta(minutes=services.settings.help_backup_after_minutes)):
            raise NotFound("Not found")
        row.status, row.operator_id, row.claimed_at = "claimed", op.id, now
    async with services.db.tenant(business_id) as session:
        item = await load(session, business_id, item_id, lock=True)
        if item.status != "open" or item.handler != "projectx":
            raise Conflict("This is no longer waiting for Project X")
        item.status, item.assignee_id, item.opened_at = "claimed", op.user_id, now
        await _event(session, item, "claimed", Actor.user(op.user_id))
        await session.flush()
        session.expunge(item)
    return item


async def _mine(session: AsyncSession, op: Operator, business_id: uuid.UUID, item_id: uuid.UUID) -> HelpItem:
    item = await load(session, business_id, item_id, lock=True)
    if item.handler != "projectx" or item.status != "claimed" or item.assignee_id != op.user_id:
        raise NotFound("Not found")
    return item


async def packet(services: Services, op: Operator, business_id: uuid.UUID, item_id: uuid.UUID) -> dict[str, Any]:
    """What the operator works from: the item and its decision card, with the words and pictures the client would see.
    Nothing else of the business."""
    from projectx.spine.decisions.models import Decision
    from projectx.spine.decisions.pictures import with_pictures

    async with services.db.tenant(business_id) as session:
        item = await _mine(session, op, business_id, item_id)
        business = await session.get(Business, business_id)
        card = None
        ticket_id = item.subject_id if item.subject_type == "ticket" else None
        if item.decision_id is not None:
            d = await session.get(Decision, item.decision_id)
            if d is not None:
                ticket_id = d.subject_id if d.subject_type == "ticket" else ticket_id
                card = {
                    "id": str(d.id),
                    "kind": d.kind,
                    "status": d.status,
                    "action_type": d.action_type,
                    "title": d.title,
                    "summary": d.summary,
                    "why_now": d.why_now,
                    "payload": d.payload,
                    "preview": with_pictures(d.preview, services.blobs),
                    "forecast": d.forecast,
                    "wanted_by": d.wanted_by.isoformat() if d.wanted_by else None,
                    "expires_at": d.expires_at.isoformat() if d.expires_at else None,
                    "options": d.options,
                    "yes": yes_words(d.action_type) if d.kind == "approval" else None,
                    "cost_minor": d.cost_minor,
                    "currency": d.currency,
                    "if_no": d.if_no,
                    "undo": d.undo,
                    "reasons": d.reasons,
                    "result": d.result if d.status == "failed" else None,
                }
        from projectx.modules.ops.support import for_operator
        from projectx.spine import sops
        from projectx.spine.packs.registry import PACKS

        return {
            "item": item_view(item),
            "business": {
                "id": str(business_id),
                "name": business.name if business else None,
                "timezone": business.timezone if business else None,
            },
            "always": item.routed_by == "rule",  # it came by the client's standing choice, not one by one
            "decision": card,
            "ticket": await for_operator(session, ticket_id) if ticket_id is not None else None,
            "how_its_done": await sops.in_force(session, item.pack) if item.pack in PACKS else None,
        }


async def operator_decide(
    services: Services,
    op: Operator,
    business_id: uuid.UUID,
    item_id: uuid.UUID,
    *,
    verdict: str,
    payload_patch: dict[str, Any] | None = None,
    option: str | None = None,
    reason_code: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Approve, reject or finish the item's decision card, as the operator, on the founder's behalf."""
    from projectx.spine.decisions import service as decisions
    from projectx.spine.decisions.models import Decision

    async with services.db.tenant(business_id) as session:
        item = await _mine(session, op, business_id, item_id)
        if item.decision_id is None:
            raise Conflict("This has no decision card: mark it done instead", code="use_done")
        d = await session.get(Decision, item.decision_id)
        if d is None:
            raise NotFound("Not found")
        if d.status != "pending":
            raise Conflict("This card was already decided: mark the work done or hand it back", code="use_done")
        if verdict == "approve":
            d = await decisions.approve(
                session, business_id, d.id, op.user_id, payload_patch=payload_patch, option=option, note=note
            )
        elif verdict == "reject":
            d = await decisions.reject(
                session, business_id, d.id, op.user_id, reason_code=reason_code or "other", note=note
            )
        else:
            raise ValidationFailed("approve or reject")
        await session.flush()
        if d.status != "pending":  # (a large payment still waits for a second person, who is told separately)
            did = {"rejected": "Turned down for you", "done": "Done for you"}.get(d.status, "Approved for you")
            said = f"{op.display_name} from the Project X team reviewed it" + (" and changed it." if d.edited else ".")
            await notify(
                session,
                business_id,
                kind="help.reviewed",
                title=f"{did}: {d.title}",
                body="" if about_pay(d.action_type) else f"{said} {note or ''}".strip(),
                link=f"/decisions/{d.id}",
            )
        return {"decision_id": str(d.id), "decision_status": d.status, "item": item_view(item)}


async def operator_done(
    services: Services, op: Operator, business_id: uuid.UUID, item_id: uuid.UUID, *, note: str, learned: str = ""
) -> dict[str, Any]:
    """The operator finished the work by hand (a take-over, a finalise, or a card that was already decided).
    `learned` is what should be written down so it needn't be done by hand next time; its specialist reads it."""
    from projectx.spine.decisions import service as decisions
    from projectx.spine.decisions.models import Decision

    if not note.strip():
        raise ValidationFailed("Say what you did, for the record")
    async with services.db.tenant(business_id) as session:
        item = await _mine(session, op, business_id, item_id)
        d = await session.get(Decision, item.decision_id) if item.decision_id is not None else None
        if d is not None and d.status == "pending":
            if d.kind != "manual_task":
                raise Conflict("Approve or reject its decision card", code="use_decision")
            await decisions.approve(session, business_id, d.id, op.user_id, note=note, result={"by": "projectx"})
        else:
            await _finish(session, item, op.user_id, "done", note=note)
        if learned.strip() and item.pack:
            from projectx.spine import sops

            await sops.leave_note(session, business_id, item.pack, learned, op, item.handled_seconds)
            row = await session.get(BenchQueueItem, item.id, with_for_update=True)
            if row is not None:
                row.left_note = True
        return {"item": item_view(item)}


async def operator_answer(
    services: Services, op: Operator, business_id: uuid.UUID, item_id: uuid.UUID, *, text: str, solved: bool
) -> dict[str, Any]:
    """The operator writes the answer to a customer's question, on the business's behalf. The touch is charged and the
    business sees who answered and what they said."""
    from projectx.modules.ops import support
    from projectx.modules.ops.models import Ticket

    async with services.db.tenant(business_id) as session:
        item = await _mine(session, op, business_id, item_id)
        if await _card_pending(session, item):
            raise Conflict("Change the words on its card and approve it instead", code="use_decision")
        business = await session.get(Business, business_id)
        ticket = (
            await session.get(Ticket, item.subject_id, with_for_update=True) if item.subject_type == "ticket" else None
        )
        if ticket is None or business is None:
            raise NotFound("Not found")
        await support.reply(
            session,
            business,
            ticket,
            text=text,
            user_id=op.user_id,
            author_name=op.display_name,
            from_us=True,
            solved=solved,
        )
        await notify(
            session,
            business_id,
            kind="help.reviewed",
            title=f"Answered for you: “{ticket.subject[:150]}”",
            body=f"{op.display_name} from the Project X team answered your customer.",
            link=f"/support/{ticket.id}",
        )
        return {"item": item_view(item)}


async def operator_return(
    services: Services, op: Operator, business_id: uuid.UUID, item_id: uuid.UUID, *, reason: str
) -> dict[str, Any]:
    """Hand it back to the founder (it needs them, or it's not something we should do). No charge."""
    if not reason.strip():
        raise ValidationFailed("Say why, so the founder knows what's needed")
    async with services.db.tenant(business_id) as session:
        item = await _mine(session, op, business_id, item_id)
        await wallet.give_back(session, item, "Handed back by Project X")
        await _close_queue(session, item.id, "returned", _seconds(item, utcnow()))
        item.handler, item.assignee_id, item.routed_by = "founder", None, "returned"
        item.status, item.opened_at, item.returned_reason = "open", None, reason[:2000]
        await _event(session, item, "returned", Actor.user(op.user_id))
        await notify(
            session,
            business_id,
            kind="help.returned",
            level="warning",
            title=f"Back with you: {item.title}",
            body=f"A Project X person handed this back: {reason[:300]}",
            link=f"/support/{item.subject_id}" if item.subject_type == "ticket" else f"/help/{item.id}",
        )
        return {"item": item_view(item)}


# ---------------------------------------------------------------- staff: operators, assignments, scorecard


async def save_operator(
    session: AsyncSession,
    user_id: uuid.UUID,
    display_name: str,
    status: str = "active",
    capacity: int = 10,
    modules: list[str] | None = None,
) -> Operator:
    """`modules`: the departments they own as the specialist; None leaves what is there."""
    from projectx.spine.packs.registry import PACKS

    if status not in ("active", "paused"):
        raise ValidationFailed("active or paused")
    if unknown := sorted(set(modules or []) - {p.module for p in PACKS.values()}):
        raise ValidationFailed(f"There is no department called {unknown[0]}")
    values: dict[str, Any] = {"display_name": display_name[:200], "status": status, "capacity": capacity}
    if modules is not None:
        values["modules"] = sorted(set(modules))
    await session.execute(
        insert(Operator)
        .values(user_id=user_id, **values)
        .on_conflict_do_update(index_elements=[Operator.user_id], set_={**values, "updated_at": func.now()})
    )
    op = await session.scalar(
        select(Operator).where(Operator.user_id == user_id).execution_options(populate_existing=True)
    )
    assert op is not None
    return op


async def assign(session: AsyncSession, business_id: uuid.UUID, operator_id: uuid.UUID, role: str) -> None:
    """Name a business's operator or backup. The same person can't be both, and an operator's capacity holds."""
    if role not in ("primary", "backup"):
        raise ValidationFailed("primary or backup")
    op = await session.get(Operator, operator_id)
    if op is None or await session.get(Business, business_id) is None:
        raise NotFound("Not found")
    other = await session.get(OperatorAssignment, (business_id, "backup" if role == "primary" else "primary"))
    if other is not None and other.operator_id == operator_id:
        raise Conflict("The backup has to be a different person")
    if role == "primary":
        load_now = await session.scalar(
            select(func.count())
            .select_from(OperatorAssignment)
            .where(
                OperatorAssignment.operator_id == operator_id,
                OperatorAssignment.role == "primary",
                OperatorAssignment.business_id != business_id,
            )
        )
        if int(load_now or 0) >= op.capacity:
            raise Conflict(f"{op.display_name} already looks after {op.capacity} businesses")
    await session.execute(
        insert(OperatorAssignment)
        .values(business_id=business_id, role=role, operator_id=operator_id)
        .on_conflict_do_update(
            index_elements=[OperatorAssignment.business_id, OperatorAssignment.role], set_={"operator_id": operator_id}
        )
    )


async def unassign(session: AsyncSession, business_id: uuid.UUID, role: str) -> None:
    """Take whoever holds this place off the business. They stop seeing it at once; work they had taken goes back."""
    held = await session.get(OperatorAssignment, (business_id, role), with_for_update=True)
    if held is None:
        raise NotFound("Nobody has this place")
    await session.delete(held)


async def scorecard(session: AsyncSession, since: datetime) -> list[dict[str, Any]]:
    """Per operator: how much they finished, how fast, how often they handed work back, and how often what they
    approved was reversed later (accuracy). Read from queue numbers only, never a business's records."""
    ops = (await session.scalars(select(Operator).order_by(Operator.display_name))).all()
    rows = (
        await session.scalars(
            select(BenchQueueItem).where(BenchQueueItem.operator_id.is_not(None), BenchQueueItem.claimed_at >= since)
        )
    ).all()
    load_rows = (
        await session.execute(
            select(OperatorAssignment.operator_id, func.count())
            .where(OperatorAssignment.role == "primary")
            .group_by(OperatorAssignment.operator_id)
        )
    ).all()
    loads: dict[uuid.UUID, int] = {oid: int(n) for oid, n in load_rows}
    out = []
    for op in ops:
        mine = [r for r in rows if r.operator_id == op.id]
        done = [r for r in mine if r.outcome == "done"]
        returned = [r for r in mine if r.outcome == "returned"]
        undone = [r for r in done if r.later_undone]
        waits = [int((r.claimed_at - r.created_at).total_seconds()) for r in mine if r.claimed_at]
        out.append(
            {
                "operator_id": str(op.id),
                "display_name": op.display_name,
                "status": op.status,
                "businesses": int(loads.get(op.id, 0)),
                "capacity": op.capacity,
                "done": len(done),
                "returned": len(returned),
                "in_hand": len([r for r in mine if r.status == "claimed"]),
                "median_minutes_to_finish": round(statistics.median([r.handled_seconds for r in done]) / 60, 1)
                if done
                else None,
                "median_minutes_waiting": round(statistics.median(waits) / 60, 1) if waits else None,
                "accuracy": round(1 - len(undone) / len(done), 3) if done else None,
                # every hour of hand work should leave something written down
                "hand_minutes": round(sum(r.handled_seconds for r in done if r.kind in BY_HAND) / 60, 1),
                "notes_left": sum(1 for r in done if r.left_note),
                "specialist_for": list(op.modules or []),
            }
        )
    return out


# ---------------------------------------------------------------- sweep


async def reconcile(services: Services) -> int:
    """Close items whose decision card was settled some other way (expired, executed by a job, cancelled), and send on
    what only waited for the plan's new checks (a new month brings them)."""
    from projectx.spine.decisions.models import Decision

    closed = 0
    async with services.db.session() as glob:
        business_ids = (await glob.scalars(select(Business.id).where(Business.status != "deleted"))).all()
    for business_id in business_ids:
        async with services.db.tenant(business_id) as session:
            rows = (
                await session.execute(
                    select(HelpItem, Decision.status)
                    .join(Decision, Decision.id == HelpItem.decision_id)
                    .where(HelpItem.status.in_(OPEN), Decision.status != "pending")
                    .with_for_update(of=HelpItem, skip_locked=True)
                )
            ).all()
            for item, status in rows:
                if item.kind == "take_over" and status == "failed":
                    continue  # the card failed on purpose: a person still has to take over
                await _finish(session, item, None, status if status in ("expired", "cancelled") else "settled")
                closed += 1
            await wallet.more_now(session, business_id)
    return closed


@periodic("spine.help.reconcile", every=timedelta(minutes=10))
async def _reconcile(services: Services, now: datetime) -> None:
    await reconcile(services)
