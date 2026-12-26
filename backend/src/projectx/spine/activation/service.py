"""The activation contract (founder's mandate: "agreed per business before go-live; the founder can tighten it at any
time"). For every pack that acts: how far agents go alone, up to which amount, and who is asked.

- Modes. Shadow: the agent prepares, nothing goes out, and the founder grades what it would have done. Approve: each
  one waits for a yes. Exception: it works within the limits and asks about the rest. A pack left out is off: agents
  leave it alone. A person can always do the thing themselves, whatever the mode.
- Gates, checked in code on every proposal: an amount above the pack's or the action's line, and a customer who has
  never paid before, always ask.
- Who is asked: the first person (the help rule for the pack: the founder, someone on the team, or a Project X person),
  then who takes over when there's no answer within the agreed hours.
- Moving up. Shadow lasts 14 days, then the founder gets the marks and decides. "By exception" needs a clean record
  earned in real work (the autonomy rule); no setting skips it.
- One at a time. The first agreement covers the cash loop (quote, contract, invoice, collect, books) and whatever the
  business already runs here. After that a new pack starts only when the last one has run clean for 60 days: nothing
  failed, nothing undone, no incident.

A business that has agreed nothing yet works as before: every pack follows the money limits, the approval mode and the
earned autonomy level. `suggestion` writes the contract it could agree to.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.tasks import asked_by_person
from projectx.kernel.time import utcnow
from projectx.spine.activation import cases
from projectx.spine.activation.models import MODES, ActivationContract, PackRule
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.models import Notification
from projectx.spine.notifications.service import notify
from projectx.spine.policy.actions import ActionType, get_action
from projectx.spine.policy.engine import Violation
from projectx.spine.policy.levels import Level
from projectx.spine.policy.models import AutonomyState
from projectx.spine.policy.service import get_policy
from projectx.spine.tenancy.models import Business, Membership
from projectx.spine.tenancy.service import role_at_least

if TYPE_CHECKING:
    from projectx.services import Services
    from projectx.spine.packs.registry import Pack

SHADOW_DAYS = 14
CLEAN_DAYS = 60
ENOUGH_MARKS, GOOD_SHARE = 5, 0.9
# One loop first: win, contract, invoice, collect, books. Credit notes are how an invoice is corrected.
CASH_LOOP = (
    "finance.quotes",
    "legal.esign",
    "finance.billing",
    "finance.collections",
    "finance.credits",
    "finance.books",
)
ALWAYS_ON = ("gtm.safety", "gtm.learning")  # they protect the business or only change how agents work
SYSTEM = Actor.system("activation")


class ContractChanged(EventData):
    version: int
    packs: list[str]
    change: str  # agreed | tightened | loosened | started | stopped


class ShadowMarked(EventData):
    decision_id: str
    action_type: str
    right: bool
    by: str  # founder | match


register_event("spine.contract.changed", "The activation contract was agreed or changed", ContractChanged)
register_event("spine.shadow.marked", "A shadow draft was graded", ShadowMarked)


# ---------------------------------------------------------------- what the contract covers


def acting_packs() -> dict[str, Pack]:
    """The packs that can do something in the outside world or with money. The rest only read, remind or report; the
    shared tools (calendar, browser, connected apps) act only when a person asks."""
    from projectx.spine.packs.registry import PACKS

    return {
        key: pack
        for key, pack in PACKS.items()
        if key not in ALWAYS_ON
        and not key.startswith("spine.")
        and any(a.max_level >= Level.ASK_FIRST for a in pack.actions())
    }


def _pack(key: str) -> Pack:
    pack = acting_packs().get(key)
    if pack is None:
        raise NotFound("That skill doesn't act on its own, so there is nothing to agree")
    return pack


async def current(session: AsyncSession, business_id: uuid.UUID) -> ActivationContract | None:
    contract: ActivationContract | None = await session.scalar(
        select(ActivationContract)
        .where(ActivationContract.business_id == business_id)
        .order_by(ActivationContract.version.desc())
        .limit(1)
    )
    return contract


async def rules(session: AsyncSession, business_id: uuid.UUID) -> dict[str, PackRule]:
    rows = await session.execute(select(PackRule).where(PackRule.business_id == business_id))
    return {r.pack: r for r in rows.scalars()}


# ---------------------------------------------------------------- the gate, on every proposal


@dataclass(frozen=True)
class Gate:
    mode: str | None = None  # None: nothing agreed, the pack isn't covered
    violations: tuple[Violation, ...] = ()


def person_asked(requested_by: str) -> bool:
    return asked_by_person.get() or requested_by.startswith(("user:", "person", "assistant"))


async def gate(
    session: AsyncSession,
    business_id: uuid.UUID,
    action: ActionType,
    *,
    payload: dict[str, Any],
    subject: tuple[str, uuid.UUID] | None,
    amount_minor: int | None,
    currency: str | None,
    requested_by: str,
) -> Gate:
    corrected = await cases.repeats(session, action.key, payload, subject)
    if action.pack not in acting_packs() or action.max_level <= Level.DRAFT:
        return Gate(None, corrected)  # a task for a person: nothing goes out by itself
    if await current(session, business_id) is None:
        return Gate(None, corrected)
    rule = await session.get(PackRule, (business_id, action.pack))
    mode = rule.mode if rule is not None else "off"
    if person_asked(requested_by) and mode in ("off", "shadow"):
        return Gate("approve", corrected)  # a person is doing this one themselves
    if rule is None or mode == "off":
        return Gate("off", corrected)
    found = list(corrected)
    limit = rule.limits.get(action.key, rule.limit_minor)
    if limit is not None and amount_minor:
        policy = await get_policy(session, business_id)
        if currency and currency != policy.currency:
            said = f"It's in {currency}; your limit for this work is in {policy.currency}."
            found.append(Violation("over_pack_limit", said, hard=False))
        elif amount_minor > int(limit):
            found.append(Violation("over_pack_limit", "The amount is above your limit for this work.", hard=False))
    if rule.new_customer_asks and await _new_customer(session, payload, subject):
        found.append(Violation("new_customer", "This customer hasn't paid you before.", hard=False))
    return Gate(mode, tuple(found))


async def customer_of(
    session: AsyncSession, payload: dict[str, Any], subject: tuple[str, uuid.UUID] | None
) -> uuid.UUID | None:
    """The customer an action is about, when its subject or payload says."""
    from projectx.modules.finance.models import Invoice
    from projectx.modules.finance.selling import CreditNote, Quote
    from projectx.modules.legal.models import Contract
    from projectx.modules.ops.models import Ticket
    from projectx.spine.twin.models import Deal

    models: dict[str, Any] = {
        "invoice": Invoice,
        "quote": Quote,
        "ticket": Ticket,
        "deal": Deal,
        "contract": Contract,
        "credit_note": CreditNote,
    }
    named = [subject] if subject else []
    for key in ("contact", *models):
        try:
            named.append((key, uuid.UUID(str(payload.get(f"{key}_id")))))
        except ValueError:
            continue
    for kind, row_id in named:
        if kind == "contact":
            return row_id
        if kind in models and (row := await session.get(models[kind], row_id)) is not None:
            if kind == "credit_note":
                row = await session.get(Invoice, row.invoice_id)
            if row is not None and row.contact_id:
                return uuid.UUID(str(row.contact_id))
    return None


async def _new_customer(session: AsyncSession, payload: dict[str, Any], subject: tuple[str, uuid.UUID] | None) -> bool:
    from projectx.spine.twin.models import Payment

    contact_id = await customer_of(session, payload, subject)
    if contact_id is None:
        return False
    paid = select(Payment.id).where(Payment.contact_id == contact_id, Payment.status == "succeeded").limit(1)
    return await session.scalar(paid) is None


# ---------------------------------------------------------------- shadow mode


async def drafted(
    session: AsyncSession, action_type: str, subject: tuple[str, uuid.UUID] | None, payload: dict[str, Any]
) -> Decision | None:
    """The shadow draft already made for this, so a daily check doesn't draft the same thing every day."""
    rows = (
        await session.execute(
            select(Decision)
            .where(Decision.kind == "shadow", Decision.action_type == action_type, Decision.result.is_(None))
            .order_by(Decision.created_at.desc())
            .limit(200)
        )
    ).scalars()
    for d in rows:
        if subject is not None and (d.subject_type, d.subject_id) == subject:
            return d
        if subject is None and d.payload == payload:
            return d
    return None


