"""Founder channels: add a WhatsApp number or a browser for push, and the platform's WhatsApp webhook."""

from __future__ import annotations

import uuid
from typing import Any

import orjson
from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from projectx.api.deps import BusinessDep, EditorDep, ServicesDep
from projectx.kernel.errors import Forbidden
from projectx.spine import founder_channels as fc

router = APIRouter(prefix="/api/v1/b/{business_id}/founder-channels", tags=["founder-channels"])
webhooks = APIRouter(prefix="/webhooks/founder", tags=["founder-channels"])


class WhatsAppIn(BaseModel):
    phone: str = Field(min_length=6, max_length=30)


class CodeIn(BaseModel):
    code: str = Field(min_length=4, max_length=10)


class PushIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=600)
    label: str = Field(default="", max_length=80)


@router.get("")
async def overview(ctx: BusinessDep) -> dict[str, Any]:
    return {
        "ready": fc.readiness(ctx.services),
        "channels": [fc.view(c) for c in await fc.mine(ctx.session, ctx.user.id)],
    }


@router.post("/whatsapp", status_code=201)
async def add_whatsapp(body: WhatsAppIn, ctx: EditorDep) -> dict[str, Any]:
    c = await fc.start_whatsapp(ctx.session, ctx.services, ctx.business_id, ctx.user.id, body.phone)
    return fc.view(c)


@router.post("/{channel_id}/confirm")
async def confirm(channel_id: uuid.UUID, body: CodeIn, ctx: EditorDep) -> dict[str, Any]:
    return fc.view(await fc.confirm_whatsapp(ctx.session, channel_id, ctx.user.id, body.code))


@router.post("/push", status_code=201)
async def add_push(body: PushIn, ctx: EditorDep) -> dict[str, Any]:
    return fc.view(
        await fc.add_push(ctx.session, ctx.services, ctx.business_id, ctx.user.id, body.endpoint, body.label)
    )


@router.delete("/{channel_id}", status_code=204)
async def remove(channel_id: uuid.UUID, ctx: EditorDep) -> None:
    await fc.remove(ctx.session, channel_id, ctx.user.id)


@webhooks.get("/whatsapp")
async def handshake(request: Request, services: ServicesDep) -> Response:
    """Meta's one-time check that this address is ours."""
    q = request.query_params
    token = services.settings.founder_whatsapp_verify_token
    if token is None or q.get("hub.mode") != "subscribe" or q.get("hub.verify_token") != token.get_secret_value():
        raise Forbidden("Not verified")
    return PlainTextResponse(q.get("hub.challenge", ""))


@webhooks.post("/whatsapp")
async def inbound(request: Request, services: ServicesDep) -> dict[str, Any]:
    raw = await request.body()
    if not fc.signature_ok(services, raw, request.headers.get("x-hub-signature-256")):
        raise Forbidden("Bad signature")
    try:
        payload = orjson.loads(raw)
    except orjson.JSONDecodeError:
        return {"handled": 0}
    outcomes = [await fc.handle_whatsapp(services, sender, text) for sender, text in fc.messages_in(payload)]
    return {"handled": len(outcomes)}
