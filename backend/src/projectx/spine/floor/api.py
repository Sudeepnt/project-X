"""The floor as the business sees it: who is at work for it right now, and on what."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from projectx.api.deps import BusinessDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import start_of_day_utc, today_in, utcnow
from projectx.spine.api import own_decisions
from projectx.spine.floor import agents, board, day, people, screens
from projectx.spine.tenancy.service import role_at_least

router = APIRouter(prefix="/api/v1/b/{business_id}/floor", tags=["the floor"])


def _reader(ctx: BusinessDep) -> board.Reader:
    return board.Reader(
        names=True,
        private=role_at_least(ctx.role, "admin"),
        areas=ctx.areas,
        own=tuple(own_decisions(ctx)),
    )


@router.get("")
async def floor(ctx: BusinessDep) -> dict[str, Any]:
    """Every department and its agents, the Project X people at work for the business, and its own people. A member let
    into some departments sees those."""
    return await board.overview(ctx.session, ctx.business, _reader(ctx))


@router.get("/pulse")
async def pulse(ctx: BusinessDep) -> dict[str, Any]:
    """How many wait, and a mark that changes when anything on the floor did. Made to be asked every few seconds."""
    return await board.pulse(ctx.session, ctx.business_id, _reader(ctx))


@router.get("/day")
async def today(ctx: BusinessDep, module: str | None = None) -> dict[str, Any]:
    """Today by the hour: a line for the meetings, each department, our people and the business's own, or, with
    `module`, for each agent of a department."""
    found = await day.day(ctx.session, ctx.business, _reader(ctx), module)
    if found is None:
        raise NotFound("No department by that name")
    return found


@router.get("/projectx")
async def our_people(ctx: BusinessDep) -> dict[str, Any]:
    """What the Project X people do for this business: in line, in hand, handed back, and done this week."""
    now = utcnow()
    since = start_of_day_utc(today_in(ctx.business.timezone), ctx.business.timezone)
    return await people.room(ctx.session, ctx.business_id, now, since, tuple(own_decisions(ctx)))


@router.get("/{module}")
async def department(module: str, ctx: BusinessDep) -> dict[str, Any]:
    """One department: its goal, what it learned, who works there, and its board."""
    found = await board.room(ctx.session, ctx.business, _reader(ctx), module)
    if found is None:
        raise NotFound("No department by that name")
    return found


@router.get("/{module}/screens")
async def desks(module: str, ctx: BusinessDep) -> dict[str, Any]:
    """The words of the latest work of up to four agents of a department."""
    reader = _reader(ctx)
    mine = not ctx.areas if module == agents.OWN else module in board.departments() and reader.may_see(module)
    if not mine:
        raise NotFound("No department by that name")
    return {"items": await screens.screens(ctx.session, ctx.business, reader, module, ctx.services.blobs)}
