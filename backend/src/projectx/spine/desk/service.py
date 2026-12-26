"""The professional desk: licensed people step in where the law or the stakes need one (blueprint section 10).

Tiers: 1 review (a professional checks and signs one item), 2 managed (owns sign-off for a pack each month),
3 takeover (runs a matter end to end). The seven-step handshake:

1. Trigger: the founder asks; or, by the founder's rules, an action needs a licensed signature, an amount passes a
   limit, or the agent's confidence is low. A triggered case is sent to the desk by itself and its action waits.
2. Packet: the case file is assembled for them: facts, documents, the draft, open questions.
3. Accept: a verified professional of the right kind accepts, with a promised response time. If they quote their
   own fee, nothing starts until the founder accepts the quote. Past the promised time, the case goes back to
   the queue and the miss counts against them.
4. Work: every note and edit is logged. Under tier 2 or 3 they may also propose actions; the policy engine still
   sorts each one and the founder still owns every one-way door.
5. Sign-off: recorded with their name and licence number.
6. Hand back: the held action can now be approved; once it runs, its result is stored on the case as proof.
7. Learn: their edits become cases in memory, and the business rates them.

Tier 2 (managed) is an engagement: the professional owns sign-off for one pack, and every new case of their kind
goes straight to them until either side ends it. The platform's own software fee (zero unless set) is recorded
in `platform_charges`, apart from the professional's fee, which they bill themselves.

The professional sees only the queue's kind, tier and country until they accept; after that, only the
packet, never the rest of the business.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from html import escape
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.spine.desk.models import KINDS, TIERS, DeskQueueItem, DeskRequest, PlatformCharge, Professional
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.memory.service import remember
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from projectx.services import Services

ACTION_KIND = {"finance.file_tax": "tax", "people.approve_payroll": "payroll", "legal.send_demand_letter": "legal"}
# Who stands by, per module (blueprint §10), when a rule fires for an action with no kind of its own.
MODULE_KIND = {
    "finance": "accounting",
    "people": "hr",
    "legal": "legal",
    "product": "engineering",
    "gtm": "design",
    "ops": "accounting",
    "strategy": "accounting",
}
# What a professional under tier 2 or 3 may propose: actions of these modules only.
KIND_MODULES = {
    "accounting": ("finance",),
    "tax": ("finance",),
    "payroll": ("people", "finance"),
    "legal": ("legal",),
    "hr": ("people",),
    "design": ("gtm",),
    "web": ("product",),
    "engineering": ("product",),
    "security": ("product",),
}
FEE_KIND = {1: "desk_review", 2: "desk_managed", 3: "desk_takeover"}


class DeskChanged(EventData):
    request_id: str
    step: str  # requested | accepted | worked | signed_off | returned | rated | cancelled
    kind: str
    tier: int


register_event("spine.desk.changed", "A professional-desk request moved a step", DeskChanged)


async def _event(session: AsyncSession, r: DeskRequest, step: str, actor: Actor) -> None:
    await append(
        session,
        business_id=r.business_id,
        type="spine.desk.changed",
        actor=actor,
        subject=("desk_request", r.id),
        data={"request_id": str(r.id), "step": step, "kind": r.kind, "tier": r.tier},
    )


def desk_settings(business: Business) -> dict[str, Any]:
    """require: action type -> kind that must sign. amount_over_minor / confidence_below: send a case to the desk by
    itself when an action's amount is above, or the agent's confidence below, the founder's line (off when None)."""
    return {
        "require": {},
        "amount_over_minor": None,
        "confidence_below": None,
        **((business.settings or {}).get("desk") or {}),
    }


def fee_cents(settings: Any, tier: int) -> int:
    return int(
        {
            1: settings.desk_fee_review_usd_cents,
            2: settings.desk_fee_managed_usd_cents,
            3: settings.desk_fee_takeover_usd_cents,
        }[tier]
    )


def kind_for(business: Business, action_type: str) -> str | None:
    from projectx.spine.policy.actions import get_action

    required = desk_settings(business)["require"].get(action_type)
    if required:
        return str(required)
    if action_type in ACTION_KIND:
        return ACTION_KIND[action_type]
    action = get_action(action_type)
    return MODULE_KIND.get(action.module) if action else None


async def charge(
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    kind: str,
    ref_type: str,
    ref_id: uuid.UUID,
    cents: int,
    period: str = "",
    note: str = "",
    currency: str = "USD",
) -> bool:
    """Record a platform charge once (the same ref and period never charge twice). Zero records nothing."""
    if cents <= 0:
        return False
    res = await session.execute(
        insert(PlatformCharge)
        .values(
            business_id=business_id,
            kind=kind,
            ref_type=ref_type,
            ref_id=ref_id,
            period=period,
            amount_minor=cents,
            currency=currency,
            note=note[:500],
        )
        .on_conflict_do_nothing(
            index_elements=[
                PlatformCharge.business_id,
                PlatformCharge.kind,
                PlatformCharge.ref_id,
                PlatformCharge.period,
            ]
        )
        .returning(PlatformCharge.id)
    )
    return res.scalar_one_or_none() is not None


