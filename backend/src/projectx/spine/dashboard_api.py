"""The public dashboard: the owner switches it on and picks an address; anyone can read the six numbers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from projectx.api.deps import BusinessDep, OwnerDep, ServicesDep
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine import dashboard
from projectx.spine.ledger.service import Actor, append
from projectx.spine.routing.models import RoutingKey
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/public-dashboard", tags=["public dashboard"])
public_router = APIRouter(prefix="/api/v1/public/dashboards", tags=["public"])
NAMESPACE = "dashboard"


def _settings(business: Business) -> dict[str, Any]:
    return {"enabled": False, "slug": None, **((business.settings or {}).get("public_dashboard") or {})}


@router.get("")
async def get(ctx: BusinessDep) -> dict[str, Any]:
    return {**_settings(ctx.business), "preview": await dashboard.six_numbers(ctx.session, ctx.business_id, utcnow())}


class DashboardIn(BaseModel):
    enabled: bool
    slug: str = Field(min_length=3, max_length=50)


@router.put("")
async def put(body: DashboardIn, ctx: OwnerDep) -> dict[str, Any]:
    """Publishing numbers is a public statement, so only the owner can switch it on, and only on purpose."""
    slug = body.slug.lower()
    if not dashboard.SLUG.match(slug):
        raise ValidationFailed("Use lowercase letters, numbers and dashes")
    taken = await ctx.session.scalar(
        select(RoutingKey).where(RoutingKey.namespace == NAMESPACE, RoutingKey.key == slug)
    )
    if taken is not None and taken.business_id != ctx.business_id:
        raise Conflict("That address is taken")
    await ctx.session.execute(
        delete(RoutingKey).where(RoutingKey.namespace == NAMESPACE, RoutingKey.business_id == ctx.business_id)
    )
    if body.enabled:
        ctx.session.add(RoutingKey(namespace=NAMESPACE, key=slug, business_id=ctx.business_id))
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "public_dashboard": {"enabled": body.enabled, "slug": slug}}
    await append(
        ctx.session,
        business_id=ctx.business_id,
        type="spine.policy.updated",
        actor=Actor.user(ctx.user.id),
        data={"fields": ["public_dashboard"]},
    )
    return _settings(business)


@public_router.get("/{slug}")
async def read(slug: str, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        key = await session.scalar(
            select(RoutingKey).where(RoutingKey.namespace == NAMESPACE, RoutingKey.key == slug.lower())
        )
        business = await session.get(Business, key.business_id) if key else None
    if key is None or business is None or business.status != "active" or not _settings(business)["enabled"]:
        raise NotFound("No public dashboard here")
    async with services.db.tenant(business.id) as session:
        numbers = await dashboard.six_numbers(session, business.id, utcnow())
    return {"name": business.name, "numbers": numbers, "source": "Computed from the business's own records."}
