"""Registers the Product department with the spine."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.product import reliability, service
from projectx.modules.product.api import router
from projectx.modules.product.reliability_api import public_router as rel_public
from projectx.modules.product.reliability_api import router as rel_router
from projectx.modules.product.website_api import public_router as site_public_router
from projectx.modules.product.website_api import router as site_router
from projectx.spine.modules import Module, register_module


async def _numbers(session: AsyncSession, business_id: Any) -> dict[str, Any]:
    return {**await service.numbers(session, business_id), **await reliability.numbers(session, business_id)}


MODULE = register_module(
    Module(
        key="product",
        title="Product",
        description="Roadmap, specs, releases, website, monitoring, bug fixing and analytics.",
        routers=[router, site_router, rel_router],
        public_routers=[site_public_router, rel_public],
        daily_cycle=reliability.daily,
        weekly_cycle=reliability.weekly,
        numbers=_numbers,
    )
)
