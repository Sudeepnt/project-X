"""Twin endpoints: the map of the business, one customer's whole story, and every deadline."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Path, Query

from projectx.api.deps import BusinessDep
from projectx.spine.twin import graph, object_view, objects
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


@router.get("/objects/{kind}/{object_id}")
async def one_object(
    ctx: BusinessDep,
    kind: str = Path(max_length=40),
    object_id: str = Path(max_length=120),
) -> dict[str, Any]:
    """One object, whole: properties, links both ways, actions, owner and rules, and its trace."""
    return await object_view.view(ctx.session, ctx.business, kind, object_id)


@router.get("/customers/{contact_id}")
async def customer(contact_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """Everything the business knows about one customer, across every department."""
    return await graph.customer_story(ctx.session, ctx.business, contact_id)


@router.get("/deadlines")
async def deadlines(ctx: BusinessDep, days: int = Query(default=30, ge=1, le=365)) -> dict[str, Any]:
    """Every date the business is held to, from every department, overdue first."""
    return await graph.deadlines(ctx.session, ctx.business, days)
