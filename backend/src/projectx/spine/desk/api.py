"""Professional desk endpoints: the business sends cases; professionals take, work and sign them; staff verify."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import AuthDep, BusinessDep, EditorDep, OwnerDep, ServicesDep
from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.spine.desk import service as desk
from projectx.spine.desk.models import KINDS, DeskRequest, PlatformCharge, Professional
from projectx.spine.ledger.service import Actor
from projectx.spine.policy.actions import get_action
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/desk", tags=["desk"])
pro_router = APIRouter(prefix="/api/v1/desk", tags=["desk: professionals"])


async def _newest_first(
    session: AsyncSession, stmt: Select[Any], model: Any, limit: int | None, cursor: str | None
) -> tuple[list[Any], str | None]:
    """One page of rows, newest first, and where the next page starts (None on the last one)."""
    size = clamp_limit(limit)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where(or_(model.created_at < ts, (model.created_at == ts) & (model.id < last_id)))
    stmt = stmt.order_by(model.created_at.desc(), model.id.desc()).limit(size + 1)
    rows = list((await session.execute(stmt)).scalars())
    more = len(rows) > size
    rows = rows[:size]
    return rows, encode_cursor(rows[-1].created_at, rows[-1].id) if more else None


# ---------------------------------------------------------------- the business


class RequestIn(BaseModel):
    tier: int = Field(default=1, ge=1, le=3)
    kind: str
    title: str = Field(min_length=3, max_length=200)
    facts: str = Field(default="", max_length=20_000)
    questions: list[str] = Field(default_factory=list, max_length=20)
    draft: str = Field(default="", max_length=50_000)
    documents: list[dict[str, Any]] = Field(default_factory=list, max_length=30)
    decision_id: uuid.UUID | None = None
    pack: str | None = Field(default=None, max_length=60)  # tier 2: the pack they own, e.g. "finance.books"
    confirm_fee_usd: float | None = None  # the platform's fee for this tier, when one is set


@router.post("/requests", status_code=201)
async def send_to_desk(body: RequestIn, ctx: EditorDep) -> dict[str, Any]:
    fee = desk.fee_cents(ctx.services.settings, body.tier)
    if fee > 0 and (body.confirm_fee_usd is None or round(body.confirm_fee_usd * 100) < fee):
        raise ValidationFailed(
            f"The platform fee for this is ${fee / 100:.2f} (the professional quotes their own fee separately). "
            "Confirm that amount to send it.",
            code="confirm_cost",
        )
    r = await desk.request(
        ctx.session,
        ctx.business,
        tier=body.tier,
        kind=body.kind,
        title=body.title,
        facts=body.facts,
        questions=body.questions,
        draft=body.draft,
        documents=body.documents,
        decision_id=body.decision_id,
        user_id=ctx.user.id,
        pack=body.pack,
    )
    return desk.request_view(r)


@router.get("/requests")
async def list_requests(
    ctx: BusinessDep, status: str | None = None, limit: int | None = None, cursor: str | None = None
) -> dict[str, Any]:
    """Newest first. `status` may name several, with commas between them."""
    stmt = select(DeskRequest)
    if status:
        stmt = stmt.where(DeskRequest.status.in_(status.split(",")))
    rows, more = await _newest_first(ctx.session, stmt, DeskRequest, limit, cursor)
    return {"items": [desk.request_view(r) for r in rows], "next_cursor": more}


async def _own(ctx: BusinessDep, request_id: uuid.UUID) -> DeskRequest:
    r = await ctx.session.get(DeskRequest, request_id, with_for_update=True)
    if r is None:
        raise NotFound("Request not found")
    return r


@router.get("/requests/{request_id}")
async def get_request(request_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return desk.request_view(await _own(ctx, request_id))


class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


@router.post("/requests/{request_id}/rate")
async def rate(request_id: uuid.UUID, body: RateIn, ctx: OwnerDep) -> dict[str, Any]:
    r = await _own(ctx, request_id)
    await desk.rate(ctx.services, ctx.session, r, body.stars, body.comment, ctx.user.id)
    return desk.request_view(r)


class QuoteIn(BaseModel):
    accept: bool


@router.post("/requests/{request_id}/quote")
async def decide_quote(request_id: uuid.UUID, body: QuoteIn, ctx: OwnerDep) -> dict[str, Any]:
    """Accept the professional's own fee (work starts) or decline it (the case goes back to the queue)."""
    r = await _own(ctx, request_id)
    await desk.decide_quote(ctx.services, ctx.session, r, accept=body.accept, user_id=ctx.user.id)
    return desk.request_view(r)


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    documents: list[dict[str, Any]] = Field(default_factory=list, max_length=30)


@router.post("/requests/{request_id}/answer")
async def answer(request_id: uuid.UUID, body: AnswerIn, ctx: EditorDep) -> dict[str, Any]:
    """The professional handed it back asking for more: give them that, and it goes back to the same person."""
    r = await _own(ctx, request_id)
    await desk.answer(ctx.services, ctx.session, r, text=body.text, documents=body.documents, user_id=ctx.user.id)
    return desk.request_view(r)


