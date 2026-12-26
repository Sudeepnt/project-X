"""Plan price tests: what a business sees for each plan, and staff's start, read-out, conclude and apply."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AuthDep, BusinessDep, ServicesDep
from projectx.kernel.errors import Forbidden
from projectx.spine.billing import pricing_test as pt
from projectx.spine.billing.plans import PLAN_ORDER

router = APIRouter(prefix="/api/v1/b/{business_id}/billing", tags=["billing"])
staff_router = APIRouter(prefix="/api/v1/pricing-tests", tags=["billing: price tests"])


@router.get("/prices")
async def prices(ctx: BusinessDep) -> dict[str, Any]:
    """The monthly price this business sees for each plan (a business stays in one price for good)."""
    out = []
    for key in PLAN_ORDER:
        seen = await pt.price_seen(ctx.session, ctx.business_id, key)
        out.append({"plan": key, "price_usd_month": seen["price_usd_month"]})
    return {"items": out}


def _staff(auth: Any) -> None:
    if not auth.user.is_staff:
        raise Forbidden("Staff only")


class ArmIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    price_usd_month: int = Field(ge=1, le=100_000)
    product_id: str | None = Field(default=None, max_length=200)


class StartIn(BaseModel):
    plan: str
    arms: list[ArmIn] = Field(min_length=2, max_length=4)
    min_per_arm: int = Field(default=100, ge=20, le=100_000)


@staff_router.post("", status_code=201)
async def start(body: StartIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        t = await pt.start(
            session,
            plan_key=body.plan,
            arms=[a.model_dump() for a in body.arms],
            min_per_arm=body.min_per_arm,
            staff_id=auth.user.id,
        )
        return await pt.evaluate(session, t.id)


@staff_router.get("")
async def tests(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        ids = list(
            (await session.execute(select(pt.PlanPriceTest.id).order_by(pt.PlanPriceTest.created_at.desc()))).scalars()
        )
        return {"items": [await pt.evaluate(session, i) for i in ids], "plans": await pt.plans(session)}


@staff_router.get("/{test_id}")
async def one(test_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        return await pt.evaluate(session, test_id)


class ConcludeIn(BaseModel):
    winner: str | None = None


@staff_router.post("/{test_id}/conclude")
async def conclude(test_id: uuid.UUID, body: ConcludeIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        await pt.conclude(session, test_id, winner=body.winner)
        return await pt.evaluate(session, test_id)


@staff_router.post("/{test_id}/apply")
async def apply(test_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        await pt.apply(session, test_id)
        return await pt.evaluate(session, test_id)
