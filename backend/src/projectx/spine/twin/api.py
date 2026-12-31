"""Twin endpoints: the map of the business, one customer's whole story, and every deadline."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Path, Query

from projectx.api.deps import BusinessDep
from projectx.kernel.pagination import clamp_limit
from projectx.spine.twin import browse, graph, object_view, objects
from projectx.spine.twin.cash_loop import PATH

router = APIRouter(prefix="/api/v1/b/{business_id}/twin", tags=["twin"])


@router.get("/ontology")
async def ontology(ctx: BusinessDep) -> dict[str, Any]:
    """What the business is made of, how the parts are linked, and how they affect each other."""
    return {**graph.ontology(), "holds": await graph.counts(ctx.session)}


@router.get("/objects")
async def object_types(ctx: BusinessDep) -> dict[str, Any]:
    """Every kind of object, with its properties, links both ways, actions and the packs that work on it."""
    return {"cash_loop": list(PATH), "types": objects.types_view()}


@router.get("/words")
async def words(ctx: BusinessDep) -> dict[str, dict[str, str]]:
    """The plain names of every kind, event, skill, action and department, for screens that show the records."""
    from projectx.spine.map import records

    look = await records.look(ctx.session, ctx.business_id, ctx.user.id, ctx.role, ctx.areas)
    said = browse.words()
    return {**said, "kinds": {**said["kinds"], **{k.key: k.title for k in look.shape.kinds}}}


@router.get("/kinds")
async def kinds(ctx: BusinessDep) -> dict[str, Any]:
    """Every kind of thing the business has, and how many of each there are now: the built-in ones, and its own."""
    from projectx.spine.map import records

    look = await records.look(ctx.session, ctx.business_id, ctx.user.id, ctx.role, ctx.areas)
    held = await records.counts(look)
    own = [
        {
            "kind": k.key,
            "title": k.title,
            "many": k.many,
            "department": k.department,
            "what": k.what,
            "on_cash_loop": False,
            "count": held[k.key],
            "own": True,
        }
        for k in look.shape.kinds
    ]
    return {"items": [*await browse.kinds(ctx.session, ctx.business_id, ctx.role), *own]}


@router.get("/objects/{kind}")
async def of_one_kind(
    ctx: BusinessDep,
    kind: str = Path(max_length=40),
    q: str | None = Query(default=None, max_length=120),
    of_kind: str | None = Query(default=None, max_length=40),
    of_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """The business's invoices, customers, jobs… newest first; `q` looks in their names, and `of_kind` with `of_id`
    keeps those linked to one object (one customer's invoices)."""
    return await browse.listing(
        ctx.session,
        ctx.business_id,
        kind,
        q=q,
        cursor=cursor,
        limit=clamp_limit(limit),
        role=ctx.role,
        of=(of_kind, of_id) if of_kind and of_id else None,
    )


@router.get("/objects/{kind}/{object_id}")
async def one_object(
    ctx: BusinessDep,
    kind: str = Path(max_length=40),
    object_id: str = Path(max_length=120),
) -> dict[str, Any]:
    """One object, whole: properties, links both ways, actions, owner and rules, and its trace."""
    return await object_view.view(ctx.session, ctx.business, kind, object_id, role=ctx.role)


@router.get("/customers/{contact_id}")
async def customer(contact_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """Everything the business knows about one customer, across every department."""
    return await graph.customer_story(ctx.session, ctx.business, contact_id)


@router.get("/deadlines")
async def deadlines(
    ctx: BusinessDep,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=200, ge=1, le=2000),
) -> dict[str, Any]:
    """Every date the business is held to, from every department, overdue first. `total` says when there are more."""
    return await graph.deadlines(ctx.session, ctx.business, days, limit)
