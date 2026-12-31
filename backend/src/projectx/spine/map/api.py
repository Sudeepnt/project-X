"""The map's addresses: for the people of the business, and for our people who look after it.

The business: the map as this person sees it, the things on it, and (owner and admins who see the whole business) the
editor. Our people: the editor only. There is no address here that gives them a record, a name or a value; the editor
shows counts.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import AdminDep, AuthDep, BusinessContext, BusinessDep, EditorDep, ServicesDep
from projectx.kernel.errors import Forbidden
from projectx.kernel.pagination import clamp_limit
from projectx.services import Services
from projectx.spine.bench import clients
from projectx.spine.identity.models import User
from projectx.spine.identity.service import AuthContext
from projectx.spine.map import acts, records, starters, versions
from projectx.spine.map.records import Look
from projectx.spine.map.versions import Editor
from projectx.spine.tenancy.models import Membership
from projectx.spine.tenancy.service import role_at_least

router = APIRouter(prefix="/api/v1/b/{business_id}/map", tags=["map"])
desk_router = APIRouter(prefix="/api/v1/bench/map/{business_id}", tags=["human help: Project X operators"])


async def _look(ctx: BusinessDep) -> Look:
    return await records.look(ctx.session, ctx.business_id, ctx.user.id, ctx.role, ctx.areas)


async def _changing(ctx: EditorDep) -> Look:
    return await records.look(ctx.session, ctx.business_id, ctx.user.id, ctx.role, ctx.areas)


LookDep = Annotated[Look, Depends(_look, scope="function")]
ChangeDep = Annotated[Look, Depends(_changing, scope="function")]


# ---------------------------------------------------------------- the map, and the things on it


@router.get("")
async def the_map(ctx: BusinessDep, look: LookDep) -> dict[str, Any]:
    """The business's own part of the map, as this person sees it."""
    held = await records.counts(look)
    people = await ctx.session.execute(
        select(User.id, User.name)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.business_id == ctx.business_id)
        .order_by(User.name)
    )
    s = look.shape
    return {
        "version": look.version,
        "kinds": [
            {
                **k.model_dump(mode="json", exclude={"actions", "hidden", "id"}),
                "count": held[k.key],
                "stands": k.stands.key if k.stands is not None else None,
                "links": [
                    {"link": x.key, "title": x.title, "to": x.to, "many": x.many, "required": x.required}
                    for x in s.out_of(k.key)
                ],
            }
            for k in s.kinds
        ],
        "on": sorted({e.kind for e in s.extras} | {x.to for x in s.links}),
        "people": [{"id": str(i), "name": n} for i, n in people.tuples()],
        "may_change": look.may_change,
        "may_edit_map": role_at_least(ctx.role, "admin") and not ctx.areas,
    }


@router.get("/find")
async def find(look: LookDep, kind: str, q: str = "") -> dict[str, Any]:
    """Things of one kind by name, to pick one to link to."""
    return {"items": await records.find(look, kind, q[:200])}


@router.get("/search")
async def search(look: LookDep, q: Annotated[str, Query(min_length=2, max_length=200)]) -> dict[str, Any]:
    return {"items": await records.search(look, q)}