# ---------------------------------------------------------------- 1 and 2: trigger and packet


async def request(
    session: AsyncSession,
    business: Business,
    *,
    tier: int,
    kind: str,
    title: str,
    facts: str = "",
    questions: list[str] | None = None,
    draft: str = "",
    documents: list[dict[str, Any]] | None = None,
    decision_id: uuid.UUID | None = None,
    trigger: str = "founder",
    user_id: uuid.UUID | None = None,
    pack: str | None = None,
) -> DeskRequest:
    from projectx.spine.decisions.models import Decision

    if tier == 2 and not pack:
        raise ValidationFailed("A managed engagement names the pack the professional owns, e.g. finance.books")
    if tier not in TIERS:
        raise ValidationFailed("Tier is 1 (review), 2 (managed) or 3 (takeover)")
    if kind not in KINDS:
        raise ValidationFailed(f"Kind is one of: {', '.join(KINDS)}")
    packet: dict[str, Any] = {
        "facts": facts,
        "questions": questions or [],
        "draft": draft,
        "documents": documents or [],
    }
    if decision_id is not None:
        d = await session.get(Decision, decision_id)
        if d is None:
            raise NotFound("Decision not found")
        packet["action"] = {
            "type": d.action_type,
            "title": d.title,
            "summary": d.summary,
            "payload": d.payload,
            "preview": d.preview,
            "amount_minor": d.cost_minor,
            "currency": d.currency,
        }
        if not draft:
            packet["draft"] = d.summary
    r = DeskRequest(
        business_id=business.id,
        tier=tier,
        kind=kind,
        title=title[:200],
        trigger=trigger,
        packet=packet,
        decision_id=decision_id,
        requested_by=user_id,
        pack=pack if tier == 2 else None,
    )
    session.add(r)
    await session.flush()
    item = DeskQueueItem(
        request_id=r.id,
        business_id=business.id,
        kind=kind,
        tier=tier,
        country=(business.country or "XX")[:2],
        created_at=utcnow(),
    )
    session.add(item)
    await _event(session, r, "requested", Actor.user(user_id) if user_id else Actor.system("desk"))
    if tier == 1:
        await _route_to_engagement(session, r, item)
    return r


async def _route_to_engagement(session: AsyncSession, r: DeskRequest, item: DeskQueueItem) -> None:
    """A professional who owns this kind of work for the business (tier 2) gets the case directly."""
    eng = await session.scalar(
        select(DeskRequest)
        .where(DeskRequest.tier == 2, DeskRequest.status == "accepted", DeskRequest.kind == r.kind)
        .order_by(DeskRequest.accepted_at)
        .limit(1)
    )
    if eng is None or eng.professional_id is None:
        return
    p = await session.get(Professional, eng.professional_id)
    if p is None or p.status != "verified":
        return
    now = utcnow()
    r.status, r.professional_id, r.professional_name, r.parent_id = "accepted", p.id, p.name, eng.id
    r.accepted_at, r.respond_by = now, now + timedelta(hours=p.response_hours)
    item.status, item.professional_id, item.respond_by = "taken", p.id, r.respond_by
    await _event(session, r, "accepted", Actor.system("desk"))
    await notify(
        session,
        r.business_id,
        kind="desk.accepted",
        title=f"{p.name} has “{r.title}”",
        body=f"Sent straight to your {p.kind} professional; they'll respond by {r.respond_by:%d %b %H:%M} UTC.",
        link=f"/desk/{r.id}",
    )


async def auto_trigger(
    session: AsyncSession, business: Business, decision: Any, confidence: float | None
) -> DeskRequest | None:
    """Step 1 by rule: a held action that needs a licence, passes the amount line, or comes with low confidence is
    sent to the desk by itself, with its packet, and waits for the signature."""
    if str(decision.requested_by).startswith("desk."):
        return None  # proposed by a professional: they sign it themselves
    s = desk_settings(business)
    trigger, why = None, ""
    if decision.action_type in s["require"]:
        trigger, why = "licence", "Your rules say this needs a licensed signature."
    elif s["amount_over_minor"] is not None and (decision.cost_minor or 0) > int(s["amount_over_minor"]):
        trigger, why = "amount", "The amount is above the line you set for a professional's review."
    elif s["confidence_below"] is not None and confidence is not None and confidence < float(s["confidence_below"]):
        trigger, why = "low_confidence", f"The agent is only {confidence:.0%} confident in this."
    if trigger is None:
        return None
    kind = kind_for(business, decision.action_type)
    if kind is None:
        return None
    existing = await session.scalar(
        select(DeskRequest.id).where(DeskRequest.decision_id == decision.id, DeskRequest.status != "cancelled")
    )
    if existing is not None:
        return None
    r = await request(
        session,
        business,
        tier=1,
        kind=kind,
        title=f"Review: {decision.title}",
        questions=[why],
        decision_id=decision.id,
        trigger=trigger,
    )
    await notify(
        session,
        business.id,
        kind="desk.requested",
        title=f"Sent to a {kind} professional: {decision.title}",
        body=f"{why} It can be approved once signed. Cancel the desk request to decide without one.",
        link=f"/desk/{r.id}",
    )
    return r


