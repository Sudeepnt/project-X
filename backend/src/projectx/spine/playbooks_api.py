"""Playbook endpoints: the lessons in force per pack, what is waiting on a yes, and a run on demand."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from projectx.api.deps import BusinessDep, OwnerDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import utcnow
from projectx.spine import playbooks as pb
from projectx.spine.packs.registry import PACKS
from projectx.spine.sops import in_force

router = APIRouter(prefix="/api/v1/b/{business_id}/playbooks", tags=["playbooks"])


@router.get("")
async def overview(ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(select(pb.PlaybookVersion).order_by(pb.PlaybookVersion.created_at.desc()))
    ).scalars()
    latest: dict[str, dict[str, Any]] = {}
    waiting: list[dict[str, Any]] = []
    for v in rows:
        if v.status == "shipped" and v.pack_key not in latest:
            latest[v.pack_key] = pb.version_view(v)
        elif v.status == "proposed":
            waiting.append(pb.version_view(v))
    return {"in_force": list(latest.values()), "waiting_for_a_yes": waiting}


@router.post("/run")
async def run_now(ctx: OwnerDep) -> dict[str, Any]:
    """Run this week's review now instead of waiting (it never ships anything without a yes)."""
    return await pb.update_week(ctx.services, ctx.business_id, utcnow())


@router.get("/{pack_key}")
async def one(pack_key: str, ctx: BusinessDep) -> dict[str, Any]:
    if pack_key not in PACKS:
        raise NotFound("There is no skill by that name")
    rows = (
        await ctx.session.execute(
            select(pb.PlaybookVersion)
            .where(pb.PlaybookVersion.pack_key == pack_key)
            .order_by(pb.PlaybookVersion.version.desc())
        )
    ).scalars()
    return {
        "pack": pack_key,
        "steps": (await in_force(ctx.session, pack_key))["steps"],
        "versions": [pb.version_view(v) for v in rows],
        "notes": await pb.lessons_for(ctx.session, ctx.business_id, pack_key),
    }