@router.get("/things/{kind}")
async def things(
    kind: str,
    look: LookDep,
    q: str | None = None,
    stands: str | None = None,
    to: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    return await records.listing(look, kind, q=q, stands=stands, to=to, cursor=cursor, limit=clamp_limit(limit))


@router.get("/things/{kind}/board")
async def board(kind: str, look: LookDep) -> dict[str, Any]:
    return await records.board(look, kind)


@router.get("/things/{kind}/gone")
async def gone(kind: str, look: LookDep) -> dict[str, Any]:
    return {"items": await records.gone(look, kind)}


class NewIn(BaseModel):
    name: str = Field(max_length=1000)
    values: dict[str, Any] = Field(default_factory=dict)
    links: dict[str, Any] = Field(default_factory=dict)  # link -> the id it leads to, or several


@router.post("/things/{kind}", status_code=201)
async def add(kind: str, body: NewIn, look: ChangeDep) -> dict[str, Any]:
    r = await records.create(look, kind, body.name, body.values, body.links)
    return await records.view(look, r.id)


@router.get("/thing/{record_id}")
async def thing(record_id: uuid.UUID, look: LookDep) -> dict[str, Any]:
    return await records.view(look, record_id)


class ChangeIn(BaseModel):
    name: str | None = Field(default=None, max_length=1000)
    values: dict[str, Any] = Field(default_factory=dict)
    links: dict[str, Any] = Field(default_factory=dict)


@router.patch("/thing/{record_id}")
async def change(record_id: uuid.UUID, body: ChangeIn, look: ChangeDep) -> dict[str, Any]:
    await records.change(look, record_id, body.name, body.values, body.links)
    return await records.view(look, record_id)


@router.delete("/thing/{record_id}", status_code=204)
async def remove(record_id: uuid.UUID, look: ChangeDep) -> Response:
    await records.remove(look, record_id)
    return Response(status_code=204)


@router.post("/thing/{record_id}/restore")
async def restore(record_id: uuid.UUID, look: ChangeDep) -> dict[str, Any]:
    await records.restore(look, record_id)
    return await records.view(look, record_id)


class ActIn(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    new: dict[str, Any] | None = None  # what it adds: its name and its answers


@router.post("/thing/{record_id}/actions/{action}")
async def act(record_id: uuid.UUID, action: str, body: ActIn, look: ChangeDep) -> dict[str, Any]:
    """Do one of the business's own actions. It is done at once, or it waits for a yes."""
    return await acts.ask(look, record_id, action, body.values, body.new)


@router.get("/on/{kind}/{thing_id}")
async def on(kind: str, thing_id: uuid.UUID, look: LookDep) -> dict[str, Any]:
    """What the business's own map adds to a built-in thing: own details, and own things linked to it."""
    return await records.on(look, kind, thing_id)


class DetailsIn(BaseModel):
    values: dict[str, Any]


@router.put("/on/{kind}/{thing_id}")
async def set_on(kind: str, thing_id: uuid.UUID, body: DetailsIn, look: ChangeDep) -> dict[str, Any]:
    await records.set_on(look, kind, thing_id, body.values)
    return await records.on(look, kind, thing_id)


# ---------------------------------------------------------------- the editor, the same for both sides


class DraftIn(BaseModel):
    shape: dict[str, Any]
    rev: int = Field(ge=0)


class PublishIn(BaseModel):
    note: str = Field(default="", max_length=300)


def _whole(ctx: BusinessContext) -> BusinessContext:
    if ctx.areas:
        raise Forbidden("The map is for people who see the whole business. Ask the owner.")
    return ctx


async def _ours(ctx: AdminDep) -> tuple[AsyncSession, uuid.UUID, Editor]:
    _whole(ctx)
    return ctx.session, ctx.business_id, Editor("client", ctx.user.id, ctx.user.name or "")


@asynccontextmanager
async def _desk(services: Services, auth: AuthContext, business_id: uuid.UUID) -> AsyncIterator[Any]:
    async with services.db.session() as session:
        await clients.their_client(session, auth.user, business_id)
        op = await clients._operator(session, auth.user)
        name = op.display_name if op is not None else auth.user.name
    async with services.db.tenant(business_id) as session:
        yield session, business_id, Editor("projectx", auth.user.id, name or "")


async def _theirs(business_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> AsyncIterator[Any]:
    async with _desk(services, auth, business_id) as found:
        yield found


Working = tuple[AsyncSession, uuid.UUID, Editor]


def _editor(on: APIRouter, at: str, dep: Any) -> None:
    """The same addresses for the business and for our people; only who may come in differs."""

    @on.get(f"{at}")
    async def editing(w: Working = dep) -> dict[str, Any]:
        """The map to work on: the draft, or the one in use."""
        return await versions.editing(w[0], w[1])

    @on.put(f"{at}")
    async def save(body: DraftIn, w: Working = dep) -> dict[str, Any]:
        await versions.save(w[0], w[1], body.shape, body.rev, w[2])
        return await versions.editing(w[0], w[1])

    @on.delete(f"{at}")
    async def throw_away(w: Working = dep) -> dict[str, Any]:
        await versions.throw_away(w[0], w[1])
        return await versions.editing(w[0], w[1])

    @on.get(f"{at}/pieces")
    async def pieces(w: Working = dep) -> dict[str, Any]:
        """Ready-made pieces to start from."""
        return {"items": starters.listing(await versions.working(w[0], w[1]))}

    @on.post(f"{at}/pieces/{{piece}}")
    async def start(piece: str, w: Working = dep) -> dict[str, Any]:
        await versions.start_from(w[0], w[1], piece, w[2])
        return await versions.editing(w[0], w[1])

    @on.get(f"{at}/changes")
    async def changes(w: Working = dep) -> dict[str, Any]:
        """What publishing would do, in words, with how many records each part touches."""
        return await versions.comparison(w[0], w[1], w[2].side)

    @on.post(f"{at}/publish")
    async def publish(body: PublishIn, w: Working = dep) -> dict[str, Any]:
        return await versions.publish(w[0], w[1], w[2], body.note)

    @on.get(f"{at}/versions")
    async def history(w: Working = dep) -> dict[str, Any]:
        return {"items": await versions.history(w[0], w[1])}

    @on.post(f"{at}/versions/{{number}}/back")
    async def back(number: int, w: Working = dep) -> dict[str, Any]:
        """That version again, as a new one."""
        return await versions.go_back(w[0], w[1], number, w[2])


_editor(router, "/edit", Depends(_ours, scope="function"))
_editor(desk_router, "/edit", Depends(_theirs, scope="function"))
