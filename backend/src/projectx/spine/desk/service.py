"""The professional desk: licensed people step in where the law or the stakes need one (blueprint section 10).

Tiers: 1 review (a professional checks and signs one item), 2 managed (owns sign-off for a pack each month),
3 takeover (runs a matter end to end). The seven-step handshake:

1. Trigger: the founder asks, or a business rule says an action needs a professional's signature.
2. Packet: the case file is assembled for them: facts, documents, the draft, open questions.
3. Accept: a verified professional of the right kind accepts, with a promised response time.
4. Work: every note and edit is logged.
5. Sign-off: recorded with their name and licence number.
6. Hand back: the held action can now be approved and run; the founder is told.
7. Learn: their edits become cases in memory, and the business rates them.

The professional sees only the queue's kind, tier and country until they accept; after that, only the
packet, never the rest of the business.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.desk.models import KINDS, TIERS, DeskQueueItem, DeskRequest, Professional
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.memory.service import remember
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from projectx.services import Services

ACTION_KIND = {"finance.file_tax": "tax", "people.approve_payroll": "payroll", "legal.send_demand_letter": "legal"}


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
    return {"require": {}, **((business.settings or {}).get("desk") or {})}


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
) -> DeskRequest:
    from projectx.spine.decisions.models import Decision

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
    )
    session.add(r)
    await session.flush()
    session.add(
        DeskQueueItem(
            request_id=r.id,
            business_id=business.id,
            kind=kind,
            tier=tier,
            country=(business.country or "XX")[:2],
            created_at=utcnow(),
        )
    )
    await _event(session, r, "requested", Actor.user(user_id) if user_id else Actor.system("desk"))
    return r


async def require_sign_off(session: AsyncSession, business: Business, decision: Any) -> None:
    """Called before a decision is approved: some actions wait for a professional's signature first."""
    kind = desk_settings(business)["require"].get(decision.action_type)
    if not kind:
        return
    signed = await session.scalar(
        select(DeskRequest.id).where(DeskRequest.decision_id == decision.id, DeskRequest.status == "signed_off")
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


async def accept(services: Services, p: Professional, business_id: uuid.UUID, request_id: uuid.UUID) -> DeskRequest:
    async with services.db.session() as session:
        item = await session.get(DeskQueueItem, request_id, with_for_update=True)
        if item is None or item.business_id != business_id or item.kind != p.kind or item.country != p.country:
            raise NotFound("Request not found")
        if item.status != "open":
            raise Conflict("Someone else already took this one")
        item.status, item.professional_id = "taken", p.id
    async with services.db.tenant(business_id) as session:
        r = await session.get(DeskRequest, request_id, with_for_update=True)
        assert r is not None
        r.status, r.professional_id, r.professional_name = "accepted", p.id, p.name
        r.accepted_at = utcnow()
        r.respond_by = r.accepted_at + timedelta(hours=p.response_hours)
        await _event(session, r, "accepted", Actor.user(p.user_id))
        await notify(
            session,
            business_id,
            kind="desk.accepted",
            title=f"{p.name} took “{r.title}”",
            body=f"A {p.kind} professional will respond by {r.respond_by:%d %b %H:%M} UTC.",
            link=f"/desk/{r.id}",
        )
        session.expunge(r)
    return r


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
        session.expunge(r)
    return r


async def sign_off(
    services: Services, p: Professional, business_id: uuid.UUID, request_id: uuid.UUID, *, note: str
) -> DeskRequest:
    async with services.db.tenant(business_id) as session:
        r = await mine(services, p, business_id, request_id, session)
        if r.status != "accepted":
            raise Conflict(f"This request is {r.status}")
        r.status, r.signed_off_at = "signed_off", utcnow()
        r.signer_name, r.signer_licence = p.name, p.licence_no
        r.final = str(r.packet.get("draft", ""))
        r.work_log = [*r.work_log, {"at": utcnow().isoformat(), "by": p.name, "note": note[:4000], "signed": True}]
        await _event(session, r, "signed_off", Actor.user(p.user_id))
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
    if r.status != "signed_off":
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
    }
