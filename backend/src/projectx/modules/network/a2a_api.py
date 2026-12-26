"""A2A endpoints: each listed member's public agent card and JSON-RPC endpoint; the founder's inbox, replies and
outbound conversations; and AP2-style mandates (sign, list, withdraw, verify)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep, ServicesDep
from projectx.kernel.errors import NotFound
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.modules.network import a2a
from projectx.modules.network.village import mandate_of
from projectx.spine import mandates
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.tenancy.models import Business

public_router = APIRouter(tags=["A2A (public)"])
router = APIRouter(prefix="/api/v1/b/{business_id}/network", tags=["network: A2A and mandates"])
verify_router = APIRouter(prefix="/api/v1/public/mandates", tags=["public"])


@public_router.get("/a2a/{member_id}/.well-known/agent-card.json")
async def agent_card(member_id: uuid.UUID, services: ServicesDep) -> dict[str, Any]:
    return a2a.card(await a2a.listed(services, member_id), services.settings.base_url)


@public_router.get("/a2a/{member_id}/jwks.json")
async def member_jwks(member_id: uuid.UUID, services: ServicesDep) -> dict[str, Any]:
    member = await a2a.listed(services, member_id)
    async with services.db.session() as session:
        return await mandates.jwks(session, member.business_id)


@public_router.post("/a2a/{member_id}")
async def rpc(member_id: uuid.UUID, request: Request, services: ServicesDep) -> JSONResponse:
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
    if not isinstance(body, dict):
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}})
    try:
        return JSONResponse(await a2a.handle(services, member_id, body))
    except NotFound:
        return JSONResponse(
            {"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32001, "message": "No agent here"}},
            status_code=404,
        )


class VerifyIn(BaseModel):
    token: str = Field(min_length=10, max_length=4000)


@verify_router.post("/verify")
async def verify(body: VerifyIn, services: ServicesDep) -> dict[str, Any]:
    """The claims, and whose they are: a real permission says little to a person who can't see who signed it."""
    claims = await mandates.verify(services, body.token)
    async with services.db.session() as session:
        signer = await session.get(Business, uuid.UUID(str(claims["iss"]).rsplit("/", 1)[-1]))
    return {"valid": True, "business": signer.name if signer else None, "claims": claims}


@router.get("/a2a/inbox")
async def inbox(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(a2a.A2ATask).order_by(a2a.A2ATask.updated_at.desc()).limit(100))
    tasks = list(rows.scalars())
    asked = await a2a.latest_decisions(ctx.session, "a2a_task", [t.id for t in tasks])
    return {"items": [{**a2a.inbox_view(t), "last_decision": asked.get(str(t.id))} for t in tasks]}


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    done: bool = False


@router.post("/a2a/inbox/{task_id}/reply", status_code=202)
async def reply(task_id: uuid.UUID, body: ReplyIn, ctx: EditorDep) -> dict[str, Any]:
    t = await ctx.session.get(a2a.A2ATask, task_id)
    if t is None:
        raise NotFound("Conversation not found")
    a2a.check_never_share(await mandate_of(ctx.session, ctx.business), body.text)
    out = await propose(
        ctx.session,
        ctx.business_id,
        Proposal(
            action_type=a2a.REPLY.key,
            title=f"Reply to {t.remote_agent}"[:200],
            summary=body.text[:300],
            payload={"task_id": str(t.id), "text": body.text, "done": body.done},
            subject=("a2a_task", t.id),
            requested_by=f"user:{ctx.user.id}",
        ),
    )
    return {"decision_id": str(out.decision_id) if out.decision_id else None, "decision": out.status}


class OutboundIn(BaseModel):
    agent_url: str = Field(min_length=10, max_length=500)
    text: str = Field(min_length=1, max_length=4000)
    offer: a2a.OfferForm | None = None


@router.post("/a2a/outbound", status_code=202)
async def outbound(body: OutboundIn, ctx: EditorDep) -> dict[str, Any]:
    a2a.check_never_share(
        await mandate_of(ctx.session, ctx.business), body.text, body.offer.scope if body.offer else ""
    )
    card, card_url = await a2a.fetch_card(body.agent_url)
    o = a2a.A2AOutbound(
        business_id=ctx.business_id,
        agent_url=card_url,
        agent_name=a2a.clean(str(card.get("name", "")), 200),
        endpoint=card["url"],
        context_id=str(uuid.uuid4()),
    )
    ctx.session.add(o)
    await ctx.session.flush()
    out = await propose(
        ctx.session,
        ctx.business_id,
        Proposal(
            action_type=a2a.SEND.key,
            title=f"Message {o.agent_name or 'an outside agent'}"[:200],
            summary=body.text[:300],
            payload={
                "outbound_id": str(o.id),
                "text": body.text,
                "offer": body.offer.model_dump(mode="json") if body.offer else None,
            },
            subject=("a2a_outbound", o.id),
            requested_by=f"user:{ctx.user.id}",
        ),
    )
    o.decision_id = out.decision_id
    return {**a2a.outbound_view(o), "decision": out.status}


@router.get("/a2a/outbound")
async def outbound_list(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(a2a.A2AOutbound).order_by(a2a.A2AOutbound.updated_at.desc()).limit(100))
    sent = list(rows.scalars())
    asked = await a2a.latest_decisions(ctx.session, "a2a_outbound", [o.id for o in sent])
    return {"items": [{**a2a.outbound_view(o), "last_decision": asked.get(str(o.id))} for o in sent]}


@router.post("/a2a/outbound/{outbound_id}/refresh")
async def outbound_refresh(outbound_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return a2a.outbound_view(await a2a.refresh(ctx.services, ctx.business_id, outbound_id))


class IntentIn(BaseModel):
    days: int = Field(default=30, ge=1, le=365)


@router.post("/mandates/intent", status_code=201)
async def sign_intent(body: IntentIn, ctx: OwnerDep) -> dict[str, Any]:
    """Sign the village mandate so other agents can check what this business's agent may agree to."""
    m = await mandates.sign_intent_from_village(ctx.services, ctx.session, ctx.business_id, ctx.user.id, body.days)
    return mandates.view(m)


@router.get("/mandates")
async def list_mandates(
    ctx: BusinessDep, kind: str | None = None, limit: int | None = None, cursor: str | None = None
) -> dict[str, Any]:
    """Newest first. Every approved payment signs one, so the list grows with the business."""
    m = mandates.SignedMandate
    size = clamp_limit(limit)
    stmt = select(m).order_by(m.created_at.desc(), m.id.desc()).limit(size + 1)
    if kind:
        stmt = stmt.where(m.kind == kind)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where(or_(m.created_at < ts, (m.created_at == ts) & (m.id < last_id)))
    rows = list((await ctx.session.execute(stmt)).scalars())
    more = len(rows) > size
    rows = rows[:size]
    return {
        "items": [mandates.view(x) for x in rows],
        "next_cursor": encode_cursor(rows[-1].created_at, rows[-1].id) if more else None,
    }


@router.post("/mandates/{mandate_id}/revoke", status_code=204)
async def revoke(mandate_id: uuid.UUID, ctx: OwnerDep) -> None:
    await mandates.revoke(ctx.session, ctx.business_id, mandate_id, ctx.user.id)
