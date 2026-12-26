"""How each pack's work is done: the steps in force, and a business's own version of them."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, OwnerDep
from projectx.kernel.errors import NotFound
from projectx.spine import sops
from projectx.spine.packs.registry import PACKS

router = APIRouter(prefix="/api/v1/b/{business_id}/sops", tags=["SOPs"])


@router.get("/{pack}")
async def read(pack: str, ctx: BusinessDep) -> dict[str, Any]:
    if pack not in PACKS:
        raise NotFound("There is no skill by that name")
    own = (
        await ctx.session.execute(
            select(sops.BusinessSop).where(sops.BusinessSop.pack == pack).order_by(sops.BusinessSop.version.desc())
        )
    ).scalars()
    return {
        "pack": pack,
        "title": PACKS[pack].title,
        "in_force": await sops.in_force(ctx.session, pack),
        "your_versions": [
            {"version": v.version, "steps": v.steps, "change": v.change, "at": v.created_at.isoformat()} for v in own
        ],
    }


class StepsIn(BaseModel):
    steps: list[str] = Field(max_length=100, description="In order. An empty list goes back to the standard steps")
    change: str = Field(default="", max_length=2000)


@router.put("/{pack}")
async def write(pack: str, body: StepsIn, ctx: OwnerDep) -> dict[str, Any]:
    """Your own way of doing this pack's work. Agents follow it from the next piece of work on, and ask first again
    until they have earned working alone with the new steps."""
    await sops.write_own(ctx.session, ctx.business_id, pack, body.steps, body.change, ctx.user.id)
    return {"pack": pack, "in_force": await sops.in_force(ctx.session, pack)}
