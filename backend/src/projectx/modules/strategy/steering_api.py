"""Price suggestion, price tests and changes, and the quarterly board pack."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound
from projectx.modules.strategy import steering
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/strategy", tags=["strategy"])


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
    test_minor: int = Field(gt=0)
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
    new_minor: int = Field(gt=0)
    why: str = Field(default="The founder asked for it.", max_length=300)


@router.post("/pricing/changes", status_code=201)
async def change(body: ChangeIn, ctx: EditorDep) -> dict[str, str]:
    did = await steering.propose_change(ctx.session, await _business(ctx), body.line, body.new_minor, why=body.why)
    return {"decision_id": str(did)}


class PackIn(BaseModel):
    period: str = Field(pattern=r"^\d{4}-Q[1-4]$")


def _pack(p: steering.BoardPack) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "period": p.period,
        "status": p.status,
        "sections": p.sections,
        "decision_id": str(p.decision_id) if p.decision_id else None,
        "sent_at": p.sent_at.isoformat() if p.sent_at else None,
    }


@router.post("/board-packs", status_code=201)
async def build(body: PackIn, ctx: OwnerDep) -> dict[str, Any]:
    return _pack(await steering.build_pack(ctx.session, await _business(ctx), body.period))


@router.get("/board-packs")
async def packs(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(steering.BoardPack).order_by(steering.BoardPack.period.desc()))).scalars()
    return {"items": [_pack(p) for p in rows]}


@router.get("/board-packs/{period}/text", response_class=PlainTextResponse)
async def text(period: str, ctx: BusinessDep) -> str:
    p = await ctx.session.scalar(select(steering.BoardPack).where(steering.BoardPack.period == period))
    if p is None:
        raise NotFound("No pack for that quarter")
    return steering.render(await _business(ctx), p)