async def require_sign_off(session: AsyncSession, business: Business, decision: Any) -> None:
    """Called before a decision is approved: some actions wait for a professional's signature first."""
    kind = desk_settings(business)["require"].get(decision.action_type)
    if not kind:
        held = await session.scalar(
            select(DeskRequest.kind).where(
                DeskRequest.decision_id == decision.id,
                DeskRequest.trigger != "founder",
                DeskRequest.status.not_in(("cancelled", "signed_off", "filed")),
            )
        )
        if held is None:
            return
        kind = held
    signed = await session.scalar(
        select(DeskRequest.id).where(
            DeskRequest.decision_id == decision.id, DeskRequest.status.in_(("signed_off", "filed"))
        )
    )
    if signed is None:
        raise Conflict(
            f"This needs a {kind} professional's sign-off first. Send it to the desk.", code="needs_professional"
        )


# ---------------------------------------------------------------- the professional's side


# ---------------------------------------------------------------- telling professionals


async def tell(session: AsyncSession, settings: Any, p: Professional, subject: str, text: str) -> None:
    """An email to a professional: that something waits for them, never what it is about. The case stays behind
    their sign-in."""
    from projectx.spine.identity.models import User
    from projectx.spine.lifecycle import queue_email

    user = await session.get(User, p.user_id)
    if user is None:
        return
    link = f"{settings.web_url}/desk/cases"
    html = "".join(f"<p>{escape(part)}</p>" for part in (f"Hello {p.name},", text))
    await queue_email(
        session,
        to=user.email,
        subject=subject,
        text=f"Hello {p.name},\n\n{text}\n\n{link}\n",
        html=f'{html}<p><a href="{escape(link)}">Open your cases</a></p>',
    )


async def tell_new_cases(session: AsyncSession, settings: Any, now: datetime) -> int:
    """Cases nobody has taken yet: a checked professional of that kind and country hears of them once a day at most."""
    people = await session.scalars(
        select(Professional)
        .where(
            Professional.status == "verified",
            or_(Professional.told_at.is_(None), Professional.told_at < now - timedelta(days=1)),
            select(DeskQueueItem.request_id)
            .where(
                DeskQueueItem.status == "open",
                DeskQueueItem.kind == Professional.kind,
                DeskQueueItem.country == Professional.country,
                DeskQueueItem.created_at > func.coalesce(Professional.told_at, now - timedelta(days=7)),
            )
            .exists(),
        )
        .limit(200)
        .with_for_update(skip_locked=True)
    )
    told = 0
    for p in people:
        p.told_at = now
        await tell(session, settings, p, "A new case you could take", "A business asked for someone like you.")
        told += 1
    return told


async def stop(services: Services, professional_id: uuid.UUID, reason: str) -> Professional:
    """Our staff turn a licence down, or stop someone who was checked before. They see no case from then on, and what
    they had taken goes back to the queue for someone else."""
    async with services.db.session() as glob:
        p = await glob.get(Professional, professional_id, with_for_update=True)
        if p is None:
            raise NotFound("Professional not found")
        if p.status == "suspended":
            raise Conflict("They are stopped already")
        new, p.status = p.status == "pending", "suspended"
        items = await glob.scalars(
            select(DeskQueueItem)
            .where(DeskQueueItem.status == "taken", DeskQueueItem.professional_id == p.id)
            .with_for_update()
        )
        back = []
        for item in items:
            back.append((item.business_id, item.request_id))
            item.status, item.professional_id, item.respond_by = "open", None, None
        what = "We could not confirm your licence" if new else "You can't take cases for now"
        await tell(glob, services.settings, p, what, f"{what}: {reason.strip()}")
        await glob.flush()
        glob.expunge(p)
    for business_id, request_id in back:
        async with services.db.tenant(business_id) as session:
            r = await session.get(DeskRequest, request_id, with_for_update=True)
            if r is None or r.status not in ("accepted", "quoted"):
                continue
            _reopen(r, f"{p.name} no longer takes cases here")
            await _event(session, r, "lapsed", Actor.system("desk"))
            await notify(
                session,
                business_id,
                kind="desk.lapsed",
                level="warning",
                title=f"Back in the queue: {r.title}",
                body=f"{p.name} no longer takes cases here, so another professional can take it. Notes are kept.",
                link=f"/desk/{r.id}",
            )
    return p


def _reopen(r: DeskRequest, note: str) -> None:
    r.status, r.professional_id, r.professional_name, r.parent_id = "open", None, None, None
    r.accepted_at = r.respond_by = None
    r.quote_minor = r.quote_currency = r.quote_note = None
    r.work_log = [*r.work_log, {"at": utcnow().isoformat(), "by": "desk", "note": note}]


