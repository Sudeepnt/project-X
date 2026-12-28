"""The world outside, for the business and for our own people.

The business (`/api/v1/b/{business_id}/strategy/world`): what came out that touches what it sells, what it could
mean in its own figures, what to charge instead, and what is watched for it.

Our own people (`/api/v1/bench/world`): everything that was found, checked, corrected, dropped or added by hand, with
the clients they look after that it touches; and how each source is doing.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AuthDep, BusinessDep, EditorDep, ServicesDep
from projectx.kernel.time import today_in, utcnow
from projectx.modules.strategy import outside, outside_desk
from projectx.modules.strategy.engine import knows, questions
from projectx.modules.strategy.models import Watch
from projectx.spine.tenancy.models import Business
from projectx.spine.world import collect, figures, sources, work
from projectx.spine.world.models import WorldSource

router = APIRouter(prefix="/api/v1/b/{business_id}/strategy/world", tags=["the world outside"])
desk_router = APIRouter(prefix="/api/v1/bench/world", tags=["the world outside: Project X people"])


class WatchIn(BaseModel):
    kind: Literal["work", "words", "page"]
    value: str = Field(min_length=1, max_length=500)


class AnswerIn(BaseModel):
    answer: Literal["watching", "not_us", "acted"]


class PriceIn(BaseModel):
    line: str = Field(min_length=1, max_length=300, description="a line on the price list")
    new_minor: int = Field(gt=0, le=10**12)
    test: bool = Field(default=False, description="true: try it on half of the new offers first")


class ItemIn(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    summary: str | None = Field(default=None, max_length=1000)
    kind: Literal["release", "price", "rule", "news"] | None = None
    work: list[str] | None = Field(default=None, max_length=5)
    price_text: str | None = Field(default=None, max_length=60)
    countries: list[str] | None = Field(default=None, max_length=60)
    note: str | None = Field(default=None, max_length=600, description="shown to every client it touches")


class NewItemIn(ItemIn):
    url: str = Field(min_length=4, max_length=800)
    published_on: date | None = None


class LinkIn(BaseModel):
    url: str = Field(min_length=4, max_length=800)


class FeedIn(BaseModel):
    url: str = Field(min_length=4, max_length=500)
    name: str = Field(default="", max_length=120)
    kind: Literal["release", "price", "rule", "news"] = "news"


# ---------------------------------------------------------------- the business


def _watch(w: Watch) -> dict[str, Any]:
    seen = w.seen or {}
    return {
        "id": str(w.id),
        "kind": w.kind,
        "value": w.value,
        "label": w.label or w.value,
        "origin": w.origin,
        "prices": seen.get("prices", [])[:12],
        "read_on": seen.get("read_on"),
        "problem": seen.get("problem", ""),
    }


ANSWERED_DAYS = 3


async def _overview(session: Any, business: Business) -> dict[str, Any]:
    today = today_in(business.timezone)
    rise = await figures.inflation(session, business.country, today)
    rates = await figures.rates(session, business.currency, today)
    names = {x.key: x.name for x in sources.all_sources()}
    answered = {
        r.key: r.worked_at
        for r in await session.scalars(select(WorldSource).where(WorldSource.key.in_(names)))
        if r.worked_at is not None
    }
    looked = max(answered.values(), default=None)
    # once reading has begun, only a source that really answered lately is named
    lately = [n for k, n in names.items() if k in answered and utcnow() - answered[k] < timedelta(days=ANSWERED_DAYS)]
    told = await outside.when_told(session)
    watch = await session.scalars(select(Watch).where(Watch.active).order_by(Watch.kind.desc(), Watch.label))
    return {
        "currency": business.currency,
        "items": await outside.listing(session, business),
        "watch": [_watch(w) for w in watch],
        "looked_at": looked.isoformat() if looked else None,
        "told_at": told.isoformat() if told else None,
        "sources": lately if looked else list(names.values()),
        "inflation": {"per_year": rise.value, "as_of": rise.as_of, "source": rise.source, "url": rise.url}
        if rise is not None
        else None,
        "rates": [
            {"currency": c, "worth": r.value, "as_of": r.as_of, "source": r.source, "url": r.url}
            for c, r in sorted(rates.items())
        ],
        "kinds_of_work": [{"key": w.key, "name": w.name} for w in work.all_work()],
    }


@router.get("")
async def overview(ctx: BusinessDep) -> dict[str, Any]:
    """What is new outside about what this business sells, what it could mean, and what is watched."""
    return await _overview(ctx.session, ctx.business)


@router.get("/answered")
async def answered(ctx: BusinessDep) -> dict[str, Any]:
    return {"items": await outside.listing(ctx.session, ctx.business, answered=True)}


@router.get("/knows")
async def what_it_knows(ctx: BusinessDep) -> dict[str, Any]:
    """What the simulation reads from each department, how much of it, and how fresh it is."""
    return {"departments": await knows.read(ctx.session, ctx.business)}


@router.post("/watch", status_code=201)
async def watch_more(body: WatchIn, ctx: EditorDep) -> dict[str, Any]:
    """Watch a kind of work, some words, or a page that shows a price. Words are sent to public sites as they are."""
    row = await outside.add_watch(ctx.session, ctx.business, body.kind, body.value, ctx.user.id)
    if row.kind == "words":
        await collect.want(ctx.session, [], [row.value])
    await outside.queue_look(ctx.session, ctx.business_id, soon=True)
    return _watch(row)


@router.delete("/watch/{watch_id}", status_code=204)
async def watch_less(watch_id: uuid.UUID, ctx: EditorDep) -> None:
    await outside.remove_watch(ctx.session, watch_id)


@router.post("/look", status_code=202)
async def look_now(ctx: EditorDep) -> dict[str, Any]:
    """Look again at what is known outside, now."""
    await outside.queue_look(ctx.session, ctx.business_id, soon=True)
    return {"status": "queued"}


@router.post("/{outside_id}/answer")
async def answer(outside_id: uuid.UUID, body: AnswerIn, ctx: EditorDep) -> dict[str, Any]:
    row = await outside.answer(ctx.session, ctx.business, outside_id, body.answer, ctx.user.id)
    return {"id": str(row.id), "answer": row.answer}


@router.post("/{outside_id}/price", status_code=202)
async def new_price(outside_id: uuid.UUID, body: PriceIn, ctx: EditorDep) -> dict[str, Any]:
    """Lower a price because of it: as the usual price card that waits for a yes, or on half of the new offers."""
    return await outside.new_price(
        ctx.session, ctx.business, outside_id, body.line, body.new_minor, test=body.test, user_id=ctx.user.id
    )


# ---------------------------------------------------------------- our own people


@desk_router.get("")
async def desk_list(
    auth: AuthDep,
    services: ServicesDep,
    show: str = "new",
    search: str = "",
    offset: int = Query(default=0, ge=0, le=5000),
) -> dict[str, Any]:
    async with services.db.session() as session:
        return await outside_desk.listing(session, auth.user, show, search, offset)


@desk_router.get("/where")
async def desk_where(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Every source with how it is doing, the feeds we follow, and the public figures in use."""
    async with services.db.session() as session:
        await outside_desk.round_of(session, auth.user)
        return await outside_desk.where(session)


