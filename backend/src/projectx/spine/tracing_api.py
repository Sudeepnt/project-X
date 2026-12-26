"""Traces: what one task did, step by step, and replaying a model step."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter

from projectx.api.deps import AdminDep, BusinessDep
from projectx.kernel.pagination import clamp_limit
from projectx.spine import tracing

router = APIRouter(prefix="/api/v1/b/{business_id}/traces", tags=["tracing"])


@router.get("")
async def recent(ctx: BusinessDep, limit: int | None = None, cursor: str | None = None) -> dict[str, Any]:
    items, more = await tracing.recent(ctx.session, ctx.business_id, clamp_limit(limit), cursor)
    return {"items": items, "next_cursor": more}


@router.get("/{trace_id}")
async def one(trace_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return await tracing.trace(ctx.session, ctx.business_id, trace_id)


@router.post("/calls/{call_id}/replay")
async def replay(call_id: uuid.UUID, ctx: AdminDep) -> dict[str, Any]:
    """Run a logged model step again (cache off) and compare the answers. It costs one model call."""
    return await tracing.replay(ctx.services, ctx.business_id, call_id)
