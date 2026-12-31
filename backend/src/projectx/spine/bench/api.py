"""Human help endpoints.

The business: what needs a person, who it goes to (the founder, someone on the team, or a Project X person, once or
always), finishing it, the standing rules, the wallet and its top-ups, and human minutes per month.
Project X operators: their queue across the businesses they look after, claiming, the item's packet, approving,
rejecting, finishing by hand, handing back, and the businesses they look after at a glance. Staff: operators, who
looks after which business, the scorecard, and wallet credits when we got something wrong.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AdminDep, AuthDep, BusinessDep, EditorDep, OwnerDep, ServicesDep
from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine import sops
from projectx.spine.bench import clients, review, wallet
from projectx.spine.bench import service as bench
from projectx.spine.bench.models import HelpItem, HelpRule, Operator, OperatorAssignment
from projectx.spine.identity.models import User
from projectx.spine.tenancy.areas import about_pay, pay_actions
from projectx.spine.tenancy.service import role_at_least

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["human help"])
bench_router = APIRouter(prefix="/api/v1/bench", tags=["human help: Project X operators"])

To = Literal["me", "founder", "team", "projectx"]


# ---------------------------------------------------------------- the business


def _kind(pack: str | None, action_type: str | None) -> str | None:
    """What "always" on this work would stand for, in plain words. None when it is of no kind: then it would mean
    everything, which nobody should choose from one piece of work."""
    scope = pack or action_type
    return review.kind_title(scope) if scope else None


async def _theirs(ctx: BusinessDep, item_id: uuid.UUID, *, lock: bool = False) -> HelpItem:
    """One piece of work, as the list shows it: what only the owner and admins see isn't there for anyone else."""
    item = await bench.load(ctx.session, ctx.business_id, item_id, lock=lock)
    if item.action_type and about_pay(item.action_type) and not role_at_least(ctx.role, "admin"):
        raise NotFound("Not found")
    return item


@router.get("/help")
async def list_help(ctx: BusinessDep, status: str | None = "open", mine: bool = False) -> dict[str, Any]:
    """What needs a person. `mine=true`: only what was given to me as a team member."""
    items = await bench.list_items(
        ctx.session,
        ctx.business_id,
        status=status or None,
        mine=ctx.user.id if mine else None,
        hidden=() if role_at_least(ctx.role, "admin") else pay_actions(),
    )
    return {
        "items": [{**i, "always": _kind(i["pack"], i["action_type"])} for i in items],
        "wallet": wallet.view(await wallet.means(ctx.session, ctx.business_id), ctx.services.settings),
    }


class AskIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    details: str = Field(default="", max_length=20_000)
    to: To = "projectx"
    assignee_id: uuid.UUID | None = None
    pack: str | None = Field(default=None, max_length=60)


@router.post("/help", status_code=201)
async def ask_for_help(body: AskIn, ctx: EditorDep) -> dict[str, Any]:
    """The founder asks for a person on anything: "send this to a Project X human"."""
    from projectx.spine.ledger.service import Actor

    item = await bench.raise_item(
        ctx.session,
        ctx.business_id,
        source="founder",
        kind="ask",
        title=body.title,
        details=body.details,
        pack=body.pack,
        actor=Actor.user(ctx.user.id),
        send_to={"me": "founder"}.get(body.to, body.to),
        assignee_id=body.assignee_id,
    )
    return bench.item_view(item)


@router.get("/help/minutes")
async def human_minutes(ctx: BusinessDep, month: str | None = None) -> dict[str, Any]:
    """The one number: human minutes for this business this month, who spent them, on which packs, and the trend."""
    return await bench.the_one_number(ctx.session, ctx.business_id, month or utcnow().strftime("%Y-%m"))


@router.get("/help/rules")
async def list_rules(ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.scalars(
            select(HelpRule).where(HelpRule.business_id == ctx.business_id).order_by(HelpRule.scope)
        )
    ).all()
    return {
        "rules": [
            {
                "scope": r.scope,
                "title": review.kind_title(r.scope),
                "to": r.handler,
                "assignee_id": str(r.assignee_id) if r.assignee_id else None,
            }
            for r in rows
        ]
    }