async def professional_for(session: AsyncSession, user_id: uuid.UUID, *, verified: bool = True) -> Professional:
    p = await session.scalar(select(Professional).where(Professional.user_id == user_id))
    if p is None:
        raise Forbidden("You're not on the professional desk", code="not_a_professional")
    if verified and p.status != "verified":
        raise Forbidden("Your desk profile isn't verified yet", code="professional_unverified")
    return p


async def queue(session: AsyncSession, p: Professional) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(DeskQueueItem, Business.currency)
            .join(Business, Business.id == DeskQueueItem.business_id)
            .where(DeskQueueItem.status == "open", DeskQueueItem.kind == p.kind, DeskQueueItem.country == p.country)
            .order_by(DeskQueueItem.created_at)
        )
    ).tuples()
    return [
        {
            "request_id": str(q.request_id),
            "business_id": str(q.business_id),
            "kind": q.kind,
            "tier": q.tier,
            "tier_name": TIERS[q.tier],
            "waiting_since": q.created_at.isoformat(),
            "currency": currency,  # what a quote for it is written in
        }
        for q, currency in rows
    ]


async def accept(
    services: Services,
    p: Professional,
    business_id: uuid.UUID,
    request_id: uuid.UUID,
    *,
    quote_minor: int | None = None,
    quote_note: str = "",
) -> DeskRequest:
    """Take a case. With a quote (their own fee), it waits for the founder to accept the quote first."""
    if quote_minor is not None and quote_minor < 0:
        raise ValidationFailed("A quote can't be negative")
    quoted = quote_minor is not None and quote_minor > 0
    async with services.db.session() as session:
        item = await session.get(DeskQueueItem, request_id, with_for_update=True)
        if item is None or item.business_id != business_id or item.kind != p.kind or item.country != p.country:
            raise NotFound("Request not found")
        if item.status != "open":
            raise Conflict("Someone else already took this one")
        item.status, item.professional_id = "taken", p.id
        now = utcnow()
        item.respond_by = None if quoted or item.tier == 2 else now + timedelta(hours=p.response_hours)
    async with services.db.tenant(business_id) as session:
        r = await session.get(DeskRequest, request_id, with_for_update=True)
        assert r is not None
        business = await session.get(Business, business_id)
        r.professional_id, r.professional_name = p.id, p.name
        if quoted:
            r.status = "quoted"
            r.quote_minor, r.quote_note = quote_minor, quote_note[:2000]
            r.quote_currency = business.currency if business else None
            await _event(session, r, "quoted", Actor.user(p.user_id))
            await notify(
                session,
                business_id,
                kind="desk.quoted",
                level="warning",
                title=f"{p.name} quotes for “{r.title}”",
                body=f"Their fee: {format_money(quote_minor or 0, r.quote_currency or 'USD')}, billed by them. "
                "Nothing starts until you accept the quote.",
                link=f"/desk/{r.id}",
            )
        else:
            _start(r, p)
            await _event(session, r, "accepted", Actor.user(p.user_id))
            await notify(
                session,
                business_id,
                kind="desk.accepted",
                title=f"{p.name} took “{r.title}”",
                body=_accepted_body(r, p),
                link=f"/desk/{r.id}",
            )
        await session.flush()
        session.expunge(r)
    return r


def _start(r: DeskRequest, p: Professional) -> None:
    r.status, r.accepted_at = "accepted", utcnow()
    r.respond_by = None if r.tier == 2 else r.accepted_at + timedelta(hours=p.response_hours)


def _accepted_body(r: DeskRequest, p: Professional) -> str:
    if r.tier == 2:
        return f"A {p.kind} professional now owns sign-off for {r.pack}. New {p.kind} cases go straight to them."
    assert r.respond_by is not None
    return f"A {p.kind} professional will respond by {r.respond_by:%d %b %H:%M} UTC."


async def decide_quote(
    services: Services, session: AsyncSession, r: DeskRequest, *, accept: bool, user_id: uuid.UUID
) -> None:
    """The founder accepts the professional's fee (work starts, the clock runs) or declines (back to the queue)."""
    if r.status != "quoted":
        raise Conflict(f"This request is {r.status}")
    async with services.db.session() as glob:
        p = await glob.get(Professional, r.professional_id)
        item = await glob.get(DeskQueueItem, r.id, with_for_update=True)
        if accept:
            assert p is not None
            _start(r, p)
            if item is not None:
                item.respond_by = r.respond_by
            await tell(glob, services.settings, p, "Your fee was accepted", "You can start now.")
            await _event(session, r, "quote_accepted", Actor.user(user_id))
            await notify(
                session, r.business_id, kind="desk.accepted", title=f"Started: {r.title}", body=_accepted_body(r, p)
            )
        else:
            if p is not None:
                await tell(glob, services.settings, p, "Your fee was not accepted", "The case went back to the queue.")
            r.status, r.professional_id, r.professional_name = "open", None, None
            r.quote_minor = r.quote_currency = r.quote_note = None
            if item is not None:
                item.status, item.professional_id, item.respond_by = "open", None, None
            await _event(session, r, "quote_declined", Actor.user(user_id))


