"""The simulation's opinions and "ask anything", for the business and for our own people.

The business (`/api/v1/b/{business_id}/strategy/engine/...`): what the simulation thinks without being asked, the
opinions it replaced and how they held up, what can be asked, and asking as two steps (POST stores the question and
queues the work; GET returns it with its answer once the work is done).

Our own people (`/api/v1/bench/what-if/...`): the businesses they may ask about (an operator's own round; every
business for staff), that business's current opinions, and the same two-step asking. They see what the desk asked,
never what the business asked itself; the business sees every question the desk asked, and who asked it.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from projectx.api.deps import AuthDep, BusinessDep, EditorDep, ServicesDep
from projectx.modules.strategy.engine import opinions, questions
from projectx.spine import whatif
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/strategy/engine", tags=["simulation: opinions and asking"])
desk_router = APIRouter(prefix="/api/v1/bench/what-if", tags=["simulation: asked by Project X people"])


class QuestionIn(BaseModel):
    text: str = Field(default="", max_length=2000, description="the question in plain words")
    what: dict[str, Any] | None = Field(
        default=None, description="instead of words: exact settings for a what-if, as an opinion's action carries them"
    )
    surface: str = Field(default="what_if", max_length=20, description="where it was asked: what_if, cockpit, ...")


# ---------------------------------------------------------------- the business


@router.get("/opinions")
async def current_opinions(ctx: BusinessDep) -> dict[str, Any]:
    """What the simulation thinks today, without being asked: three opinions at most, each an estimate with its
    chance, why, how far to trust it, what it rests on and one thing to do. Also when it last looked."""
    return await opinions.current(ctx.session)


@router.get("/opinions/earlier")
async def earlier_opinions(
    ctx: BusinessDep, cursor: str | None = None, limit: int | None = Query(default=None, ge=1, le=200)
) -> dict[str, Any]:
    """Opinions that were replaced, newest first, each with how it held up once its date had passed."""
    return await opinions.earlier(ctx.session, cursor=cursor, limit=limit)


@router.post("/opinions/look", status_code=202)
async def look_again(ctx: EditorDep) -> dict[str, Any]:
    """Ask for a fresh look now. It still stops early when nothing has changed since the last one."""
    queued = await opinions.queue_look(ctx.session, ctx.business_id, "asked")
    return {"status": "queued" if queued else "already_queued"}


@router.get("/what-ifs")
async def what_can_be_asked(ctx: BusinessDep) -> dict[str, Any]:
    """What the simulation can be asked, with a question to try for each."""
    return {"items": whatif.can_ask()}


@router.post("/questions", status_code=202)
async def ask_question(body: QuestionIn, ctx: BusinessDep) -> dict[str, Any]:
    """Ask anything. The question is stored and queued; read it back with GET until its status is no longer
    `queued` or `running`."""
    return await whatif.ask(
        ctx.services,
        ctx.business_id,
        text=body.text,
        what=body.what,
        asked_by=ctx.user.id,
        asked_as="member",
        surface=body.surface or "what_if",
    )


@router.get("/questions")
async def list_questions(
    ctx: BusinessDep, cursor: str | None = None, limit: int | None = Query(default=None, ge=1, le=200)
) -> dict[str, Any]:
    """Questions and their answers, newest first. Owners and admins see everyone's; others see their own, and
    always what our own people asked about the business."""
    viewer = questions.Viewer(ctx.user.id, ctx.role)
    return await questions.listing(ctx.session, viewer, cursor=cursor, limit=limit)


@router.get("/questions/{question_id}")
async def read_question(question_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return await whatif.answer(ctx.session, question_id, user_id=ctx.user.id, role=ctx.role)


# ---------------------------------------------------------------- our own people


@desk_router.get("/businesses")
async def desk_businesses(
    auth: AuthDep, services: ServicesDep, search: str = "", limit: int = Query(default=100, ge=1, le=200)
) -> dict[str, Any]:
    """The businesses this person may ask about."""
    async with services.db.session() as session:
        return await questions.desk_businesses(session, auth.user, search=search, limit=limit)


async def _allowed(services: ServicesDep, auth: AuthDep, business_id: uuid.UUID) -> questions.AskedAs:
    async with services.db.session() as session:
        return await questions.looks_after(session, auth.user, business_id)


@desk_router.get("/{business_id}")
async def desk_view(business_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """One business for the desk: what the simulation thinks about it today, and what can be asked."""
    asked_as = await _allowed(services, auth, business_id)
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        assert business is not None
        return {
            "business": {"id": str(business.id), "name": business.name, "currency": business.currency},
            "as": asked_as,
            **await opinions.current(session),
            "can_ask": whatif.can_ask(),
        }


@desk_router.get("/{business_id}/questions")
async def desk_questions(
    business_id: uuid.UUID,
    auth: AuthDep,
    services: ServicesDep,
    cursor: str | None = None,
    limit: int | None = Query(default=None, ge=1, le=200),
) -> dict[str, Any]:
    """What our own people asked about this business, newest first. Never the business's own questions."""
    await _allowed(services, auth, business_id)
    async with services.db.tenant(business_id) as session:
        return await questions.listing(session, questions.Viewer(auth.user.id), cursor=cursor, limit=limit)


@desk_router.post("/{business_id}/questions", status_code=202)
async def desk_ask(business_id: uuid.UUID, body: QuestionIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """One of our own people asks about a business they look after. Stored with who asked; the business sees it."""
    asked_as = await _allowed(services, auth, business_id)
    return await whatif.ask(
        services,
        business_id,
        text=body.text,
        what=body.what,
        asked_by=auth.user.id,
        asked_as=asked_as,
        surface="desk",
    )


@desk_router.get("/{business_id}/questions/{question_id}")
async def desk_read_question(
    business_id: uuid.UUID, question_id: uuid.UUID, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    await _allowed(services, auth, business_id)
    async with services.db.tenant(business_id) as session:
        return await whatif.answer(session, question_id, user_id=auth.user.id, role=None)
