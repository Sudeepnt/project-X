"""Registers the People department with the spine."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.people import hiring, hr, service
from projectx.modules.people.api import router
from projectx.modules.people.at_work import at_work
from projectx.modules.people.hr_api import router as hr_router
from projectx.modules.people.screen_api import router as screen_router
from projectx.services import Services
from projectx.spine.modules import Module, register_module


async def _numbers(session: AsyncSession, business_id: Any) -> dict[str, Any]:
    return {
        **await service.numbers(session, business_id),
        **await hr.numbers(session, business_id),
        "hiring": await hiring.numbers(session, business_id),
    }


async def _daily(services: Services, business_id: Any) -> None:
    await service.daily(services, business_id)
    await hr.daily(services, business_id)
    await hiring.daily(services, business_id)


MODULE = register_module(
    Module(
        key="people",
        title="People",
        description="Hiring, on- and offboarding, leave, reviews, learning, policies, payroll, claims, contractors.",
        at_work=at_work,
        routers=[router, hr_router, screen_router],
        daily_cycle=_daily,
        numbers=_numbers,
    )
)