async def mine(
    services: Services,
    p: Professional,
    business_id: uuid.UUID,
    request_id: uuid.UUID,
    session: AsyncSession | None = None,
) -> DeskRequest:
    async def load(s: AsyncSession) -> DeskRequest:
        r = await s.get(DeskRequest, request_id, with_for_update=True)
        if r is None or r.professional_id != p.id:
            raise NotFound("Request not found")
        return r

    if session is not None:
        return await load(session)
    async with services.db.tenant(business_id) as s:
        r = await load(s)
        s.expunge(r)
        return r


async def work(
    services: Services, p: Professional, business_id: uuid.UUID, request_id: uuid.UUID, *, note: str, draft: str | None
) -> DeskRequest:
    async with services.db.tenant(business_id) as session:
        r = await mine(services, p, business_id, request_id, session)
        if r.status != "accepted":
            raise Conflict(f"This request is {r.status}")
        entry: dict[str, Any] = {"at": utcnow().isoformat(), "by": p.name, "note": note[:4000]}
        if draft is not None and draft != r.packet.get("draft"):
            entry["edited_draft"] = True
            r.packet = {
                **r.packet,
                "draft": draft,
                "original_draft": r.packet.get("original_draft", r.packet.get("draft", "")),
            }
        r.work_log = [*r.work_log, entry]
        await _event(session, r, "worked", Actor.user(p.user_id))
        await session.flush()
        session.expunge(r)
    return r


async def sign_off(
    services: Services, p: Professional, business_id: uuid.UUID, request_id: uuid.UUID, *, note: str
) -> DeskRequest:
    async with services.db.tenant(business_id) as session:
        r = await mine(services, p, business_id, request_id, session)
        if r.status != "accepted":
            raise Conflict(f"This request is {r.status}")
        if r.tier == 2:
            raise Conflict("A managed engagement signs each case on its own; end the engagement to finish it")
        r.status, r.signed_off_at = "signed_off", utcnow()
        r.signer_name, r.signer_licence = p.name, p.licence_no
        r.final = str(r.packet.get("draft", ""))
        r.work_log = [*r.work_log, {"at": utcnow().isoformat(), "by": p.name, "note": note[:4000], "signed": True}]
        await _event(session, r, "signed_off", Actor.user(p.user_id))
        if r.parent_id is None:  # cases under a managed engagement are covered by its monthly fee
            await charge(
                session,
                business_id,
                kind=FEE_KIND[r.tier],
                ref_type="desk_request",
                ref_id=r.id,
                cents=fee_cents(services.settings, r.tier),
                note=f"{TIERS[r.tier]}: {r.title}",
            )
        original = r.packet.get("original_draft")
        if (original is not None and original != r.final) or any(e.get("note") for e in r.work_log):
            await remember(  # step 7: their corrections teach the agents
                session,
                business_id,
                shelf="cases",
                kind="professional_edit",
                title=f"{p.kind.title()} review: {r.title}",
                lesson=" ".join(e["note"] for e in r.work_log if e.get("note"))[:2000],
                situation={"kind": r.kind, "action": (r.packet.get("action") or {}).get("type")},
                outcome={"changed_draft": original is not None and original != r.final},
                tags=["desk", r.kind],
                action_type=(r.packet.get("action") or {}).get("type"),
                weight=2.0,
            )
        await notify(
            session,
            business_id,
            kind="desk.signed_off",
            level="success",
            title=f"Signed off: {r.title}",
            body=f"{p.name} (licence {p.licence_no}) signed it."
            + (" It can be approved now." if r.decision_id else ""),
            link=f"/decisions/{r.decision_id}" if r.decision_id else f"/desk/{r.id}",
        )
        await session.flush()
        session.expunge(r)
    await _close_queue(services, request_id)
    return r


async def hand_back(
    services: Services, p: Professional, business_id: uuid.UUID, request_id: uuid.UUID, *, reason: str
) -> DeskRequest:
    """The professional can't sign as it stands: back to the founder with what's needed."""
    async with services.db.tenant(business_id) as session:
        r = await mine(services, p, business_id, request_id, session)
        if r.status != "accepted":
            raise Conflict(f"This request is {r.status}")
        r.status, r.returned_reason = "returned", reason[:4000]
        await _event(session, r, "returned", Actor.user(p.user_id))
        await notify(
            session,
            business_id,
            kind="desk.returned",
            level="warning",
            title=f"Needs you: {r.title}",
            body=f"{p.name} needs more before signing: {reason[:300]}",
            link=f"/desk/{r.id}",
        )
        await session.flush()
        session.expunge(r)
    await _close_queue(services, request_id)
    return r


