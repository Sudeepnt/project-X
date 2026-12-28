"""Registers the Strategy department with the spine."""

from __future__ import annotations

from typing import TYPE_CHECKING

from projectx.modules.strategy import ask, demand, outside, risks, service, steering  # noqa: F401  (events and jobs)
from projectx.modules.strategy.api import router
from projectx.modules.strategy.at_work import at_work
from projectx.modules.strategy.engine import opinions, questions  # noqa: F401  (jobs, the schedule and events)
from projectx.modules.strategy.engine.api import router as engine_router
from projectx.modules.strategy.engine.ask_api import desk_router as ask_desk_router
from projectx.modules.strategy.engine.ask_api import router as ask_router
from projectx.modules.strategy.outside_api import desk_router as world_desk_router
from projectx.modules.strategy.outside_api import router as world_router
from projectx.modules.strategy.steering_api import router as steering_router
from projectx.spine.modules import Module, register_module

if TYPE_CHECKING:
    import uuid

    from projectx.services import Services


async def daily(services: Services, business_id: uuid.UUID) -> None:
    """Running demand checks pass or fail on their own, once a day."""
    from projectx.spine.tenancy.models import Business

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is not None:
            await demand.daily(session, business)


async def weekly(services: Services, business_id: uuid.UUID) -> None:
    from projectx.spine import executives

    await service.weekly(services, business_id)
    await steering.weekly(services, business_id)
    await executives.weekly(services, business_id)  # the AI CEO sets the week's agenda from what the rest found


MODULE = register_module(
    Module(
        key="strategy",
        title="Strategy",
        description="The company in one view: numbers from every department, objectives, risks, weekly review.",
        at_work=at_work,
        routers=[router, steering_router, engine_router, ask_router, world_router],
        public_routers=[ask_desk_router, world_desk_router],  # our own people, signed in
        weekly_cycle=weekly,
        daily_cycle=daily,
    )
)