@desk_router.post("/read")
async def desk_read_link(body: LinkIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Open a link and fill in what can be read from it."""
    async with services.db.session() as session:
        await outside_desk.round_of(session, auth.user)
    return await outside_desk.read_page(body.url)


@desk_router.post("/items", status_code=201)
async def desk_add(body: NewItemIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        await outside_desk.round_of(session, auth.user)
        row = await outside_desk.add(session, auth.user.id, body.model_dump(exclude_none=True))
        return outside_desk.view(row, [])


@desk_router.post("/items/{item_id}/check")
async def desk_check(item_id: uuid.UUID, body: ItemIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """It is right: the clients it touches may be told. Anything corrected on the way is sent along."""
    async with services.db.session() as session:
        await outside_desk.round_of(session, auth.user)
        row = await outside_desk.check(session, auth.user.id, item_id, body.model_dump(exclude_none=True))
        return outside_desk.view(row, [])


@desk_router.post("/items/{item_id}/drop")
async def desk_drop(item_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        await outside_desk.round_of(session, auth.user)
        row = await outside_desk.drop(session, auth.user.id, item_id)
        return outside_desk.view(row, [])


@desk_router.post("/feeds", status_code=201)
async def desk_add_feed(body: FeedIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        await outside_desk.round_of(session, auth.user)
        row = await outside_desk.add_feed(session, auth.user.id, body.url, body.name, body.kind)
        return {"id": str(row.id), "name": row.name, "url": row.url, "kind": row.kind}


@desk_router.delete("/feeds/{feed_id}", status_code=204)
async def desk_stop_feed(feed_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> None:
    async with services.db.session() as session:
        await outside_desk.round_of(session, auth.user)
        await outside_desk.stop_feed(session, feed_id)


@desk_router.get("/businesses/{business_id}")
async def desk_one(business_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """One client's list as they see it, and what the simulation knows about them."""
    async with services.db.session() as session:
        await questions.looks_after(session, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        assert business is not None
        return {
            "business": {"id": str(business.id), "name": business.name},
            **await _overview(session, business),
            "departments": await knows.read(session, business),
        }
