"""The addresses the Ontology SDK calls, for one business and one person, and the page where keys are made.

A program is given `…/api/v1/b/<business>/sdk` as its address. The SDK adds the rest (`/api/v2/ontologies/…`) itself.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import DBAPIError

from projectx.api.deps import AdminDep, BusinessContext, ServicesDep, opened, optional_auth, require_auth
from projectx.kernel.errors import Unauthorized
from projectx.spine.map import records
from projectx.spine.ontology import asks, functions, keys, reads, wire
from projectx.spine.ontology.errors import SdkError, answer, not_supported, unknown
from projectx.spine.ontology.schema import Sight, Type
from projectx.spine.ontology.sets import Set, rid
from projectx.spine.tenancy.service import role_at_least

router = APIRouter(prefix="/api/v1/b/{business_id}/sdk/api/v2/ontologies", tags=["ontology"])
keys_router = APIRouter(prefix="/api/v1/b/{business_id}/sdk-keys", tags=["ontology"])


# ---------------------------------------------------------------- who is asking


@dataclass
class Caller:
    ctx: BusinessContext
    sight: Sight
    key_id: str | None = None
    can_ask: bool = True


async def _sight(ctx: BusinessContext) -> Sight:
    """What they see, with the business's own part of the map as it is this minute."""
    look = await records.look(ctx.session, ctx.business_id, ctx.user.id, ctx.role, ctx.areas)
    return Sight(ctx.business_id, ctx.role, look.areas, look.shape)


