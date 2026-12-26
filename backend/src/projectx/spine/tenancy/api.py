"""Businesses and their members."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator
from sqlalchemy import select

from projectx.api.deps import AdminDep, AuthDep, BusinessDep, OwnerDep, ServicesDep, SessionDep
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.spine.billing.plans import check_quota
from projectx.spine.identity.models import User
from projectx.spine.identity.service import issue_email_token
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.mail import render
from projectx.spine.tenancy.areas import AREAS, clean
from projectx.spine.tenancy.models import Business, Membership
from projectx.spine.tenancy.service import business_view, create_business, list_businesses

router = APIRouter(prefix="/api/v1", tags=["businesses"])

BusinessModel = Literal["media", "service", "software", "ecommerce", "creator", "other"]


class BusinessIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    website: HttpUrl | None = None
    industry: str | None = Field(default=None, max_length=80)
    business_model: BusinessModel = "other"
    description: str | None = Field(default=None, max_length=1000)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    timezone: str = "UTC"
    currency: str = Field(default="USD", min_length=3, max_length=3)
    practice_mode: bool = False
    data_region: str | None = Field(default=None, min_length=2, max_length=16)  # fixed once created


class BusinessPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    website: HttpUrl | None = None
    industry: str | None = Field(default=None, max_length=80)
    business_model: BusinessModel | None = None
    description: str | None = Field(default=None, max_length=1000)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    timezone: str | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    practice_mode: bool | None = None
    onboarding: dict[str, Any] | None = None
    settings: dict[str, Any] | None = None


@router.get("/businesses")
async def my_businesses(auth: AuthDep, session: SessionDep) -> list[dict[str, Any]]:
    return [business_view(b, m.role, m.areas) for b, m in await list_businesses(session, auth.user.id)]


@router.post("/businesses", status_code=status.HTTP_201_CREATED)
async def new_business(body: BusinessIn, auth: AuthDep, session: SessionDep, services: ServicesDep) -> dict[str, Any]:
    owner = await session.get(User, auth.user.id)
    assert owner is not None
    from projectx.spine import region

    data_region = region.check_new(services.settings, body.data_region)
    business = await create_business(
        session,
        owner=owner,
        name=body.name,
        website=str(body.website) if body.website else None,
        industry=body.industry,
        business_model=body.business_model,
        country=body.country.upper() if body.country else None,
        timezone=body.timezone,
        currency=body.currency,
        description=body.description,
        practice_mode=body.practice_mode,
        plan=services.settings.new_business_plan,
        data_region=data_region,
    )
    return business_view(business, "owner")


@router.get("/b/{business_id}")
async def get_business(ctx: BusinessDep) -> dict[str, Any]:
    return business_view(ctx.business, ctx.role)


@router.patch("/b/{business_id}")
async def update_business(body: BusinessPatch, ctx: AdminDep) -> dict[str, Any]:
    from projectx.kernel.time import is_valid_timezone

    b = ctx.business
    data = body.model_dump(exclude_unset=True)
    if "timezone" in data and data["timezone"] and not is_valid_timezone(data["timezone"]):
        raise ValidationFailed("Unknown timezone", extra={"field": "timezone"})
    for key, raw in data.items():
        value = raw
        if key == "website":
            value = str(raw) if raw else None
        elif key in ("country", "currency") and raw:
            value = raw.upper()
        elif key in ("onboarding", "settings"):
            value = {**getattr(b, key), **(raw or {})}
        setattr(b, key, value)
    await ctx.session.flush()
    return business_view(b, ctx.role)


class InviteIn(BaseModel):
    email: EmailStr
    role: Literal["admin", "editor", "viewer"] = "editor"
    # Only these departments (keys from GET …/areas). Empty: the whole business.
    areas: list[str] = Field(default_factory=list, max_length=20)

    _known = field_validator("areas")(lambda v: clean(v) or [])


@router.get("/b/{business_id}/members")
async def members(ctx: BusinessDep) -> list[dict[str, Any]]:
    rows = await ctx.session.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.business_id == ctx.business_id)
        .order_by(Membership.created_at)
    )
    return [
        {"user_id": str(u.id), "name": u.name, "email": u.email, "role": m.role, "areas": m.areas}
        for u, m in rows.all()
    ]


@router.post("/b/{business_id}/members/invite", status_code=status.HTTP_202_ACCEPTED)
async def invite(body: InviteIn, ctx: AdminDep) -> dict[str, Any]:
    if body.role == "admin" and body.areas:
        raise ValidationFailed("An admin sees the whole business. Pick another role to limit someone.")
    await check_quota(ctx.session, ctx.business, "seats")
    settings = ctx.services.settings
    token = await issue_email_token(
        ctx.session,
        user_id=None,
        purpose="invite",
        ttl=timedelta(days=7),
        payload={"business_id": str(ctx.business_id), "role": body.role, "areas": body.areas or None},
    )
    link = f"{settings.web_url}/invite?token={token}"
    await queue_email(
        ctx.session,
        to=str(body.email),
        subject=f"Join {ctx.business.name} on {settings.app_name}",
        html=render(
            "email/action.html",
            title=f"Join {ctx.business.name}",
            name="there",
            body=f"{ctx.user.name} invited you to help run {ctx.business.name}.",
            action_label="Accept invitation",
            action_url=link,
            app_name=settings.app_name,
        ),
        text=f"{ctx.user.name} invited you to {ctx.business.name}: {link}",
        business_id=ctx.business_id,
    )
    return {"invited": True}


class RoleIn(BaseModel):
    role: Literal["admin", "editor", "viewer"] | None = None
    areas: list[str] | None = Field(default=None, max_length=20)  # [] opens the whole business again

    _known = field_validator("areas")(lambda v: v if v is None else (clean(v) or []))


@router.get("/member-areas")
async def member_areas(auth: AuthDep) -> list[dict[str, str]]:
    """The parts of a business someone can be let into, in plain words."""
    return [{"key": k, "title": v} for k, v in AREAS.items()]


@router.patch("/b/{business_id}/members/{user_id}")
async def change_role(user_id: uuid.UUID, body: RoleIn, ctx: OwnerDep) -> dict[str, Any]:
    membership = await ctx.session.get(Membership, (user_id, ctx.business_id))
    if membership is None:
        raise NotFound("Member not found")
    if membership.role == "owner":
        raise Conflict("The owner's role can't be changed here.")
    membership.role = body.role or membership.role
    if body.areas is not None:
        membership.areas = body.areas or None
    if membership.role == "admin" and membership.areas:
        raise ValidationFailed("An admin sees the whole business. Pick another role to limit someone.")
    await append(
        ctx.session,
        business_id=ctx.business_id,
        type="spine.member.changed",
        actor=Actor.user(ctx.user.id),
        data={"user_id": str(user_id), "role": membership.role, "areas": membership.areas or []},
    )
    return {"user_id": str(user_id), "role": membership.role, "areas": membership.areas}


@router.delete("/b/{business_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(user_id: uuid.UUID, ctx: AdminDep) -> None:
    membership = await ctx.session.get(Membership, (user_id, ctx.business_id))
    if membership is None:
        raise NotFound("Member not found")
    if membership.role == "owner":
        raise Conflict("The owner can't be removed.")
    await ctx.session.delete(membership)
    await append(
        ctx.session,
        business_id=ctx.business_id,
        type="spine.member.removed",
        actor=Actor.user(ctx.user.id),
        data={"user_id": str(user_id)},
    )


@router.get("/b/{business_id}/public-profile")
async def public_profile(ctx: BusinessDep) -> dict[str, Any]:
    b: Business = ctx.business
    return {"slug": b.slug, "public_base": f"{ctx.services.settings.base_url}/p/{b.slug}"}
