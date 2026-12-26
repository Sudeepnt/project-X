"""Packs and loops: what each department's jobs are made of, and whether each of the twelve loops is closed."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter

from projectx.api.deps import BusinessDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import utcnow
from projectx.spine.packs import registry

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["packs"])


@router.get("/packs")
async def packs(ctx: BusinessDep, days: int = 30, module: str | None = None) -> dict[str, Any]:
    """Every skill, or one department's (`module`)."""
    since = utcnow() - timedelta(days=max(1, min(days, 365)))
    return {
        "items": [
            await registry.pack_view(ctx.session, ctx.business_id, p, since)
            for p in registry.PACKS.values()
            if module is None or p.module == module
        ]
    }


@router.get("/packs/{key}")
async def pack(key: str, ctx: BusinessDep, days: int = 30) -> dict[str, Any]:
    p = registry.PACKS.get(key)
    if p is None:
        raise NotFound("There is no skill by that name")
    return await registry.pack_view(ctx.session, ctx.business_id, p, utcnow() - timedelta(days=max(1, min(days, 365))))


@router.get("/loops")
async def loops(ctx: BusinessDep, days: int = 30) -> dict[str, Any]:
    """The twelve loops. Closed means: starts by itself, ends in a measured outcome, the outcome is in the
    permanent record, and the result changed the next run."""
    items = await registry.loop_status(ctx.session, ctx.business_id, utcnow(), days=max(1, min(days, 365)))
    return {"items": items, "closed": sum(1 for i in items if i["closed"]), "of": len(items)}