async def mark(
    session: AsyncSession,
    d: Decision,
    *,
    right: bool,
    by: str,
    actor: Actor,
    instead: dict[str, Any] | None = None,
    reason_code: str | None = None,
    note: str | None = None,
) -> Decision:
    """Grade a shadow draft. A wrong one becomes a test case and a lesson before the next draft."""
    from projectx.spine.memory.service import remember

    if d.kind != "shadow":
        raise NotFound("That isn't something from a trial period")
    if d.result is not None:
        raise Conflict("You have already said whether this one was right")
    d.result = {"right": right, "by": by}
    d.reason_code, d.note, d.decided_at = reason_code, note, utcnow()
    if not right:
        before, after = cases.changed(d.payload, instead or {})
        await cases.keep(
            session, d, "shadow", before=before if after else None, after=after, reason_code=reason_code, note=note
        )
        if note or reason_code:
            await remember(
                session,
                d.business_id,
                shelf="cases",
                kind="decision_rejected",
                action_type=d.action_type,
                title=f"Wrong while on trial: {d.title}",
                lesson=note or (reason_code or "").replace("_", " "),
                situation={"decision_id": str(d.id), "payload_keys": sorted(d.payload)},
                outcome={"reason_code": reason_code},
                tags=[d.action_type, reason_code or "other"],
            )
    await append(
        session,
        business_id=d.business_id,
        type="spine.shadow.marked",
        actor=actor,
        data={"decision_id": str(d.id), "action_type": d.action_type, "right": right, "by": by},
    )
    return d


