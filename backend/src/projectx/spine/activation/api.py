"""The activation contract: read it, agree it, change one pack, grade shadow drafts, and the corrections kept."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import Select, select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.spine.activation import cases
from projectx.spine.activation import service as activation
from projectx.spine.activation.models import ActivationContract, PackCase
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import REJECT_REASONS
from projectx.spine.ledger.service import Actor

router = APIRouter(prefix="/api/v1/b/{business_id}/activation", tags=["activation contract"])

Mode = Literal["off", "shadow", "approve", "exception"]
Who = Literal["founder", "team", "projectx"]


class PackIn(BaseModel):
    mode: Mode | None = None
    limit_minor: int | None = Field(default=None, ge=0, description="Above this it asks. Null takes the line away")
    limits: dict[str, int] | None = Field(default=None, description="A line for one action: {action type: minor units}")
    new_customer_asks: bool | None = None
    first: Who | None = Field(default=None, description="Who is asked first")
    first_assignee_id: uuid.UUID | None = None
    then: Who | None = Field(default=None, description="Who takes over when there is no answer")
    then_assignee_id: uuid.UUID | None = None
    after_hours: int | None = Field(default=None, ge=1, le=720)

    def terms(self, pack: str) -> activation.Terms:
        no_limit = "limit_minor" in self.model_fields_set and self.limit_minor is None
        return activation.Terms(pack=pack, no_limit=no_limit, **self.model_dump(exclude={"pack"}))


class PackAgreed(PackIn):
    pack: str = Field(max_length=60)


class AgreeIn(BaseModel):
    packs: list[PackAgreed] = Field(min_length=1, max_length=60)


@router.get("")
async def read(ctx: BusinessDep) -> dict[str, Any]:
    """What is agreed, pack by pack. Before that: a first contract, filled in and ready to agree."""
    return await activation.view(ctx.session, ctx.business_id)


@router.post("/agree", status_code=201)
async def agree(body: AgreeIn, ctx: OwnerDep) -> dict[str, Any]:
    """Agree the first contract. Packs it leaves out are off: agents leave them alone."""
    if len({p.pack for p in body.packs}) != len(body.packs):
        raise ValidationFailed("Each skill once")
    await activation.agree(ctx.session, ctx.business_id, [p.terms(p.pack) for p in body.packs], ctx.user.id)
    return await activation.view(ctx.session, ctx.business_id)


@router.patch("/packs/{pack}")
async def change_pack(pack: str, body: PackIn, ctx: OwnerDep) -> dict[str, Any]:
    await activation.change(ctx.session, ctx.business_id, body.terms(pack), ctx.user.id)
    return next(p for p in (await activation.view(ctx.session, ctx.business_id))["packs"] if p["pack"] == pack)


@router.get("/versions")
async def versions(ctx: BusinessDep, cursor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """Every version of the agreement, newest first."""
    rows, more = await _page(ctx, select(ActivationContract), ActivationContract, cursor, limit)
    return {
        "items": [
            {
                "version": c.version,
                "change": c.change,
                "agreed_by": str(c.agreed_by),
                "agreed_at": c.agreed_at.isoformat(),
                "terms": c.terms,
            }
            for c in rows
        ],
        "next_cursor": more,
    }


async def _page(
    ctx: BusinessDep, stmt: Select[Any], model: Any, cursor: str | None, limit: int | None
) -> tuple[list[Any], str | None]:
    """One page, newest first, and the cursor for the next."""
    n = clamp_limit(limit)
    if cursor:
        at, last = decode_cursor(cursor)
        stmt = stmt.where((model.created_at < at) | ((model.created_at == at) & (model.id < last)))
    rows = list(
        (await ctx.session.execute(stmt.order_by(model.created_at.desc(), model.id.desc()).limit(n + 1))).scalars()
    )
    return rows[:n], encode_cursor(rows[n - 1].created_at, rows[n - 1].id) if len(rows) > n else None


def _draft(d: Decision) -> dict[str, Any]:
    return {
        "id": str(d.id),
        "action_type": d.action_type,
        "title": d.title,
        "summary": d.summary,
        "why_now": d.why_now,
        "payload": d.payload,
        "preview": d.preview,
        "at": d.created_at.isoformat(),
        "graded": d.result,
        "note": d.note,
    }


@router.get("/shadow")
async def shadow(
    ctx: BusinessDep, graded: bool = False, cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    """What the agents would have done in shadow mode. Nothing here was sent."""
    q = select(Decision).where(Decision.kind == "shadow")
    q = q.where(Decision.result.is_not(None) if graded else Decision.result.is_(None))
    rows, more = await _page(ctx, q, Decision, cursor, limit)
    return {"items": [_draft(d) for d in rows], "next_cursor": more}


class GradeIn(BaseModel):
    right: bool
    instead: dict[str, Any] | None = Field(default=None, description="The parts of the payload it got wrong, corrected")
    reason_code: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=2000)


@router.post("/shadow/{decision_id}")
async def grade(decision_id: uuid.UUID, body: GradeIn, ctx: EditorDep) -> dict[str, Any]:
    """Would it have been right? A wrong one is kept as a test case, with what it should have been."""
    if body.reason_code is not None and body.reason_code not in REJECT_REASONS:
        raise ValidationFailed("Unknown reason")
    d = await ctx.session.get(Decision, decision_id, with_for_update=True)
    if d is None:
        raise NotFound("There is nothing on trial by that id")
    await activation.mark(
        ctx.session,
        d,
        right=body.right,
        by="founder",
        actor=Actor.user(ctx.user.id),
        instead=body.instead,
        reason_code=body.reason_code,
        note=body.note,
    )
    return _draft(d)


@router.get("/cases")
async def list_cases(
    ctx: BusinessDep, pack: str | None = None, cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    """The corrections kept as tests: each later proposal of the same kind is checked against them."""
    q = select(PackCase)
    if pack:
        q = q.where(PackCase.pack == pack)
    rows, more = await _page(ctx, q, PackCase, cursor, limit)
    return {"items": [cases.view(c) for c in rows], "next_cursor": more}


@router.delete("/cases/{case_id}", status_code=204)
async def one_off(case_id: uuid.UUID, ctx: EditorDep) -> None:
    """It was a one-off: stop testing against it."""
    await cases.retire(ctx.session, case_id)
