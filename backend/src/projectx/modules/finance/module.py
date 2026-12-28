"""Registers the Finance department with the spine."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.finance import bank, books, books_sync, planning, selling, service
from projectx.modules.finance.api import router
from projectx.modules.finance.at_work import at_work
from projectx.modules.finance.bank_api import router as bank_router
from projectx.modules.finance.books_sync_api import router as books_sync_router
from projectx.modules.finance.money_api import router as money_router
from projectx.modules.finance.more_api import public_router as more_public
from projectx.modules.finance.more_api import router as more_router
from projectx.modules.finance.payments import public_router
from projectx.services import Services
from projectx.spine.modules import Module, register_module
from projectx.spine.tenancy.models import Business


async def _created(session: AsyncSession, business: Business) -> None:
    await books.setup(session, business)


async def _daily(services: Services, business_id: Any) -> None:
    await service.daily(services, business_id)
    await bank.daily(services, business_id)  # feeds, matching, and last month's close when it's ready
    await selling.daily(services, business_id)  # quotes expire; usage is billed on the 1st


async def _numbers(session: AsyncSession, business_id: Any) -> dict[str, Any]:
    return await service.numbers(session, business_id)


JOBS = (books_sync.books_run, books_sync.hourly)  # importing it is what puts them on the worker's list

MODULE = register_module(
    Module(
        key="finance",
        title="Finance",
        description="Billing and collections, double-entry accounting, and tax.",
        at_work=at_work,
        routers=[router, bank_router, more_router, books_sync_router, money_router],
        public_routers=[public_router, more_public],
        weekly_cycle=planning.weekly,
        on_business_created=_created,
        daily_cycle=_daily,
        on_manual_task_done=service.tax_filed,
        numbers=_numbers,
    )
)
