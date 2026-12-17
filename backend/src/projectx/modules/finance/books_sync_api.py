"""Keeping the accountant's app (Zoho Books, QuickBooks, Xero) in step."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from projectx.api.deps import BusinessDep, OwnerDep
from projectx.modules.finance import books_sync

router = APIRouter(prefix="/api/v1/b/{business_id}/finance/accounting-app", tags=["finance: accounting app"])


class SetupIn(BaseModel):
    connection_id: uuid.UUID
    company: str | None = Field(default=None, max_length=80, description="When the sign-in covers several companies")
    since: date | None = Field(default=None, description="Copy invoices issued from this day on; today when left out")
    sales: str | None = Field(default=None, max_length=80, description="Where income goes (see options)")
    deposit: str | None = Field(default=None, max_length=80, description="The account payments arrive in")
    taxes: dict[str, str] | None = Field(default=None, description='Our rate in hundredths of a percent: {"1800": id}')
    active: bool = True


@router.get("")
async def status(ctx: BusinessDep) -> dict[str, Any]:
    return await books_sync.view(ctx.session, ctx.business_id)


@router.put("")
async def set_up(body: SetupIn, ctx: OwnerDep) -> dict[str, Any]:
    """Fills in what it can see for itself. `missing` is what it still needs; it starts once nothing is missing."""
    return await books_sync.set_up(ctx.services, ctx.business_id, books_sync.Setup(**body.model_dump()))


@router.delete("", status_code=204)
async def turn_off(ctx: OwnerDep) -> None:
    await books_sync.turn_off(ctx.session, ctx.business_id)


@router.post("/problems/{link_id}/retry", status_code=202)
async def retry(link_id: uuid.UUID, ctx: OwnerDep) -> dict[str, str]:
    await books_sync.try_again(ctx.session, ctx.business_id, link_id)
    return {"status": "queued"}
