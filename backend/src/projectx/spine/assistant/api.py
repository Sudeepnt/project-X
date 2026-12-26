"""Talk to the assistant: one endpoint for a message, one for the recent conversation."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.pagination import decode_cursor, encode_cursor
from projectx.spine.assistant.models import AssistantTurn
from projectx.spine.assistant.service import handle_message, turn_view

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["assistant"])


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/assistant/messages")
async def send_message(body: MessageIn, ctx: EditorDep) -> dict[str, Any]:
    # The request's own transaction stays idle; the assistant opens short ones so no lock waits on the model.
    return await handle_message(ctx.services, ctx.business_id, ctx.user.id, body.text)


@router.get("/assistant/turns")
async def recent_turns(ctx: BusinessDep, limit: int = 20, cursor: str | None = None) -> dict[str, Any]:
    n = max(1, min(limit, 100))
    stmt = select(AssistantTurn).where(AssistantTurn.user_id == ctx.user.id)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where(
            or_(AssistantTurn.created_at < ts, (AssistantTurn.created_at == ts) & (AssistantTurn.id < last_id))
        )
    stmt = stmt.order_by(AssistantTurn.created_at.desc(), AssistantTurn.id.desc())
    rows = list((await ctx.session.execute(stmt.limit(n + 1))).scalars())
    more, rows = len(rows) > n, rows[:n]
    return {
        "items": [turn_view(t) for t in rows],
        "next_cursor": encode_cursor(rows[-1].created_at, rows[-1].id) if more else None,
    }
