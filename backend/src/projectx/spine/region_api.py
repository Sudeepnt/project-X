"""Region endpoint: which region a business's data lives in, and which model providers may see it."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from projectx.api.deps import BusinessDep
from projectx.spine import region

router = APIRouter(prefix="/api/v1/b/{business_id}/region", tags=["region"])


@router.get("")
async def overview(ctx: BusinessDep) -> dict[str, Any]:
    return region.view(ctx.business, ctx.services.settings, ctx.services.gateway.provider_names())
