"""Twin endpoints: the map of the business, one customer's whole story, and every deadline."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query

from projectx.api.deps import BusinessDep
from projectx.spine.twin import graph

router = APIRouter(prefix="/api/v1/b/{business_id}/twin", tags=["twin"])


@router.get("/ontology")
async def ontology(ctx: BusinessDep) -> dict[str, Any]:
    """What the business is made of, how the parts are linked, and how they affect each other."""
    return {**graph.ontology(), "holds": await graph.counts(ctx.session)}


@router.get("/customers/{contact_id}")
async def customer(contact_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """Everything the business knows about one customer, across every department."""
    return await graph.customer_story(ctx.session, ctx.business, contact_id)


@router.get("/deadlines")
async def deadlines(ctx: BusinessDep, days: int = Query(default=30, ge=1, le=365)) -> dict[str, Any]:
    """Every date the business is held to, from every department, overdue first."""
    return await graph.deadlines(ctx.session, ctx.business, days)