async def answer(
    services: Services,
    session: AsyncSession,
    r: DeskRequest,
    *,
    text: str,
    documents: list[dict[str, Any]],
    user_id: uuid.UUID,
) -> None:
    """The founder gives what a handed-back case was missing. It returns to the same professional and their clock
    starts again; if they have left the desk since, it goes to the open queue with the answer in the case file."""
    if r.status != "returned":
        raise Conflict("Only a request that was handed back to you can be answered")
    now = utcnow()
    r.packet = {
        **r.packet,
        "documents": [*(r.packet.get("documents") or []), *documents][:60],
        "answers": [
            *(r.packet.get("answers") or []),
            {"at": now.isoformat(), "asked": r.returned_reason or "", "text": text},
        ],
    }
    r.returned_reason = None
    async with services.db.session() as glob:
        p = await glob.get(Professional, r.professional_id) if r.professional_id else None
        item = await glob.get(DeskQueueItem, r.id, with_for_update=True)
        if p is not None and p.status == "verified":
            _start(r, p)
            await tell(glob, services.settings, p, "Your question was answered", "A case is back with you.")
        else:
            r.status, r.professional_id, r.professional_name = "open", None, None
            r.accepted_at = r.respond_by = None
        if item is not None:
            item.status = "taken" if r.professional_id else "open"
            item.professional_id, item.respond_by = r.professional_id, r.respond_by
    await _event(session, r, "answered", Actor.user(user_id))


async def _close_queue(services: Services, request_id: uuid.UUID) -> None:
    async with services.db.session() as session:
        item = await session.get(DeskQueueItem, request_id, with_for_update=True)
        if item is not None:
            item.status = "closed"


async def rate(
    services: Services, session: AsyncSession, r: DeskRequest, stars: int, comment: str, user_id: uuid.UUID
) -> None:
    if r.status not in ("signed_off", "filed", "ended"):
        raise Conflict("Rate a request once it's signed off")
    if r.rating is not None:
        raise Conflict("Already rated")
    if not 1 <= stars <= 5:
        raise ValidationFailed("Stars are 1 to 5")
    r.rating, r.rating_comment = stars, comment[:1000]
    await _event(session, r, "rated", Actor.user(user_id))
    async with services.db.session() as glob:
        p = await glob.get(Professional, r.professional_id, with_for_update=True)
        if p is not None:
            p.rating_sum += stars
            p.rating_count += 1


def request_view(r: DeskRequest, *, for_professional: bool = False) -> dict[str, Any]:
    out = {
        "id": str(r.id),
        "tier": r.tier,
        "tier_name": TIERS[r.tier],
        "kind": r.kind,
        "title": r.title,
        "trigger": r.trigger,
        "status": r.status,
        "packet": r.packet,
        "decision_id": str(r.decision_id) if r.decision_id else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "professional": r.professional_name,
        "accepted_at": r.accepted_at.isoformat() if r.accepted_at else None,
        "respond_by": r.respond_by.isoformat() if r.respond_by else None,
        "work_log": r.work_log,
        "final": r.final,
        "signed_off_at": r.signed_off_at.isoformat() if r.signed_off_at else None,
        "signer_name": r.signer_name,
        "signer_licence": r.signer_licence,
        "returned_reason": r.returned_reason,
        "rating": r.rating,
        "rating_comment": r.rating_comment,
        "pack": r.pack,
        "parent_id": str(r.parent_id) if r.parent_id else None,
        "quote": (
            {"amount_minor": r.quote_minor, "currency": r.quote_currency, "note": r.quote_note}
            if r.quote_minor
            else None
        ),
        "proof": r.proof,
        "closed_at": r.closed_at.isoformat() if r.closed_at else None,
    }
    if for_professional:
        out.pop("rating")
        out.pop("rating_comment")
    return out


def professional_view(p: Professional) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "name": p.name,
        "kind": p.kind,
        "licence_no": p.licence_no,
        "country": p.country,
        "response_hours": p.response_hours,
        "status": p.status,
        "rating": round(p.rating_sum / p.rating_count, 2) if p.rating_count else None,
        "ratings": p.rating_count,
        "missed_response_times": p.lapses,
    }


# ---------------------------------------------------------------- engagements (tier 2 and 3)


async def end_engagement(services: Services, session: AsyncSession, r: DeskRequest, actor: Actor) -> None:
    """Either side ends a managed engagement. New cases go back to the open queue."""
    if r.tier != 2 or r.status not in ("accepted", "quoted"):
        raise Conflict("Only an active managed engagement can be ended")
    r.status, r.closed_at = "ended", utcnow()
    await _event(session, r, "ended", actor)
    await notify(session, r.business_id, kind="desk.ended", title=f"Ended: {r.title}", link=f"/desk/{r.id}")
    await _close_queue(services, r.id)


