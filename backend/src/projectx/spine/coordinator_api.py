"""Coordinator endpoints: what is waiting behind what, and a sweep on demand."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from projectx.api.deps import BusinessDep, OwnerDep
from projectx.kernel.time import utcnow
from projectx.spine import coordinator

router = APIRouter(prefix="/api/v1/b/{business_id}/coordinator", tags=["coordinator"])


@router.get("")
async def overview(ctx: BusinessDep) -> dict[str, Any]:
    return {
        "waiting": await coordinator.holds(ctx.session),
        "order": [{"action": a, "rank": r} for a, r in sorted(coordinator.RANK.items(), key=lambda x: x[1])],
        "rule": "One message to a person at a time; the higher rank goes first; a hold never drops anything and "
        f"clears when the one ahead is decided, or after {coordinator.HOLD_HOURS} hours.",
    }


@router.post("/sweep")
async def sweep(ctx: OwnerDep) -> dict[str, int]:
    return await coordinator.sweep(ctx.services, ctx.business_id, utcnow())
