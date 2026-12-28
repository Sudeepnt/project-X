"""Registers the Product department with the spine."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.product import live, live_numbers, reliability, service
from projectx.modules.product.api import router
from projectx.modules.product.at_work import at_work
from projectx.modules.product.live_api import public_router as live_public_router
from projectx.modules.product.live_api import router as live_router
from projectx.modules.product.reliability_api import public_router as rel_public
from projectx.modules.product.reliability_api import router as rel_router
from projectx.modules.product.website_api import public_router as site_public_router
from projectx.modules.product.website_api import router as site_router
from projectx.services import Services
from projectx.spine.modules import Module, register_module


async def _numbers(session: AsyncSession, business_id: Any) -> dict[str, Any]:
    return {
        **await service.numbers(session, business_id),
        **await reliability.numbers(session, business_id),
        **await live_numbers.cockpit_numbers(session, business_id),
    }


async def _daily(services: Services, business_id: Any) -> None:
    await reliability.daily(services, business_id)
    await live.daily(services, business_id)  # forget visitors past their time; read the measured facts again


MODULE = register_module(
    Module(
        key="product",
        title="Product",
        description="Roadmap, specs, releases, website, monitoring, bug fixing and analytics.",
        at_work=at_work,
        routers=[router, site_router, live_router, rel_router],
        # The living site's fixed addresses (/s/<name>/_live, robots.txt, …) come before the page route, which
        # would otherwise take them for a page of the site.
        public_routers=[live_public_router, site_public_router, rel_public],
        daily_cycle=_daily,
        weekly_cycle=reliability.weekly,
        numbers=_numbers,
    )
)