async def compare(session: AsyncSession, done: Decision) -> None:
    """A person is doing something a shadow draft covers: their version grades it."""
    if done.subject_id is None or done.subject_type is None:
        return
    draft = await drafted(session, done.action_type, (done.subject_type, done.subject_id), done.payload)
    if draft is None or draft.id == done.id:
        return
    _, after = cases.changed(draft.payload, done.payload)
    await mark(session, draft, right=not after, by="match", actor=SYSTEM, instead=done.payload)


async def marks(session: AsyncSession, pack: Pack, since: datetime | None) -> dict[str, int]:
    keys = [a.key for a in pack.actions()]
    q = select(Decision.result).where(Decision.kind == "shadow", Decision.action_type.in_(keys))
    if since is not None:
        q = q.where(Decision.created_at >= since)
    results = list((await session.execute(q)).scalars())
    graded = [r for r in results if r is not None]
    return {"drafts": len(results), "graded": len(graded), "right": sum(1 for r in graded if r.get("right"))}


# ---------------------------------------------------------------- agreeing and changing


@dataclass(frozen=True)
class Terms:
    """What is asked for one pack. `None` keeps what is there (or the default, the first time)."""

    pack: str
    mode: str | None = None
    limit_minor: int | None = None
    no_limit: bool = False
    limits: dict[str, int] | None = None
    new_customer_asks: bool | None = None
    first: str | None = None  # founder | team | projectx
    first_assignee_id: uuid.UUID | None = None
    then: str | None = None
    then_assignee_id: uuid.UUID | None = None
    after_hours: int | None = None
    changed: frozenset[str] = field(default_factory=frozenset)


async def _earned_alone(session: AsyncSession, business_id: uuid.UUID, pack: Pack) -> bool:
    """Has any of its actions earned working without a yes each time?"""
    levels = dict(
        (
            await session.execute(
                select(AutonomyState.action_type, AutonomyState.level).where(AutonomyState.business_id == business_id)
            )
        )
        .tuples()
        .all()
    )
    return any(levels.get(a.key, int(a.default_level)) >= Level.RUN_AND_TELL for a in pack.actions())


