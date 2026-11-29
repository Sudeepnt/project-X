"""Professional desk endpoints: the business sends cases; professionals take, work and sign them; staff verify."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AuthDep, BusinessDep, EditorDep, OwnerDep, ServicesDep
from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.spine.desk import service as desk
from projectx.spine.desk.models import KINDS, DeskRequest, Professional
from projectx.spine.policy.actions import get_action
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/desk", tags=["desk"])
pro_router = APIRouter(prefix="/api/v1/desk", tags=["desk: professionals"])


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


@router.post("/requests", status_code=201)
async def send_to_desk(body: RequestIn, ctx: EditorDep) -> dict[str, Any]:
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
    )
    return desk.request_view(r)


@router.get("/requests")
async def list_requests(ctx: BusinessDep, status: str | None = None) -> dict[str, Any]:
    stmt = select(DeskRequest).order_by(DeskRequest.created_at.desc()).limit(100)
    if status:
        stmt = stmt.where(DeskRequest.status == status)
    return {"items": [desk.request_view(r) for r in (await ctx.session.execute(stmt)).scalars()]}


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


@router.post("/requests/{request_id}/cancel")
async def cancel(request_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    r = await _own(ctx, request_id)
    if r.status not in ("open", "returned"):
        raise Conflict(f"This request is {r.status}")
    r.status = "cancelled"
    await desk._close_queue(ctx.services, r.id)
    return desk.request_view(r)


class SettingsIn(BaseModel):
    require: dict[str, str] = Field(default_factory=dict)  # action type -> kind of professional


@router.get("/settings")
async def get_settings(ctx: BusinessDep) -> dict[str, Any]:
    return {**desk.desk_settings(ctx.business), "suggested": desk.ACTION_KIND, "kinds": list(KINDS)}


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
    business.settings = {**(business.settings or {}), "desk": {"require": body.require}}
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


@pro_router.post("/cases/{business_id}/{request_id}/accept")
async def accept(business_id: uuid.UUID, request_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    r = await desk.accept(services, await _pro(services, auth), business_id, request_id)
    return desk.request_view(r, for_professional=True)


@pro_router.get("/cases/{business_id}/{request_id}")
async def case(business_id: uuid.UUID, request_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    r = await desk.mine(services, await _pro(services, auth), business_id, request_id)
    return desk.request_view(r, for_professional=True)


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
        return desk.professional_view(p)