async def propose_as_professional(
    services: Services,
    p: Professional,
    business_id: uuid.UUID,
    request_id: uuid.UUID,
    *,
    action_type: str,
    title: str,
    summary: str,
    payload: dict[str, Any],
    amount_minor: int | None = None,
) -> dict[str, Any]:
    """Under tier 2 (managed) or 3 (takeover), the professional moves the work themselves: the action goes through
    the policy engine like any other, and arrives already signed by them."""
    from projectx.spine.decisions.service import Proposal, propose
    from projectx.spine.policy.actions import get_action

    action = get_action(action_type)
    if action is None:
        raise ValidationFailed("Unknown action")
    if action.module not in KIND_MODULES.get(p.kind, ()):
        raise Forbidden(f"A {p.kind} professional can't propose {action.module} actions", code="outside_kind")
    async with services.db.tenant(business_id) as session:
        eng = await mine(services, p, business_id, request_id, session)
        if eng.tier not in (2, 3) or eng.status != "accepted":
            raise Conflict("Proposing actions needs an active managed or takeover engagement")
        business = await session.get(Business, business_id)
        assert business is not None
        out = await propose(
            session,
            business_id,
            Proposal(
                action_type=action_type,
                title=title,
                summary=summary,
                payload=payload,
                amount_minor=amount_minor,
                currency=business.currency if amount_minor else None,
                requested_by=f"desk.{p.kind}",
                why_now=f"Proposed by {p.name} ({p.kind}, licence {p.licence_no}) under “{eng.title}”.",
            ),
        )
        if out.decision_id is not None:
            now = utcnow()
            child = DeskRequest(
                business_id=business_id,
                tier=1,
                kind=p.kind,
                title=title[:200],
                trigger="engagement",
                packet={"facts": summary, "questions": [], "draft": summary, "documents": []},
                decision_id=out.decision_id,
                status="signed_off",
                professional_id=p.id,
                professional_name=p.name,
                accepted_at=now,
                signed_off_at=now,
                signer_name=p.name,
                signer_licence=p.licence_no,
                final=summary,
                parent_id=eng.id,
                work_log=[{"at": now.isoformat(), "by": p.name, "note": "Proposed and signed", "signed": True}],
            )
            session.add(child)
            await session.flush()
            await _event(session, child, "signed_off", Actor.user(p.user_id))
            eng.work_log = [
                *eng.work_log,
                {
                    "at": now.isoformat(),
                    "by": p.name,
                    "note": f"Proposed: {title[:200]}",
                    "decision": str(out.decision_id),
                },
            ]
        return {"status": out.status, "decision_id": str(out.decision_id) if out.decision_id else None}


async def _case_rows(services: Services, p: Professional, items: list[DeskQueueItem]) -> list[dict[str, Any]]:
    """The lines of a professional's own list. Each title is read inside its business, and only when the case is
    still theirs."""
    held: dict[uuid.UUID, tuple[str, str]] = {}
    for business_id in {q.business_id for q in items}:
        async with services.db.tenant(business_id) as session:
            ids = [q.request_id for q in items if q.business_id == business_id]
            for rid, title, status in (
                await session.execute(
                    select(DeskRequest.id, DeskRequest.title, DeskRequest.status).where(
                        DeskRequest.id.in_(ids), DeskRequest.professional_id == p.id
                    )
                )
            ).tuples():
                held[rid] = (title, status)
    return [
        {
            "request_id": str(q.request_id),
            "business_id": str(q.business_id),
            "kind": q.kind,
            "tier": q.tier,
            "tier_name": TIERS[q.tier],
            "respond_by": q.respond_by.isoformat() if q.respond_by else None,
            "title": held[q.request_id][0],
            "status": held[q.request_id][1],
        }
        for q in items
        if q.request_id in held
    ]


async def my_cases(services: Services, p: Professional) -> list[dict[str, Any]]:
    async with services.db.session() as session:
        rows = (
            await session.execute(
                select(DeskQueueItem)
                .where(DeskQueueItem.professional_id == p.id, DeskQueueItem.status == "taken")
                .order_by(DeskQueueItem.respond_by.nulls_last(), DeskQueueItem.created_at)
            )
        ).scalars()
        items = list(rows)
        session.expunge_all()
    return await _case_rows(services, p, items)


async def my_finished_cases(
    services: Services, p: Professional, *, limit: int | None, cursor: str | None
) -> tuple[list[dict[str, Any]], str | None]:
    """The cases this professional worked that are over: signed, handed back, ended or withdrawn. Newest first."""
    size = clamp_limit(limit)
    q = DeskQueueItem
    stmt = select(q).where(q.professional_id == p.id, q.status == "closed")
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where(or_(q.created_at < ts, (q.created_at == ts) & (q.request_id < last_id)))
    async with services.db.session() as session:
        stmt = stmt.order_by(q.created_at.desc(), q.request_id.desc()).limit(size + 1)
        items = list((await session.execute(stmt)).scalars())
        session.expunge_all()
    more = len(items) > size
    items = items[:size]
    return await _case_rows(services, p, items), (
        encode_cursor(items[-1].created_at, items[-1].request_id) if more else None
    )


