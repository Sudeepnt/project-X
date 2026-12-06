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
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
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
            select(DeskQueueItem)
            .where(DeskQueueItem.status == "open", DeskQueueItem.kind == p.kind, DeskQueueItem.country == p.country)
            .order_by(DeskQueueItem.created_at)
        )
    ).scalars()
    return [
        {
            "request_id": str(q.request_id),
            "business_id": str(q.business_id),
            "kind": q.kind,
            "tier": q.tier,
            "tier_name": TIERS[q.tier],
            "waiting_since": q.created_at.isoformat(),
        }
        for q in rows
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
                body=f"Their fee: {(quote_minor or 0) / 100:,.2f} {r.quote_currency or ''}, billed by them. "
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
            await _event(session, r, "quote_accepted", Actor.user(user_id))
            await notify(
                session, r.business_id, kind="desk.accepted", title=f"Started: {r.title}", body=_accepted_body(r, p)
            )
        else:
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
    await notify(session, r.business_id, kind="desk.ended", title=f"Engagement ended: {r.title}")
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


async def my_cases(session: AsyncSession, p: Professional) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(DeskQueueItem)
            .where(DeskQueueItem.professional_id == p.id, DeskQueueItem.status == "taken")
            .order_by(DeskQueueItem.respond_by.nulls_last(), DeskQueueItem.created_at)
        )
    ).scalars()
    return [
        {
            "request_id": str(q.request_id),
            "business_id": str(q.business_id),
            "kind": q.kind,
            "tier": q.tier,
            "tier_name": TIERS[q.tier],
            "respond_by": q.respond_by.isoformat() if q.respond_by else None,
        }
        for q in rows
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
            r.status, r.professional_id, r.professional_name = "open", None, None
            r.accepted_at = r.respond_by = None
            r.parent_id = None
            r.work_log = [
                *r.work_log,
                {"at": now.isoformat(), "by": "desk", "note": f"{name} missed the promised time"},
            ]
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