@router.get("/help/kinds")
async def list_kinds(ctx: BusinessDep) -> dict[str, Any]:
    """Every kind of work this business sees, with who reviews it: "everything" first, then each kind."""
    return {"kinds": await review.kinds(ctx.session, ctx.business_id)}


class RuleIn(BaseModel):
    scope: str = Field(min_length=1, max_length=100)  # a pack ("finance.billing"), an action type, or "*"
    to: To
    assignee_id: uuid.UUID | None = None


@router.put("/help/rules")
async def put_rule(body: RuleIn, ctx: AdminDep) -> dict[str, Any]:
    rule = await bench.set_rule(
        ctx.session, ctx.business_id, body.scope, {"me": "founder"}.get(body.to, body.to), body.assignee_id, ctx.user.id
    )
    return {"scope": rule.scope, "to": rule.handler, "assignee_id": str(rule.assignee_id) if rule.assignee_id else None}


@router.delete("/help/rules/{scope}", status_code=204)
async def delete_rule(scope: str, ctx: AdminDep) -> None:
    await bench.delete_rule(ctx.session, ctx.business_id, scope)


@router.get("/help/{item_id}")
async def get_help(item_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    item = await _theirs(ctx, item_id, lock=True)
    await bench.opened(ctx.session, item, ctx.user.id)
    return {**bench.item_view(item), "always": _kind(item.pack, item.action_type)}


class SendIn(BaseModel):
    to: To
    assignee_id: uuid.UUID | None = None
    always: bool = False  # and from now on, send this kind of work there by itself
    when_paid: bool = False  # the balance is empty and they are adding to it: it goes as soon as the money is in


@router.post("/help/{item_id}/send")
async def send(item_id: uuid.UUID, body: SendIn, ctx: EditorDep) -> dict[str, Any]:
    """Do it myself, give it to someone on my team, or send it to a Project X person (paid from the wallet)."""
    if body.always:
        ctx.require("admin")  # a standing rule is a setting
    wanted = await _theirs(ctx, item_id)
    before = await bench.rules_at(ctx.session, ctx.business_id, [bench.scope_for(wanted)] if body.always else [])
    item, scope = await bench.for_founder(
        ctx.session, ctx.business_id, item_id, body.to, ctx.user.id, assignee_id=body.assignee_id, always=body.always
    )
    if body.to == "projectx" and item.handler != "projectx" and not body.when_paid:
        raise Conflict(review.EMPTY, code="wallet_empty")
    return {**bench.item_view(item), "rule_scope": scope, "before": before}


class DoneIn(BaseModel):
    note: str = Field(default="", max_length=5000)


@router.post("/help/{item_id}/done")
async def done(item_id: uuid.UUID, body: DoneIn, ctx: EditorDep) -> dict[str, Any]:
    await _theirs(ctx, item_id)
    return bench.item_view(await bench.finish(ctx.session, ctx.business_id, item_id, ctx.user.id, note=body.note))


@router.post("/help/{item_id}/cancel")
async def cancel(item_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    await _theirs(ctx, item_id)
    return bench.item_view(await bench.cancel(ctx.session, ctx.business_id, item_id, ctx.user.id))


@router.get("/wallet")
async def get_wallet(ctx: BusinessDep) -> dict[str, Any]:
    return {
        **wallet.view(await wallet.means(ctx.session, ctx.business_id), ctx.services.settings),
        "entries": await wallet.entries(ctx.session, ctx.business_id, limit=50),
    }


class TopupIn(BaseModel):
    amount_minor: int = Field(gt=0)


@router.post("/wallet/topup")
async def top_up(body: TopupIn, ctx: OwnerDep) -> dict[str, Any]:
    return await wallet.start_topup(
        ctx.session, ctx.services, ctx.business_id, body.amount_minor, email=ctx.user.email, name=ctx.user.name
    )


# ---------------------------------------------------------------- Project X operators


async def _operator(services: ServicesDep, auth: AuthDep) -> Operator:
    async with services.db.session() as session:
        op = await bench.operator_for(session, auth.user.id)
        session.expunge(op)
        return op


@bench_router.get("/me")
async def me(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        op = await bench.operator_for(session, auth.user.id)
        rows = (await session.scalars(select(OperatorAssignment).where(OperatorAssignment.operator_id == op.id))).all()
        return {
            "id": str(op.id),
            "display_name": op.display_name,
            "capacity": op.capacity,
            "businesses": [{"business_id": str(a.business_id), "role": a.role} for a in rows],
        }


@bench_router.get("/queue")
async def operator_queue(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        op = await bench.operator_for(session, auth.user.id)
        return {"items": await bench.queue(session, op, services.settings)}


@bench_router.post("/items/{business_id}/{item_id}/claim")
async def claim(business_id: uuid.UUID, item_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    item = await bench.claim(services, await _operator(services, auth), business_id, item_id)
    return bench.item_view(item)


@bench_router.get("/items/{business_id}/{item_id}")
async def item_packet(
    business_id: uuid.UUID, item_id: uuid.UUID, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    return await bench.packet(services, await _operator(services, auth), business_id, item_id)


class ApproveIn(BaseModel):
    payload_patch: dict[str, Any] | None = None  # the operator's edits to the agent's draft
    option: str | None = None
    note: str | None = Field(default=None, max_length=5000)


@bench_router.post("/items/{business_id}/{item_id}/approve")
async def operator_approve(
    business_id: uuid.UUID, item_id: uuid.UUID, body: ApproveIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    return await bench.operator_decide(
        services,
        await _operator(services, auth),
        business_id,
        item_id,
        verdict="approve",
        payload_patch=body.payload_patch,
        option=body.option,
        note=body.note,
    )


class RejectIn(BaseModel):
    reason_code: str = "other"
    note: str | None = Field(default=None, max_length=5000)


@bench_router.post("/items/{business_id}/{item_id}/reject")
async def operator_reject(
    business_id: uuid.UUID, item_id: uuid.UUID, body: RejectIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    return await bench.operator_decide(
        services,
        await _operator(services, auth),
        business_id,
        item_id,
        verdict="reject",
        reason_code=body.reason_code,
        note=body.note,
    )


class OperatorDoneIn(BaseModel):
    note: str = Field(min_length=1, max_length=5000)
    learned: str = Field(default="", max_length=4000, description="What to write down so it isn't done by hand again")


@bench_router.post("/items/{business_id}/{item_id}/done")
async def operator_done(
    business_id: uuid.UUID, item_id: uuid.UUID, body: OperatorDoneIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    return await bench.operator_done(
        services, await _operator(services, auth), business_id, item_id, note=body.note, learned=body.learned
    )


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    solved: bool = False


@bench_router.post("/items/{business_id}/{item_id}/answer")
async def operator_answer(
    business_id: uuid.UUID, item_id: uuid.UUID, body: AnswerIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    """Answer the customer's question this item is about."""
    return await bench.operator_answer(
        services, await _operator(services, auth), business_id, item_id, text=body.text, solved=body.solved
    )


# ---------------------------------------------------------------- the businesses we look after


@bench_router.get("/clients")
async def client_list(
    auth: AuthDep,
    services: ServicesDep,
    search: str = "",
    show: str = "all",
    cursor: str | None = None,
    limit: int | None = Query(default=None, ge=1, le=200),
) -> dict[str, Any]:
    """The businesses this person looks after (staff: every one), with what waits and who is on it.
    `show`: all, waiting (work waits for us) or nobody (no named person)."""
    async with services.db.session() as session:
        return await clients.listing(session, auth.user, search=search, show=show, cursor=cursor, limit=limit)


@bench_router.get("/clients/{business_id}")
async def client(business_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """One business at a glance: kinds, counts and days only. 404 for a business this person doesn't look after."""
    return await clients.one(services, auth.user, business_id)


# ---------------------------------------------------------------- module specialists


@bench_router.get("/sops")
async def specialist_desk(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """The specialist's packs: the steps, how well they work across businesses, and notes from hand work."""
    return await sops.desk(services, await _operator(services, auth))


class SopIn(BaseModel):
    steps: list[str] = Field(min_length=1, max_length=100)
    change: str = Field(min_length=3, max_length=2000, description="What is different and why")
    notes: list[uuid.UUID] = Field(default_factory=list, max_length=200, description="The notes it answers")


@bench_router.put("/sops/{pack}")
async def publish_sop(pack: str, body: SopIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """A new version of a pack's steps, for every business that hasn't written its own."""
    op = await _operator(services, auth)
    async with services.db.session() as session:
        row = await sops.publish(session, op, pack, body.steps, body.change, body.notes)
        return {"pack": pack, "version": row.version, "steps": row.steps}


class ReturnIn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


@bench_router.post("/items/{business_id}/{item_id}/return")
async def operator_return(
    business_id: uuid.UUID, item_id: uuid.UUID, body: ReturnIn, auth: AuthDep, services: ServicesDep
) -> dict[str, Any]:
    return await bench.operator_return(
        services, await _operator(services, auth), business_id, item_id, reason=body.reason
    )


# ---------------------------------------------------------------- staff


def _staff(auth: AuthDep) -> None:
    if not auth.user.is_staff:
        raise Forbidden("Staff only")


class OperatorIn(BaseModel):
    user_id: uuid.UUID | None = None
    email: str | None = Field(
        default=None, max_length=320, description="Instead of user_id: the person's sign-in email"
    )
    display_name: str = Field(min_length=1, max_length=200)  # what businesses see, e.g. "Asha"
    status: Literal["active", "paused"] = "active"
    capacity: int = Field(default=10, ge=1, le=100)
    modules: list[str] | None = Field(default=None, description="Departments they own as the specialist")


@bench_router.put("/operators")
async def put_operator(body: OperatorIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        if body.user_id is not None:
            user = await session.get(User, body.user_id)
        elif body.email:
            user = await session.scalar(select(User).where(User.email == body.email.strip()))
        else:
            raise ValidationFailed("Say who: their user id or their email")
        if user is None:
            raise NotFound("Nobody has signed up with that email yet. Ask them to create an account first.")
        op = await bench.save_operator(session, user.id, body.display_name, body.status, body.capacity, body.modules)
        return {
            "id": str(op.id),
            "display_name": op.display_name,
            "status": op.status,
            "capacity": op.capacity,
            "specialist_for": op.modules,
        }


@bench_router.get("/operators")
async def operators(auth: AuthDep, services: ServicesDep, days: int = 30) -> dict[str, Any]:
    """The scorecard: done, handed back, speed, and accuracy (what they approved that was reversed later)."""
    _staff(auth)
    from projectx.spine.modules import modules
    from projectx.spine.packs.registry import PACKS

    with_packs = {p.module for p in PACKS.values()}
    async with services.db.session() as session:
        rows = await bench.scorecard(session, utcnow() - timedelta(days=days))
        who = {
            str(op_id): (str(user_id), email)
            for op_id, user_id, email in (
                await session.execute(select(Operator.id, User.id, User.email).join(User, User.id == Operator.user_id))
            ).all()
        }
        for row in rows:  # staff name people by their sign-in email
            row["user_id"], row["email"] = who.get(row["operator_id"], (None, None))
        return {
            "days": days,
            "operators": rows,
            # the departments someone can own as the specialist: the ones with work written down as packs
            "departments": [{"key": m.key, "title": m.title} for m in modules() if m.key in with_packs],
        }


class AssignIn(BaseModel):
    business_id: uuid.UUID
    operator_id: uuid.UUID
    role: Literal["primary", "backup"] = "primary"


@bench_router.put("/assignments")
async def put_assignment(body: AssignIn, auth: AuthDep, services: ServicesDep) -> dict[str, str]:
    _staff(auth)
    async with services.db.session() as session:
        await bench.assign(session, body.business_id, body.operator_id, body.role)
    return {"business_id": str(body.business_id), "operator_id": str(body.operator_id), "role": body.role}


@bench_router.delete("/assignments/{business_id}/{role}", status_code=204)
async def remove_assignment(business_id: uuid.UUID, role: str, auth: AuthDep, services: ServicesDep) -> None:
    _staff(auth)
    async with services.db.session() as session:
        await bench.unassign(session, business_id, role)


class AdjustIn(BaseModel):
    amount_minor: int  # positive: a credit to the business (we pay for our own mistakes); negative: a correction
    note: str = Field(min_length=3, max_length=300)


@bench_router.post("/wallets/{business_id}/adjust")
async def adjust_wallet(business_id: uuid.UUID, body: AdjustIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.tenant(business_id) as session:
        await wallet.adjust(session, business_id, body.amount_minor, body.note, auth.user.id, services.settings)
        return wallet.view(await wallet.means(session, business_id), services.settings)


__all__ = ["HelpItem", "bench_router", "router"]
