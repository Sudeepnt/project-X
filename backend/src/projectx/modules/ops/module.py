"""Registers the Operations department with the spine."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.ops import delivery, service, success, support
from projectx.modules.ops.api import router
from projectx.modules.ops.at_work import at_work
from projectx.modules.ops.delivery_api import router as delivery_router
from projectx.modules.ops.success_api import router as success_router
from projectx.modules.ops.support_public import router as support_public_router
from projectx.modules.ops.work_api import router as work_router
from projectx.services import Services
from projectx.spine.modules import Module, register_module


async def _numbers(session: AsyncSession, business_id: Any) -> dict[str, Any]:
    return {
        **await service.numbers(session, business_id),
        **await success.numbers(session, business_id),
        **await delivery.numbers(session, business_id),
    }


async def _daily(services: Services, business_id: Any) -> None:
    await success.daily(services, business_id)
    await delivery.daily(services, business_id)
    await support.close_quiet(services, business_id)


MODULE = register_module(
    Module(
        key="ops",
        title="Operations",
        description="Customer support and success, delivery projects and operations.",
        at_work=at_work,
        routers=[router, success_router, delivery_router, work_router],
        public_routers=[support_public_router],
        daily_cycle=_daily,
        weekly_cycle=success.weekly,
        on_manual_task_done=success.manual_done,
        numbers=_numbers,
    )
)