async def caller(business_id: uuid.UUID, request: Request, services: ServicesDep) -> AsyncIterator[Caller]:
    """A program with a key, or a page of ours with the person's own sign-in. Either way it is a member of this
    business, with that member's role and departments."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() == "bearer" and token:
        if not token.startswith(keys.STARTS):
            raise Unauthorized("This isn't a key of ours. Make one under Tools and extras.")
        held = await keys.holder(services, business_id, token)
        async with opened(services, business_id, held.user, request, present=False) as ctx:
            # Never more than the person who made it, and never an admin (keys.py says why).
            top = "viewer" if held.can == "read" else "editor"
            ctx.role = top if role_at_least(ctx.role, top) else ctx.role
            yield Caller(ctx, await _sight(ctx), str(held.key_id), held.can == "ask")
        return
    auth = await require_auth(request, services, await optional_auth(request, services))
    async with opened(services, business_id, auth.user, request) as ctx:
        yield Caller(ctx, await _sight(ctx))


CallerDep = Annotated[Caller, Depends(caller, scope="function")]


async def _here(ontology: str, who: CallerDep) -> Caller:
    if ontology not in (wire.ontology_rid(who.sight.business_id), "business"):
        raise unknown("OntologyNotFound", "ontology with this name at this address", ontology=ontology)
    return who


Here = Annotated[Caller, Depends(_here, scope="function")]
Asked = Annotated[dict[str, Any], Body()]


def _type(who: Caller, name: str) -> Type:
    found = who.sight.types.get(name)
    if found is None:
        raise unknown("ObjectTypeNotFound", f"object type called {name!r}", objectType=name)
    return found


async def _in_time(who: Caller, work: Any) -> Any:
    """One question may take the database only so long."""
    try:
        await reads.limit_time(who.ctx.session)
        return await work
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "57014":
            raise SdkError(
                "QueryTimeExceededLimit", "This took too long to work out. Ask for less at a time.", status=504
            ) from exc
        raise


# ---------------------------------------------------------------- the map


@router.get("")
async def ontologies(who: CallerDep) -> dict[str, Any]:
    return {"data": [wire.ontology(who.sight.business_id, who.ctx.business.name)]}


@router.get("/{ontology}")
async def ontology_(who: Here) -> dict[str, Any]:
    return wire.ontology(who.sight.business_id, who.ctx.business.name)


@router.get("/{ontology}/fullMetadata")
async def full(who: Here) -> dict[str, Any]:
    return wire.everything(who.sight, who.ctx.business.name)


@router.post("/{ontology}/metadata")
async def some(who: Here, body: Asked) -> dict[str, Any]:
    return wire.everything(who.sight, who.ctx.business.name, body)


@router.get("/{ontology}/objectTypes")
async def object_types(who: Here) -> dict[str, Any]:
    return {"data": [wire.object_type(t) for t in who.sight.types.values()]}


@router.get("/{ontology}/objectTypes/{name}")
async def object_type(name: str, who: Here) -> dict[str, Any]:
    return wire.object_type(_type(who, name))


@router.get("/{ontology}/objectTypes/{name}/fullMetadata")
async def object_type_full(name: str, who: Here) -> dict[str, Any]:
    return wire.object_full(_type(who, name))


@router.get("/{ontology}/objectTypes/{name}/outgoingLinkTypes")
async def link_types(name: str, who: Here) -> dict[str, Any]:
    return {"data": wire.links(_type(who, name))}


@router.get("/{ontology}/objectTypes/{name}/outgoingLinkTypes/{link}")
async def link_type(name: str, link: str, who: Here) -> dict[str, Any]:
    t = _type(who, name)
    Set.link(t, link)
    return next(x for x in wire.links(t) if x["apiName"] == link)


@router.get("/{ontology}/actionTypes")
async def action_types(who: Here) -> dict[str, Any]:
    return {"data": [wire.action_type(a, who.sight) for a in asks.offered(who.sight).values()]}


@router.get("/{ontology}/actionTypes/{name}")
async def action_type(name: str, who: Here) -> dict[str, Any]:
    return wire.action_type(asks.find(who.sight, name), who.sight)


@router.get("/{ontology}/queryTypes")
async def query_types(who: Here) -> dict[str, Any]:
    return {"data": [wire.query_type(name) for name in functions.every()]}


@router.get("/{ontology}/queryTypes/{name}")
async def query_type(name: str, who: Here, version: str | None = None) -> dict[str, Any]:
    if version not in (None, functions.version(functions.find(name))):
        raise SdkError("QueryVersionNotFound", f"{name} has no version {version}.", status=404, query=name)
    return wire.query_type(name)


@router.get("/{ontology}/interfaceTypes")
async def interface_types(who: Here) -> dict[str, Any]:
    return {"data": []}


# ---------------------------------------------------------------- reading


@router.get("/{ontology}/objects/{name}")
async def objects_of(
    name: str,
    who: Here,
    page_size: int | None = Query(None, alias="pageSize"),
    page_token: str | None = Query(None, alias="pageToken"),
    chosen: list[str] = Query(default_factory=list, alias="select"),
) -> Any:
    body = {
        "objectSet": {"type": "base", "objectType": name},
        "pageSize": page_size,
        "pageToken": page_token,
        "select": chosen,
    }
    return await _in_time(who, reads.page(who.ctx.session, who.sight, body))


@router.get("/{ontology}/objects/{name}/{key}")
async def object_(name: str, key: str, who: Here) -> Any:
    t = _type(who, name)
    return await _in_time(who, reads.whole(who.ctx.session, who.sight, t, key))


def _linked(t: Type, key: str, link: str) -> dict[str, Any]:
    return {"type": "searchAround", "link": link, "objectSet": {"type": "static", "objects": [rid(t, key)]}}


@router.get("/{ontology}/objects/{name}/{key}/links/{link}")
async def linked(
    name: str,
    key: str,
    link: str,
    who: Here,
    page_size: int | None = Query(None, alias="pageSize"),
    page_token: str | None = Query(None, alias="pageToken"),
) -> Any:
    t = _type(who, name)
    await _in_time(who, reads.one(who.ctx.session, who.sight, t, key))
    body = {"objectSet": _linked(t, key, link), "pageSize": page_size, "pageToken": page_token}
    return await _in_time(who, reads.page(who.ctx.session, who.sight, body))


@router.get("/{ontology}/objects/{name}/{key}/links/{link}/{other}")
async def linked_one(name: str, key: str, link: str, other: str, who: Here) -> Any:
    t = _type(who, name)
    to = _type(who, Set.link(t, link).to)
    where = {"type": "eq", "field": to.primary, "value": other}
    body = {"objectSet": {"type": "filter", "objectSet": _linked(t, key, link), "where": where}, "pageSize": 1}
    found = (await _in_time(who, reads.page(who.ctx.session, who.sight, body)))["data"]
    if not found:
        raise unknown("LinkedObjectNotFound", "object with this id on that link", linkType=link)
    return found[0]


@router.post("/{ontology}/objectSets/loadObjects")
async def load(who: Here, body: Asked) -> Any:
    return await _in_time(who, reads.page(who.ctx.session, who.sight, body))


@router.post("/{ontology}/objectSets/aggregate")
async def aggregate(who: Here, body: Asked) -> Any:
    return await _in_time(who, reads.aggregate(who.ctx.session, who.sight, body))


# ---------------------------------------------------------------- doing


@router.post("/{ontology}/actions/{name}/apply")
async def apply(name: str, who: Here, body: Asked) -> Any:
    if not who.can_ask:
        asks.find(who.sight, name)
        raise SdkError("ApplyActionPermissionDenied", "This key can only read.", status=403, action=name)
    return await asks.apply(who.ctx, who.sight, name, body, who.key_id)


@router.post("/{ontology}/actions/{name}/applyBatch")
async def apply_batch(name: str, who: Here) -> Any:
    raise not_supported("Ask for one thing at a time. Each one is a card that a person reads.", action=name)


@router.post("/{ontology}/queries/{name}/execute", response_model=None)
async def execute(name: str, who: Here, body: Asked, version: str | None = None) -> dict[str, Any] | JSONResponse:
    out = await functions.run(who.ctx, name, {"version": version, **body})
    if not out["ok"]:  # answered, not raised, so the toolbox keeps its record of the try
        return answer(400, "QueryEncounteredUserFacingError", str(out["error"]), {"message": str(out["error"])})
    return {"value": out["value"]}


@router.api_route("/{ontology}/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def anything_else(rest: str, who: Here) -> Response:
    raise not_supported("This part of the SDK isn't supported here. docs/ONTOLOGY.md lists what is.", address=rest)


# ---------------------------------------------------------------- keys: made and taken back by a signed-in admin


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    can: str = Field(default="read", pattern="^(read|ask)$")
    days: int = 90


@keys_router.get("")
async def all_keys(ctx: AdminDep) -> dict[str, Any]:
    base = str(ctx.services.settings.base_url).rstrip("/")
    return {
        "items": await keys.listing(ctx.session),
        "address": f"{base}/api/v1/b/{ctx.business_id}/sdk",
        "ontology": wire.ontology_rid(ctx.business_id),
        "days": list(keys.DAYS),
    }


@keys_router.post("", status_code=201)
async def new_key(body: KeyIn, ctx: AdminDep) -> dict[str, Any]:
    """The key's text is in this answer and nowhere else, ever again."""
    key, token = await keys.make(ctx.session, ctx.business_id, ctx.user, name=body.name, can=body.can, days=body.days)
    return {**keys.view(key, ctx.user.name), "key": token}


@keys_router.post("/{key_id}/take-back")
async def take_back(key_id: uuid.UUID, ctx: AdminDep) -> dict[str, Any]:
    return keys.view(await keys.take_back(ctx.session, key_id, ctx.user.id), None)
