"""Price suggestion, price tests and changes, and the quarterly board pack."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from projectx.api.deps import AdminDep, BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound
from projectx.modules.strategy import steering
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/strategy", tags=["strategy"])

MAX_PRICE_MINOR = 2_000_000_000  # what the price columns can hold


async def _business(ctx: Any) -> Business:
    business: Business | None = await ctx.session.get(Business, ctx.business_id)
    if business is None:
        raise NotFound("Business not found")
    return business


@router.get("/pricing/suggestion")
async def suggestion(ctx: BusinessDep) -> dict[str, Any]:
    return await steering.suggest(ctx.session)


class TestIn(BaseModel):
    line: str = Field(min_length=1, max_length=300)
    test_minor: int = Field(gt=0, le=MAX_PRICE_MINOR)
    min_deals: int = Field(default=20, ge=1, le=1000)


def _test(t: steering.PriceTest) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "line": t.line,
        "current_minor": t.current_minor,
        "test_minor": t.test_minor,
        "min_deals": t.min_deals,
        "status": t.status,
        "result": t.result,
        "decision_id": str(t.decision_id) if t.decision_id else None,
    }


@router.post("/pricing/tests", status_code=201)
async def start(body: TestIn, ctx: EditorDep) -> dict[str, Any]:
    t = await steering.start_test(ctx.session, await _business(ctx), body.line, body.test_minor, body.min_deals)
    return _test(t)


@router.get("/pricing/tests")
async def tests(ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(select(steering.PriceTest).order_by(steering.PriceTest.created_at.desc()))
    ).scalars()
    return {"items": [_test(t) for t in rows]}


@router.post("/pricing/tests/{test_id}/stop")
async def stop(test_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    t = await ctx.session.get(steering.PriceTest, test_id, with_for_update=True)
    if t is None:
        raise NotFound("Test not found")
    if t.status == "running":
        t.status = "stopped"
    return _test(t)


class ChangeIn(BaseModel):
    line: str = Field(min_length=1, max_length=300)
    new_minor: int = Field(gt=0, le=MAX_PRICE_MINOR)
    why: str = Field(default="The founder asked for it.", max_length=300)


@router.post("/pricing/changes", status_code=201)
async def change(body: ChangeIn, ctx: EditorDep) -> dict[str, str]:
    did = await steering.propose_change(ctx.session, await _business(ctx), body.line, body.new_minor, why=body.why)
    return {"decision_id": str(did)}


class PackIn(BaseModel):
    period: str = Field(pattern=r"^\d{4}-Q[1-4]$")


class BoardIn(BaseModel):
    emails: list[EmailStr] = Field(max_length=50)


@router.get("/board")
async def board(ctx: BusinessDep) -> dict[str, Any]:
    """Who the board pack is emailed to."""
    return {"emails": steering.board_emails(ctx.business)}


@router.put("/board")
async def set_board(body: BoardIn, ctx: AdminDep) -> dict[str, Any]:
    """The whole list. Nobody is emailed by this: sending a pack asks first, every time."""
    business: Business | None = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    if business is None:
        raise NotFound("Business not found")
    settings = dict(business.settings or {})
    emails = list(dict.fromkeys(str(e).lower() for e in body.emails))
    business.settings = {**settings, "strategy": {**(settings.get("strategy") or {}), "board_emails": emails}}
    return {"emails": emails}


def _pack(p: steering.BoardPack, waiting: bool = False) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "period": p.period,
        "status": p.status,
        "sections": p.sections,
        "decision_id": str(p.decision_id) if p.decision_id else None,
        "waiting": waiting,  # a card to send it is waiting for a yes right now
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "sent_at": p.sent_at.isoformat() if p.sent_at else None,
    }


async def _found(ctx: Any, period: str) -> steering.BoardPack:
    p: steering.BoardPack | None = await ctx.session.scalar(
        select(steering.BoardPack).where(steering.BoardPack.period == period).with_for_update()
    )
    if p is None:
        raise NotFound("No pack for that quarter")
    return p


@router.post("/board-packs", status_code=201)
async def build(body: PackIn, ctx: OwnerDep) -> dict[str, Any]:
    p = await steering.build_pack(ctx.session, await _business(ctx), body.period)
    return _pack(p, await steering.is_waiting(ctx.session, p))


@router.post("/board-packs/{period}/send")
async def send(period: str, ctx: OwnerDep) -> dict[str, Any]:
    """Ask to send a pack that has no card waiting. Nothing is emailed until the card gets a yes."""
    p = await steering.ask_to_send(ctx.session, await _business(ctx), await _found(ctx, period))
    return _pack(p, await steering.is_waiting(ctx.session, p))


@router.post("/board-packs/{period}/refresh")
async def refresh(period: str, ctx: OwnerDep) -> dict[str, Any]:
    """Read the records again for a pack that has not gone out."""
    return _pack(await steering.refresh_pack(ctx.session, await _business(ctx), await _found(ctx, period)))


@router.get("/board-packs")
async def packs(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(steering.BoardPack).order_by(steering.BoardPack.period.desc()))).scalars()
    return {"items": [_pack(p, await steering.is_waiting(ctx.session, p)) for p in list(rows)]}


@router.get("/board-packs/{period}/text", response_class=PlainTextResponse)
async def text(period: str, ctx: BusinessDep) -> str:
    p = await ctx.session.scalar(select(steering.BoardPack).where(steering.BoardPack.period == period))
    if p is None:
        raise NotFound("No pack for that quarter")
    return steering.render(await _business(ctx), p)