async def running(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> set[str]:
    """The packs this business really uses: something of theirs ran in the last 60 days."""
    used = (
        await session.execute(
            select(Decision.action_type)
            .where(
                Decision.business_id == business_id,
                Decision.status.in_(("executed", "done")),
                Decision.executed_at >= now - timedelta(days=CLEAN_DAYS),
            )
            .distinct()
        )
    ).scalars()
    found = {a.pack for key in used if (a := get_action(key)) is not None and a.pack}
    return found & set(acting_packs())


async def suggestion(session: AsyncSession, business_id: uuid.UUID) -> list[dict[str, Any]]:
    """The first contract, filled in: the cash loop in shadow mode, and what already runs, as it runs today."""
    policy, used = await get_policy(session, business_id), await running(session, business_id, utcnow())
    out = []
    for key, pack in acting_packs().items():
        if key not in used and key not in CASH_LOOP:
            continue
        alone = key in used and await _earned_alone(session, business_id, pack)
        out.append(
            {
                "pack": key,
                "title": pack.title,
                "mode": "exception" if alone else "approve" if key in used else "shadow",
                "limit_minor": policy.per_action_limit_minor,
                "currency": policy.currency,
                "new_customer_asks": True,
                "first": "founder",
                "why": "You already use it here." if key in used else "Part of selling and getting paid.",
            }
        )
    return out


async def agree(
    session: AsyncSession, business_id: uuid.UUID, wanted: list[Terms], user_id: uuid.UUID
) -> ActivationContract:
    """The first agreement. Packs it doesn't name are off from here on."""
    if await current(session, business_id) is not None:
        raise Conflict("You have agreed already; change the skills one by one")
    if not wanted:
        raise ValidationFailed("Pick at least one skill to start with")
    now = utcnow()
    allowed = set(CASH_LOOP) | await running(session, business_id, now)
    if extra := sorted({w.pack for w in wanted} - allowed):
        names = ", ".join(_pack(key).title for key in extra)
        raise ValidationFailed(
            f"Start with selling and getting paid, and what you already use here. {names} can follow once that "
            "runs well.",
            code="start_small",
        )
    for want in wanted:
        rule = PackRule(business_id=business_id, pack=want.pack, mode="off", limits={}, new_customer_asks=True)
        rule.limit_minor, rule.after_hours = (await get_policy(session, business_id)).per_action_limit_minor, 24
        session.add(rule)
        await _apply(session, rule, want, want.mode or "shadow", user_id, now)
    await session.flush()
    return await _write(session, business_id, user_id, "agreed", [w.pack for w in wanted])


async def change(session: AsyncSession, business_id: uuid.UUID, want: Terms, user_id: uuid.UUID) -> ActivationContract:
    """Change one pack. Tightening works at once; starting a new pack waits for the last one to be clean."""
    if await current(session, business_id) is None:
        raise Conflict("Nothing is agreed yet; agree the first set")
    pack, now = _pack(want.pack), utcnow()
    rule = await session.get(PackRule, (business_id, want.pack), with_for_update=True)
    mode = want.mode or (rule.mode if rule else "shadow")
    if rule is None or rule.started_at is None:
        await _may_start(session, business_id, pack, now)
    if rule is None:
        policy = await get_policy(session, business_id)
        rule = PackRule(business_id=business_id, pack=want.pack, mode="off", limits={}, new_customer_asks=True)
        rule.limit_minor, rule.after_hours = policy.per_action_limit_minor, 24
        session.add(rule)
    before = (MODES.index(rule.mode), rule.limit_minor, rule.new_customer_asks)
    was_off = rule.mode == "off"
    await _apply(session, rule, want, mode, user_id, now)
    after = (MODES.index(rule.mode), rule.limit_minor, rule.new_customer_asks)
    await session.flush()
    kind = "stopped" if mode == "off" else "started" if was_off else _direction(before, after)
    return await _write(session, business_id, user_id, kind, [want.pack])


def _direction(before: tuple[int, int | None, bool], after: tuple[int, int | None, bool]) -> str:
    more = after[0] > before[0] or (before[2] and not after[2])
    if before[1] is not None:
        more = more or after[1] is None or after[1] > before[1]
    return "loosened" if more else "tightened"


async def _apply(
    session: AsyncSession, rule: PackRule, want: Terms, mode: str, user_id: uuid.UUID, now: datetime
) -> None:
    from projectx.spine.bench import service as bench

    pack = _pack(want.pack)
    if mode not in MODES:
        raise ValidationFailed("Pick off, on trial, asks each time, or alone within limits")
    if mode == "exception" and rule.mode != "exception" and not await _earned_alone(session, rule.business_id, pack):
        threshold = (await get_policy(session, rule.business_id)).promotion_threshold
        raise ValidationFailed(
            f"{pack.title} hasn't earned that yet: it takes {threshold} in a row without a change or a no. You'll be "
            "asked when it gets there.",
            code="not_earned",
        )
    if mode == "shadow" and rule.mode != "shadow":
        rule.shadow_until, rule.live_since = now + timedelta(days=SHADOW_DAYS), None
    if mode in ("approve", "exception") and rule.live_since is None:
        rule.live_since, rule.shadow_until = now, None
    if mode != "off" and rule.started_at is None:
        rule.started_at = now
    rule.mode = mode
    if want.no_limit:
        rule.limit_minor = None
    elif want.limit_minor is not None:
        rule.limit_minor = want.limit_minor
    if want.limits is not None:
        keys = {a.key for a in pack.actions()}
        if unknown := sorted(set(want.limits) - keys):
            raise ValidationFailed(f"{pack.title} can't do {unknown[0]}")
        rule.limits = dict(want.limits)
    if want.new_customer_asks is not None:
        rule.new_customer_asks = want.new_customer_asks
    if want.first is not None:
        await bench.set_rule(session, rule.business_id, want.pack, want.first, want.first_assignee_id, user_id)
    if want.then is not None:
        if want.then == "team":
            await bench._require_team_member(session, rule.business_id, want.then_assignee_id)
        elif want.then not in ("founder", "projectx"):
            raise ValidationFailed("It can go on to you, someone on your team, or one of our people")
        rule.then_handler = want.then
        rule.then_assignee_id = want.then_assignee_id if want.then == "team" else None
    if want.after_hours is not None:
        rule.after_hours = want.after_hours


async def _write(
    session: AsyncSession, business_id: uuid.UUID, user_id: uuid.UUID, change: str, packs: list[str]
) -> ActivationContract:
    before = await current(session, business_id)
    contract = ActivationContract(
        business_id=business_id,
        version=(before.version if before else 0) + 1,
        terms={
            key: await terms_view(session, rule) for key, rule in sorted((await rules(session, business_id)).items())
        },
        agreed_by=user_id,
        agreed_at=utcnow(),
        change=f"{change}: {', '.join(packs)}",
    )
    session.add(contract)
    await session.flush()
    await append(
        session,
        business_id=business_id,
        type="spine.contract.changed",
        actor=Actor.user(user_id),
        data={"version": contract.version, "packs": packs, "change": change},
    )
    return contract


# ---------------------------------------------------------------- one pack at a time


async def clean_days(session: AsyncSession, rule: PackRule, now: datetime) -> int:
    """Days of real work since it went live or last went wrong (something failed, was undone or became an incident)."""
    from projectx.spine.incidents import Incident

    if rule.live_since is None:
        return 0
    keys = [a.key for a in _pack(rule.pack).actions()]
    failed = await session.scalar(
        select(func.max(Decision.updated_at)).where(
            Decision.action_type.in_(keys), Decision.status.in_(("failed", "undone"))
        )
    )
    incident = await session.scalar(select(func.max(Incident.occurred_at)).where(Incident.action_type.in_(keys)))
    since = max(t for t in (rule.live_since, failed, incident) if t is not None)
    return max(0, (now - since).days)


async def _may_start(session: AsyncSession, business_id: uuid.UUID, pack: Pack, now: datetime) -> None:
    on = [r for r in (await rules(session, business_id)).values() if r.mode != "off" and r.started_at]
    if not on:
        return
    latest = max(r.started_at for r in on if r.started_at)
    for rule in (r for r in on if r.started_at == latest):
        if (days := await clean_days(session, rule, now)) < CLEAN_DAYS:
            raise ValidationFailed(
                f"{pack.title} can start once {_pack(rule.pack).title} has gone {CLEAN_DAYS} days without a mistake. "
                f"It has {days} so far.",
                code="last_pack_not_clean",
            )


# ---------------------------------------------------------------- moving up


async def advance(session: AsyncSession, business_id: uuid.UUID, pack: str, user_id: uuid.UUID) -> None:
    """The founder's yes on the card after shadow mode."""
    membership = await session.get(Membership, (user_id, business_id))
    if membership is None or not role_at_least(membership.role, "owner"):
        raise Forbidden("Only an owner changes what was agreed")
    await change(session, business_id, Terms(pack=pack, mode="approve"), user_id)


async def stay_in_shadow(session: AsyncSession, business_id: uuid.UUID, pack: str) -> None:
    rule = await session.get(PackRule, (business_id, pack), with_for_update=True)
    if rule is not None and rule.mode == "shadow":
        rule.shadow_until = utcnow() + timedelta(days=SHADOW_DAYS)


async def on_promoted(session: AsyncSession, business_id: uuid.UUID, action_type: str, user_id: uuid.UUID) -> None:
    """The founder let an action run alone after its clean record: its pack now works by exception."""
    action = get_action(action_type)
    if action is None or action.pack not in acting_packs():
        return
    rule = await session.get(PackRule, (business_id, action.pack), with_for_update=True)
    state = await session.get(AutonomyState, (business_id, action_type))
    if rule is not None and rule.mode == "approve" and state is not None and state.level >= Level.RUN_AND_TELL:
        rule.mode = "exception"
        await session.flush()
        await _write(session, business_id, user_id, "loosened", [rule.pack])


async def _shadow_over(session: AsyncSession, rule: PackRule, now: datetime) -> None:
    """After 14 days: the marks, and the founder decides. A poor or thin record gets another week first."""
    pack = _pack(rule.pack)
    open_card = await session.scalar(
        select(Decision.id).where(
            Decision.kind == "activation", Decision.status == "pending", Decision.payload["pack"].astext == rule.pack
        )
    )
    if open_card is not None:
        return
    began = (rule.shadow_until or now) - timedelta(days=SHADOW_DAYS)
    got = await marks(session, pack, min(began, rule.started_at or began))
    good = got["graded"] >= ENOUGH_MARKS and got["right"] >= GOOD_SHARE * got["graded"]
    if not good and got["drafts"] > 0:
        rule.shadow_until = now + timedelta(days=7)
        thin = got["graded"] < ENOUGH_MARKS
        await notify(
            session,
            rule.business_id,
            kind="activation.shadow_longer",
            title=f"{pack.title} stays on trial another week",
            body=(
                f"You graded {got['graded']} of {got['drafts']} drafts; {ENOUGH_MARKS} are enough to judge it."
                if thin
                else f"{got['right']} of {got['graded']} drafts were right. It needs 9 in 10."
            ),
            link="/activation/shadow",
        )
        return
    summary = (
        f"On trial it was right {got['right']} out of {got['graded']} times."
        if got["drafts"]
        else "Nothing came up for it during the trial, so there is no record to judge it by."
    )
    card = Decision(
        business_id=rule.business_id,
        action_type="spine.activation",
        kind="activation",
        status="pending",
        level=int(Level.ASK_FIRST),
        title=f"Let {pack.title} start, asking you each time?",
        summary=summary,
        why_now=f"Its {SHADOW_DAYS} days on trial are over.",
        if_no="It stays on trial for another 14 days.",
        undo="You can put it back on trial or switch it off at any time.",
        payload={"pack": rule.pack},
        reasons=[],
        requested_by="spine.activation",
        priority=55,
    )
    session.add(card)
    await session.flush()
    await notify(
        session, rule.business_id, kind="decision.pending", title=card.title, body=summary, link=f"/decisions/{card.id}"
    )


async def _remind_to_grade(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> None:
    """Once a day at most: new drafts to look at."""
    last = await session.scalar(
        select(func.max(Notification.created_at)).where(Notification.kind == "activation.shadow")
    )
    if last is not None and last > now - timedelta(days=1):
        return
    q = select(Decision.title).where(Decision.kind == "shadow", Decision.result.is_(None))
    if last is not None:
        q = q.where(Decision.created_at > last)
    titles = list((await session.execute(q.order_by(Decision.created_at.desc()).limit(50))).scalars())
    if titles:
        more = f" and {len(titles) - 3} more" if len(titles) > 3 else ""
        await notify(
            session,
            business_id,
            kind="activation.shadow",
            title=f"On trial: {len(titles)} draft{'s' if len(titles) != 1 else ''} to grade",
            body=f"Nothing was sent. It would have done this: {'; '.join(titles[:3])}{more}.",
            link="/activation/shadow",
        )


async def _hand_on(session: AsyncSession, rule: PackRule, now: datetime) -> int:
    """Nobody answered in the agreed time: it goes to the next person in line, once."""
    from projectx.spine.bench import service as bench
    from projectx.spine.bench.models import HelpItem

    if rule.then_handler is None:
        return 0
    waiting = (
        await session.execute(
            select(HelpItem)
            .where(
                HelpItem.pack == rule.pack,
                HelpItem.status == "open",
                HelpItem.routed_by != "escalated",
                HelpItem.updated_at < now - timedelta(hours=rule.after_hours),
            )
            .with_for_update()
        )
    ).scalars()
    moved = 0
    for item in waiting:
        if (item.handler, item.assignee_id) == (rule.then_handler, rule.then_assignee_id):
            continue
        await bench.route(session, item, rule.then_handler, rule.then_assignee_id, routed_by="escalated", actor=SYSTEM)
        moved += 1
    return moved


@periodic("spine.activation.hourly", every=timedelta(hours=1))
async def hourly(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        ids = (await session.execute(select(Business.id).where(Business.status == "active"))).scalars().all()
    for business_id in ids:
        await look(services, business_id, now)


async def look(services: Services, business_id: uuid.UUID, now: datetime) -> None:
    async with services.db.tenant(business_id) as session:
        agreed = list((await rules(session, business_id)).values())
        for rule in agreed:
            if rule.mode == "shadow" and rule.shadow_until is not None and rule.shadow_until <= now:
                await _shadow_over(session, rule, now)
            await _hand_on(session, rule, now)
        if any(r.mode == "shadow" for r in agreed):
            await _remind_to_grade(session, business_id, now)


# ---------------------------------------------------------------- reading it


async def terms_view(session: AsyncSession, rule: PackRule) -> dict[str, Any]:
    from projectx.spine.bench.models import HelpRule

    first = await session.scalar(
        select(HelpRule).where(HelpRule.business_id == rule.business_id, HelpRule.scope == rule.pack)
    )
    return {
        "mode": rule.mode,
        "limit_minor": rule.limit_minor,
        "limits": rule.limits,
        "new_customer_asks": rule.new_customer_asks,
        "asks": {
            "first": first.handler if first else "founder",
            "first_assignee_id": str(first.assignee_id) if first and first.assignee_id else None,
            "then": rule.then_handler,
            "then_assignee_id": str(rule.then_assignee_id) if rule.then_assignee_id else None,
            "after_hours": rule.after_hours,
        },
    }


async def view(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    contract, now = await current(session, business_id), utcnow()
    if contract is None:
        return {
            "agreed": False,
            "until_then": "The AI follows your money limits, and does alone only what each kind of work has earned.",
            "suggestion": await suggestion(session, business_id),
        }
    have, items = await rules(session, business_id), []
    for key, pack in acting_packs().items():
        rule = have.get(key)
        item: dict[str, Any] = {
            "pack": key,
            "title": pack.title,
            "department": pack.module,
            "actions": [a.key for a in pack.actions()],
            "licensed_expert": pack.handshake,
            "mode": rule.mode if rule else "off",
        }
        if rule is not None:
            item |= await terms_view(session, rule)
            item["clean_days"] = await clean_days(session, rule, now)
            item["earned_by_exception"] = await _earned_alone(session, business_id, pack)
            if rule.mode == "shadow":
                until = rule.shadow_until.isoformat() if rule.shadow_until else None
                item["shadow"] = {"until": until, **await marks(session, pack, rule.started_at)}
        items.append(item)
    policy = await get_policy(session, business_id)
    return {
        "agreed": True,
        "version": contract.version,
        "agreed_at": contract.agreed_at.isoformat(),
        "currency": policy.currency,
        "clean_days_needed": CLEAN_DAYS,
        "packs": items,
    }
