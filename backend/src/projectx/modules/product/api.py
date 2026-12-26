"""Product endpoints: roadmap items, specs, releases."""

from __future__ import annotations

import base64
import uuid
from typing import Any

import orjson
from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select, tuple_

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import today_in
from projectx.modules.product import reliability
from projectx.modules.product import service as product
from projectx.modules.product.models import Item, Release
from projectx.modules.product.reliability_api import bug_view
from projectx.spine.incidents import Incident
from projectx.spine.ledger.service import Actor

router = APIRouter(prefix="/api/v1/b/{business_id}/product", tags=["product"])


class ItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="feature", pattern="^(feature|bug|chore)$")
    description: str = Field(default="", max_length=10_000)
    effort: int = Field(default=3, ge=1, le=5)


class ItemPatch(BaseModel):
    """What to change; a field left out (or sent as null) stays as it is."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    kind: str | None = Field(default=None, pattern="^(feature|bug|chore)$")
    status: str | None = Field(default=None, pattern="^(idea|planned|building|wont_do)$")
    effort: int | None = Field(default=None, ge=1, le=5)
    description: str | None = Field(default=None, max_length=10_000)


class ReleaseIn(BaseModel):
    version: str = Field(min_length=1, max_length=40)
    notes: str = Field(min_length=1, max_length=10_000)
    item_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


def _rank_cursor(i: Item) -> str:
    return base64.urlsafe_b64encode(orjson.dumps([i.score, str(i.id)])).decode().rstrip("=")


def _read_rank_cursor(cursor: str) -> tuple[float, uuid.UUID]:
    try:
        score, item_id = orjson.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        return float(score), uuid.UUID(item_id)
    except (ValueError, TypeError) as exc:
        raise ValidationFailed("Invalid cursor") from exc


@router.get("/items")
async def items(
    ctx: BusinessDep,
    status: str = "idea,planned,building",
    kind: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Most wanted first."""
    n = clamp_limit(limit if limit is not None else 200)
    q = select(Item).where(Item.status.in_(status.split(",")))
    if kind:
        q = q.where(Item.kind.in_(kind.split(",")))
    if cursor:
        q = q.where(tuple_(Item.score, Item.id) < _read_rank_cursor(cursor))
    rows = list((await ctx.session.execute(q.order_by(Item.score.desc(), Item.id.desc()).limit(n + 1))).scalars())
    more, rows = len(rows) > n, rows[:n]
    return {"items": [product.item_view(i) for i in rows], "next_cursor": _rank_cursor(rows[-1]) if more else None}


@router.get("/lookup/{record_id}")
async def lookup(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """A link carries only an id: say what it is, so the screen can open the right thing."""
    kinds: tuple[tuple[type[Any], str], ...] = (
        (Item, "product_item"),
        (Incident, "incident"),
        (Release, "release"),
        (reliability.Monitor, "monitor"),
    )
    for model, kind in kinds:
        if await ctx.session.get(model, record_id) is not None:
            return {"kind": kind, "id": str(record_id)}
    raise NotFound("Nothing here has that address")


@router.get("/items/{item_id}")
async def one_item(item_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """The item with what only its own page needs: who asked for it, its fix-by date, and where it went out."""
    item = await ctx.session.get(Item, item_id)
    if item is None:
        raise NotFound("Item not found")
    bug = None
    if item.kind == "bug":
        await reliability.triage_bugs(ctx.session, ctx.business, today_in(ctx.business.timezone))
        info = await ctx.session.scalar(select(reliability.BugInfo).where(reliability.BugInfo.item_id == item.id))
        bug = bug_view(info, item) if info else None
    release = await ctx.session.scalar(
        select(Release).where(Release.item_ids.contains([str(item.id)])).order_by(Release.created_at.desc()).limit(1)
    )
    return {
        **product.item_view(item),
        "bug": bug,
        "asked_by": await product.asked_by(ctx.session, item.id),
        "release": (await product.release_views(ctx.session, [release]))[0] if release else None,
    }


@router.post("/items", status_code=201)
async def add_item(body: ItemIn, ctx: EditorDep) -> dict[str, Any]:
    item = Item(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(item)
    await ctx.session.flush()
    await product.rerank(ctx.session, item)
    return product.item_view(item)


async def _item(ctx: BusinessDep, item_id: uuid.UUID) -> Item:
    item = await ctx.session.get(Item, item_id, with_for_update=True)
    if item is None:
        raise NotFound("Item not found")
    return item


@router.patch("/items/{item_id}")
async def update_item(item_id: uuid.UUID, body: ItemPatch, ctx: EditorDep) -> dict[str, Any]:
    item = await _item(ctx, item_id)
    changes = body.model_dump(exclude_none=True)
    if item.status == "shipped" and "status" in changes:
        raise Conflict("This already went out to customers. Add a new item for what comes next.")
    for k, v in changes.items():
        setattr(item, k, v)
    await product.rerank(ctx.session, item)
    return product.item_view(item)


@router.post("/items/{item_id}/spec", status_code=202)
async def spec(item_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    item = await _item(ctx, item_id)
    await product.request_spec(ctx.session, ctx.business_id, item)
    return product.item_view(item)


@router.post("/releases", status_code=201)
async def release(body: ReleaseIn, ctx: EditorDep) -> dict[str, Any]:
    r = await product.publish_release(
        ctx.session,
        ctx.business_id,
        version=body.version,
        notes=body.notes,
        item_ids=body.item_ids,
        actor=Actor.user(ctx.user.id),
    )
    return {
        **(await product.release_views(ctx.session, [r]))[0],
        "messages_to_approve": await product.messages_to_write(ctx.session, body.item_ids),
    }


@router.get("/releases")
async def releases(ctx: BusinessDep, cursor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    n = clamp_limit(limit)
    q = select(Release)
    if cursor:
        q = q.where(tuple_(Release.created_at, Release.id) < decode_cursor(cursor))
    rows = list(
        (await ctx.session.execute(q.order_by(Release.created_at.desc(), Release.id.desc()).limit(n + 1))).scalars()
    )
    more, rows = len(rows) > n, rows[:n]
    return {
        "items": await product.release_views(ctx.session, rows),
        "next_cursor": encode_cursor(rows[-1].created_at, rows[-1].id) if more else None,
    }
