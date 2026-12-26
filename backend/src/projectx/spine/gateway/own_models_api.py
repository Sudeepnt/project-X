"""Our own small models: staff build training sets, register, check and promote models; founders choose whether
their approved work may teach them."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AuthDep, OwnerDep, ServicesDep
from projectx.kernel.errors import Forbidden, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.gateway import own_models
from projectx.spine.jobs.queue import enqueue
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/platform/models", tags=["platform (staff): own models"])
business_router = APIRouter(prefix="/api/v1/b/{business_id}/learning", tags=["shared learning"])


def _staff(auth: AuthDep) -> None:
    if not auth.user.is_staff:
        raise Forbidden("Staff only")


@router.get("/readiness")
async def readiness(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return {"items": await own_models.readiness(services, utcnow())}


class SetIn(BaseModel):
    task: str = Field(min_length=2, max_length=100)


@router.post("/training-sets", status_code=201)
async def build_set(body: SetIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return own_models.set_view(await own_models.build_set(services, body.task, auth.user.id, utcnow()))


@router.get("/training-sets")
async def training_sets(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """The sets built so far, newest first: a model is registered against the one it was taught from."""
    _staff(auth)
    async with services.db.session() as session:
        rows = await session.scalars(
            select(own_models.TrainingSet).order_by(own_models.TrainingSet.created_at.desc()).limit(200)
        )
        return {"items": [{**own_models.set_view(s), "built_at": s.created_at.isoformat()} for s in rows]}


@router.get("")
async def list_models(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        rows = (
            await session.execute(select(own_models.TaskModel).order_by(own_models.TaskModel.created_at.desc()))
        ).scalars()
        return {
            "items": [own_models.view(m) for m in rows],
            "pass_rate_needed": services.settings.own_model_pass_rate,
            "providers": services.gateway.provider_names(),  # where a model can be hosted for this server to reach it
        }


class ModelIn(BaseModel):
    task: str = Field(min_length=2, max_length=100)
    provider: str = Field(min_length=2, max_length=30)
    model: str = Field(min_length=1, max_length=200)
    training_set_id: uuid.UUID


@router.post("", status_code=201)
async def register(body: ModelIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """A model trained outside (on a rented GPU) from one of our training sets, hosted where the gateway reaches."""
    _staff(auth)
    try:
        services.gateway.provider(body.provider)
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from None
    async with services.db.session() as session:
        ts = await session.get(own_models.TrainingSet, body.training_set_id)
        if ts is None or ts.task != body.task:
            raise NotFound("No training set for that task")
        tm = own_models.TaskModel(
            task=body.task,
            provider=body.provider,
            model=body.model,
            training_set_id=ts.id,
            registered_by=auth.user.id,
        )
        session.add(tm)
        await session.flush()
        return own_models.view(tm)


@router.post("/{model_id}/evaluate", status_code=202)
async def evaluate(model_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        if await session.get(own_models.TaskModel, model_id) is None:
            raise NotFound("Model not found")
        await enqueue(session, "spine.own_models.evaluate", {"model_id": str(model_id)})
    return {"queued": True}


@router.post("/{model_id}/promote")
async def promote(model_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return own_models.view(await own_models.promote(services, model_id, auth.user.id))


@router.post("/{model_id}/retire", status_code=204)
async def retire(model_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> None:
    _staff(auth)
    await own_models.retire(services, model_id)


class LearningIn(BaseModel):
    share_for_training: bool


@business_router.get("")
async def get_learning(ctx: OwnerDep) -> dict[str, Any]:
    return {"share_for_training": own_models.consents(ctx.business.settings)}


@business_router.put("")
async def set_learning(body: LearningIn, ctx: OwnerDep) -> dict[str, Any]:
    """Yes lets this business's approved work, with names and contact details stripped, teach our small models."""
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "learning": body.model_dump()}
    await append(
        ctx.session,
        business_id=ctx.business_id,
        type="spine.policy.updated",
        actor=Actor.user(ctx.user.id),
        data={"fields": ["learning"]},
    )
    return body.model_dump()
