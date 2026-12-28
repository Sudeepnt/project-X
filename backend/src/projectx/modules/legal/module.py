"""Registers the Legal and admin department with the spine."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.legal import admin, drafting, service
from projectx.modules.legal.admin_api import router as admin_router
from projectx.modules.legal.api import router
from projectx.modules.legal.at_work import at_work
from projectx.modules.legal.drafting_api import public_router as drafting_public
from projectx.modules.legal.drafting_api import router as drafting_router
from projectx.services import Services
from projectx.spine.modules import Module, register_module


async def _numbers(session: AsyncSession, business_id: Any) -> dict[str, Any]:
    return {**await service.numbers(session, business_id), **await admin.numbers(session, business_id)}


async def _daily(services: Services, business_id: Any) -> None:
    await service.daily(services, business_id)
    await drafting.daily(services, business_id)
    await admin.daily(services, business_id)


async def _task_done(services: Services, business_id: Any, decision: Any) -> None:
    if decision.action_type == drafting.RENEW_IP.key:
        await drafting.ip_renewed(services, business_id, decision)
    elif decision.action_type == admin.CUT_SEATS.key:
        await admin.seats_cut(services, business_id, decision)
    else:
        await service.on_task_done(services, business_id, decision)


MODULE = register_module(
    Module(
        key="legal",
        title="Legal and admin",
        description="Contracts and obligations; accounts, software, domains and devices; access and security.",
        at_work=at_work,
        routers=[router, drafting_router, admin_router],
        weekly_cycle=admin.weekly,
        public_routers=[drafting_public],
        daily_cycle=_daily,
        on_manual_task_done=_task_done,
        numbers=_numbers,
    )
)