@router.post("/requests/{request_id}/end")
async def end_engagement(request_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    r = await _own(ctx, request_id)
    await desk.end_engagement(ctx.services, ctx.session, r, Actor.user(ctx.user.id))
    return desk.request_view(r)


@router.get("/charges")
async def charges(ctx: BusinessDep, limit: int | None = None, cursor: str | None = None) -> dict[str, Any]:
    """The platform's own fees for desk work (separate from what professionals bill you)."""
    rows, more = await _newest_first(ctx.session, select(PlatformCharge), PlatformCharge, limit, cursor)
    return {
        "items": [
            {
                "id": str(c.id),
                "kind": c.kind,
                "period": c.period or None,
                "amount_minor": c.amount_minor,
                "currency": c.currency,
                "status": c.status,
                "note": c.note,
                "created_at": c.created_at.isoformat(),
            }
            for c in rows
        ],
        "next_cursor": more,
    }


@router.post("/requests/{request_id}/cancel")
async def cancel(request_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    r = await _own(ctx, request_id)
    if r.status not in ("open", "returned", "quoted"):
        raise Conflict(f"This request is {r.status}")
    r.status, r.closed_at = "cancelled", utcnow()
    await desk._close_queue(ctx.services, r.id)
    return desk.request_view(r)


class SettingsIn(BaseModel):
    require: dict[str, str] = Field(default_factory=dict)  # action type -> kind of professional
    amount_over_minor: int | None = Field(default=None, ge=0)  # held actions above this go to the desk by themselves
    confidence_below: float | None = Field(default=None, gt=0, le=1)  # ...or when the agent is less sure than this


@router.get("/settings")
async def get_settings(ctx: BusinessDep) -> dict[str, Any]:
    s = ctx.services.settings
    return {
        **desk.desk_settings(ctx.business),
        "suggested": desk.ACTION_KIND,
        "kinds": list(KINDS),
        "kind_modules": {k: list(m) for k, m in desk.KIND_MODULES.items()},  # which departments each kind looks after
        "platform_fee_usd_cents": {
            "review": desk.fee_cents(s, 1),
            "managed": desk.fee_cents(s, 2),
            "takeover": desk.fee_cents(s, 3),
        },
    }


@router.put("/settings")
async def put_settings(body: SettingsIn, ctx: OwnerDep) -> dict[str, Any]:
    """Which actions must have a professional's signature before they can be approved."""
    for action_type, kind in body.require.items():
        if get_action(action_type) is None:
            raise ValidationFailed(f"Unknown action {action_type}")
        if kind not in KINDS:
            raise ValidationFailed(f"Kind is one of: {', '.join(KINDS)}")
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "desk": body.model_dump()}
    return desk.desk_settings(business)


# ---------------------------------------------------------------- the professional


class ProfileIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    kind: str
    licence_no: str = Field(min_length=2, max_length=100)
    country: str = Field(min_length=2, max_length=2)
    response_hours: int = Field(default=48, ge=1, le=240)


@pro_router.put("/profile")
async def apply(body: ProfileIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Join the desk. Staff check the licence before any case is shown."""
    if body.kind not in KINDS:
        raise ValidationFailed(f"Kind is one of: {', '.join(KINDS)}")
    async with services.db.session() as session:
        p = await session.scalar(select(Professional).where(Professional.user_id == auth.user.id))
        if p is None:
            p = Professional(user_id=auth.user.id, **body.model_dump() | {"country": body.country.upper()})
            session.add(p)
        else:
            changed_licence = (p.licence_no, p.kind, p.country) != (body.licence_no, body.kind, body.country.upper())
            p.name, p.kind, p.licence_no = body.name, body.kind, body.licence_no
            p.country, p.response_hours = body.country.upper(), body.response_hours
            if changed_licence:
                p.status = "pending"  # a new licence is checked again
        await session.flush()
        return desk.professional_view(p)


@pro_router.get("/profile")
async def profile(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        return desk.professional_view(await desk.professional_for(session, auth.user.id, verified=False))


@pro_router.get("/queue")
async def work_queue(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        p = await desk.professional_for(session, auth.user.id)
        return {"items": await desk.queue(session, p)}


async def _pro(services: ServicesDep, auth: AuthDep) -> Professional:
    async with services.db.session() as session:
        p = await desk.professional_for(session, auth.user.id)
        session.expunge(p)
        return p


@pro_router.get("/cases")
async def my_cases(
    auth: AuthDep,
    services: ServicesDep,
    state: Literal["open", "finished"] = "open",
    limit: int | None = None,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Cases this professional holds, across businesses, soonest promised answer first; or the ones that are over,
    newest first."""
    p = await _pro(services, auth)
    if state == "open":
        return {"items": await desk.my_cases(services, p), "next_cursor": None}
    items, more = await desk.my_finished_cases(services, p, limit=limit, cursor=cursor)
    return {"items": items, "next_cursor": more}


class AcceptIn(BaseModel):
    quote_minor: int | None = Field(default=None, ge=0)  # your own fee, in the business's currency; you bill it
    quote_note: str = Field(default="", max_length=2000)


@pro_router.post("/cases/{business_id}/{request_id}/accept")
async def accept(
    business_id: uuid.UUID, request_id: uuid.UUID, auth: AuthDep, services: ServicesDep, body: AcceptIn | None = None
) -> dict[str, Any]:
    body = body or AcceptIn()
    r = await desk.accept(
        services,
        await _pro(services, auth),
        business_id,
        request_id,
        quote_minor=body.quote_minor,
        quote_note=body.quote_note,
    )
    return desk.request_view(r, for_professional=True)


class ProposeIn(BaseModel):
    action_type: str = Field(max_length=100)
    title: str = Field(min_length=3, max_length=200)
    summary: str = Field(default="", max_length=10_000)
    payload: dict[str, Any] = Field(default_factory=dict)
    amount_minor: int | None = Field(default=None, ge=0)


@pro_router.post("/cases/{business_id}/{request_id}/propose")
async def propose(
    business_id: uuid.UUID, request_id: uuid.UUID, body: ProposeIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    """Tier 2 or 3: move the work yourself. The founder's rules still decide whether it runs or waits."""
    return await desk.propose_as_professional(
        services,
        await _pro(services, auth),
        business_id,
        request_id,
        action_type=body.action_type,
        title=body.title,
        summary=body.summary,
        payload=body.payload,
        amount_minor=body.amount_minor,
    )


@pro_router.post("/cases/{business_id}/{request_id}/end")
async def pro_end(
    business_id: uuid.UUID, request_id: uuid.UUID, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    p = await _pro(services, auth)
    async with services.db.tenant(business_id) as session:
        r = await desk.mine(services, p, business_id, request_id, session)
        await desk.end_engagement(services, session, r, Actor.user(p.user_id))
        return desk.request_view(r, for_professional=True)


@pro_router.get("/cases/{business_id}/{request_id}")
async def case(business_id: uuid.UUID, request_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    return await desk.case_view(services, await _pro(services, auth), business_id, request_id)


class WorkIn(BaseModel):
    note: str = Field(default="", max_length=4000)
    draft: str | None = Field(default=None, max_length=50_000)


@pro_router.post("/cases/{business_id}/{request_id}/work")
async def work(
    business_id: uuid.UUID, request_id: uuid.UUID, body: WorkIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    r = await desk.work(services, await _pro(services, auth), business_id, request_id, note=body.note, draft=body.draft)
    return desk.request_view(r, for_professional=True)


class SignIn(BaseModel):
    note: str = Field(default="", max_length=4000)
    confirm: bool = Field(description="I have reviewed this and sign it under my licence")


@pro_router.post("/cases/{business_id}/{request_id}/sign-off")
async def sign_off(
    business_id: uuid.UUID, request_id: uuid.UUID, body: SignIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    if not body.confirm:
        raise ValidationFailed("Signing needs your explicit confirmation")
    r = await desk.sign_off(services, await _pro(services, auth), business_id, request_id, note=body.note)
    return desk.request_view(r, for_professional=True)


class ReturnIn(BaseModel):
    reason: str = Field(min_length=3, max_length=4000)


@pro_router.post("/cases/{business_id}/{request_id}/return")
async def hand_back(
    business_id: uuid.UUID, request_id: uuid.UUID, body: ReturnIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    r = await desk.hand_back(services, await _pro(services, auth), business_id, request_id, reason=body.reason)
    return desk.request_view(r, for_professional=True)


# ---------------------------------------------------------------- staff


@pro_router.get("/professionals")
async def professionals(
    auth: AuthDep,
    services: ServicesDep,
    status: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Staff only: who asked to join the desk, newest first, so their licence can be checked."""
    if not auth.user.is_staff:
        raise Forbidden("Staff only")
    async with services.db.session() as session:
        stmt = select(Professional)
        if status:
            stmt = stmt.where(Professional.status.in_(status.split(",")))
        rows, more = await _newest_first(session, stmt, Professional, limit, cursor)
        return {
            "items": [{**desk.professional_view(p), "applied_at": p.created_at.isoformat()} for p in rows],
            "next_cursor": more,
        }


@pro_router.post("/professionals/{professional_id}/verify")
async def verify(professional_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Staff only, after checking the licence with the issuing body."""
    if not auth.user.is_staff:
        raise Forbidden("Staff only")
    async with services.db.session() as session:
        p = await session.get(Professional, professional_id, with_for_update=True)
        if p is None:
            raise NotFound("Professional not found")
        p.status, p.verified_by = "verified", auth.user.id
        await desk.tell(session, services.settings, p, "Your licence is checked", "You can take cases now.")
        return desk.professional_view(p)


class StopIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000, description="They read this")


@pro_router.post("/professionals/{professional_id}/stop")
async def stop(professional_id: uuid.UUID, body: StopIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Staff only: turn a licence down, or stop someone who was checked before."""
    if not auth.user.is_staff:
        raise Forbidden("Staff only")
    return desk.professional_view(await desk.stop(services, professional_id, body.reason))