async def case_view(
    services: Services, p: Professional, business_id: uuid.UUID, request_id: uuid.UUID
) -> dict[str, Any]:
    """One case for the professional who holds it, with the money it is counted in and what they may put forward."""
    async with services.db.tenant(business_id) as session:
        r = await mine(services, p, business_id, request_id, session)
        business = await session.get(Business, business_id)
        return {
            **request_view(r, for_professional=True),
            "business_id": str(business_id),
            "currency": business.currency if business else None,
            "may_propose": may_propose(p, r),
        }


def may_propose(p: Professional, r: DeskRequest) -> list[dict[str, Any]]:
    """What they can put to the founder from an ongoing case, by name. Only work a person then carries out: the
    other actions run by themselves on the business's own records, which a professional is never shown."""
    from projectx.spine.policy.actions import all_actions
    from projectx.spine.policy.levels import Level

    if r.tier not in (2, 3) or r.status != "accepted":
        return []
    return [
        {"action_type": a.key, "title": a.title, "description": a.description}
        for a in all_actions()
        if a.module in KIND_MODULES.get(p.kind, ()) and a.max_level == Level.DRAFT
    ]


# ---------------------------------------------------------------- step 6: proof, read from the records


async def record_proof(session: AsyncSession, decision: Any) -> None:
    """Called when a decision has run: a signed case linked to it stores what was filed, sent or paid."""
    rows = (
        (
            await session.execute(
                select(DeskRequest)
                .where(DeskRequest.decision_id == decision.id, DeskRequest.status == "signed_off")
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    for r in rows:
        r.status, r.closed_at = "filed", utcnow()
        r.proof = {
            "decision_id": str(decision.id),
            "action_type": decision.action_type,
            "executed_at": decision.executed_at.isoformat() if decision.executed_at else None,
            "result": decision.result or {},
        }
        await _event(session, r, "filed", Actor.system("desk"))
        await notify(
            session,
            r.business_id,
            kind="desk.filed",
            level="success",
            title=f"Done and proof stored: {r.title}",
            body=f"Signed by {r.signer_name}; the result is kept on the case.",
            link=f"/desk/{r.id}",
        )


# ---------------------------------------------------------------- the desk's clock


async def sweep(services: Services, now: datetime) -> dict[str, int]:
    """Missed response times send cases back to the queue; managed engagements are charged once a month."""
    out = {"lapsed": 0, "charged": 0}
    async with services.db.session() as glob:
        late = (
            (
                await glob.execute(
                    select(DeskQueueItem)
                    .where(
                        DeskQueueItem.status == "taken",
                        DeskQueueItem.respond_by.is_not(None),
                        DeskQueueItem.respond_by < now,
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        lapsed: list[tuple[uuid.UUID, uuid.UUID, str]] = []
        for item in late:
            p = (
                await glob.get(Professional, item.professional_id, with_for_update=True)
                if item.professional_id
                else None
            )
            if p is not None:
                p.lapses += 1
            lapsed.append((item.business_id, item.request_id, p.name if p else "The professional"))
            item.status, item.professional_id, item.respond_by = "open", None, None
        managed = list(
            (
                await glob.execute(
                    select(DeskQueueItem.business_id, DeskQueueItem.request_id).where(
                        DeskQueueItem.status == "taken", DeskQueueItem.tier == 2
                    )
                )
            ).all()
        )
    for business_id, request_id, name in lapsed:
        async with services.db.tenant(business_id) as session:
            r = await session.get(DeskRequest, request_id, with_for_update=True)
            if r is None or r.status != "accepted":
                continue
            _reopen(r, f"{name} missed the promised time")
            await _event(session, r, "lapsed", Actor.system("desk"))
            await notify(
                session,
                business_id,
                kind="desk.lapsed",
                level="warning",
                title=f"Back in the queue: {r.title}",
                body=f"{name} missed the time they promised, so another professional can take it. Notes are kept.",
                link=f"/desk/{r.id}",
            )
            out["lapsed"] += 1
    cents = fee_cents(services.settings, 2)
    if cents > 0:
        period = f"{now:%Y-%m}"
        for business_id, request_id in managed:
            async with services.db.tenant(business_id) as session:
                r = await session.get(DeskRequest, request_id)
                if r is None or r.status != "accepted":
                    continue
                if await charge(
                    session,
                    business_id,
                    kind="desk_managed",
                    ref_type="desk_request",
                    ref_id=r.id,
                    cents=cents,
                    period=period,
                    note=f"managed {r.pack}: {r.title}",
                ):
                    out["charged"] += 1
    return out


@periodic("spine.desk.sweep", every=timedelta(minutes=15))
async def _sweep(services: Services, now: datetime) -> None:
    await sweep(services, now)
    async with services.db.session() as glob:
        await tell_new_cases(glob, services.settings, now)
