"""HR endpoints: checklists, reviews, learning, policies, expense claims and contractors. Admin role for personal and
pay data; anyone on the team can submit a claim or acknowledge a policy."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from projectx.api.deps import AdminDep, BusinessDep
from projectx.kernel.errors import NotFound
from projectx.modules.people import hiring, hr
from projectx.spine.ledger.service import Actor

router = APIRouter(prefix="/api/v1/b/{business_id}/people", tags=["people"])


def _checklist(c: hr.Checklist) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "employee_id": str(c.employee_id),
        "kind": c.kind,
        "status": c.status,
        "steps": c.steps,
    }


@router.get("/checklists")
async def checklists(ctx: AdminDep, status: str | None = None) -> dict[str, Any]:
    q = select(hr.Checklist).order_by(hr.Checklist.created_at.desc())
    if status:
        q = q.where(hr.Checklist.status == status)
    return {"items": [_checklist(c) for c in (await ctx.session.execute(q)).scalars()]}


@router.post("/checklists/{checklist_id}/steps/{key}")
async def tick(checklist_id: uuid.UUID, key: str, ctx: AdminDep) -> dict[str, Any]:
    c = await ctx.session.get(hr.Checklist, checklist_id, with_for_update=True)
    if c is None:
        raise NotFound("Checklist not found")
    return _checklist(await hr.tick(ctx.session, ctx.business_id, c, key, str(ctx.user.id)))


def _review(r: hr.PerformanceReview) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "employee_id": str(r.employee_id),
        "cycle": r.cycle,
        "due_date": r.due_date.isoformat(),
        "status": r.status,
        "rating": r.rating,
        "goals": r.goals,
        "self_notes": r.self_notes,
        "manager_notes": r.manager_notes,
    }


@router.get("/reviews")
async def reviews(ctx: AdminDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(hr.PerformanceReview).order_by(hr.PerformanceReview.due_date))
    return {"items": [_review(r) for r in rows.scalars()]}


class ReviewIn(BaseModel):
    self_notes: str | None = Field(default=None, max_length=5000)
    manager_notes: str | None = Field(default=None, max_length=5000)
    rating: int | None = Field(default=None, ge=1, le=5)
    goals: list[str] | None = Field(default=None, max_length=20)


@router.post("/reviews/{review_id}")
async def review(review_id: uuid.UUID, body: ReviewIn, ctx: AdminDep) -> dict[str, Any]:
    r = await hr.complete_review(ctx.session, ctx.business_id, review_id, **body.model_dump())
    return _review(r)


class CourseIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    url: str = Field(default="", max_length=500)
    required_for: list[str] = Field(default_factory=lambda: ["*"], max_length=30)
    due_days: int = Field(default=30, ge=1, le=365)


@router.post("/courses", status_code=201)
async def add_course(body: CourseIn, ctx: AdminDep) -> dict[str, Any]:
    c = await hr.add_course(ctx.session, ctx.business_id, **body.model_dump())
    return {"id": str(c.id), "title": c.title}


@router.get("/learning")
async def learning(ctx: AdminDep) -> dict[str, Any]:
    rows = await ctx.session.execute(
        select(hr.Enrollment, hr.Course).join(hr.Course, hr.Course.id == hr.Enrollment.course_id)
    )
    return {
        "items": [
            {
                "id": str(en.id),
                "employee_id": str(en.employee_id),
                "course": c.title,
                "due_date": en.due_date.isoformat(),
                "done": en.completed_at is not None,
            }
            for en, c in rows.all()
        ]
    }


@router.post("/learning/{enrollment_id}/done")
async def course_done(enrollment_id: uuid.UUID, ctx: AdminDep) -> dict[str, Any]:
    en = await hr.complete_course(ctx.session, ctx.business_id, enrollment_id)
    return {"id": str(en.id), "done": True}


class PolicyIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=10, max_length=50_000)


@router.post("/policies", status_code=201)
async def add_policy(body: PolicyIn, ctx: AdminDep) -> dict[str, Any]:
    p = await hr.publish_policy(ctx.session, ctx.business_id, None, body.title, body.body)
    return {"id": str(p.id), "version": p.version}


@router.put("/policies/{policy_id}")
async def update_policy(policy_id: uuid.UUID, body: PolicyIn, ctx: AdminDep) -> dict[str, Any]:
    p = await hr.publish_policy(ctx.session, ctx.business_id, policy_id, body.title, body.body)
    return {"id": str(p.id), "version": p.version}


class AckIn(BaseModel):
    employee_id: uuid.UUID


@router.post("/policies/{policy_id}/acknowledge")
async def acknowledge(policy_id: uuid.UUID, body: AckIn, ctx: BusinessDep) -> dict[str, Any]:
    from projectx.modules.people.models import Employee

    e = await ctx.session.get(Employee, body.employee_id)
    if e is None:
        raise NotFound("Employee not found")
    if e.user_id != ctx.user.id:
        ctx.require("admin")  # someone acknowledges for themselves; an admin can record a paper signature
    ack = await hr.acknowledge(ctx.session, ctx.business_id, policy_id, e.id)
    return {"id": str(ack.id), "version": ack.version}


@router.get("/policies")
async def policies(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(hr.Policy).where(hr.Policy.status == "active"))).scalars()
    out = []
    for p in rows:
        acks = await ctx.session.execute(
            select(hr.Acknowledgement.employee_id).where(
                hr.Acknowledgement.policy_id == p.id, hr.Acknowledgement.version == p.version
            )
        )
        out.append(
            {
                "id": str(p.id),
                "title": p.title,
                "version": p.version,
                "acknowledged_by": [str(x) for x in acks.scalars()],
            }
        )
    return {"items": out}


class ClaimIn(BaseModel):
    employee_id: uuid.UUID | None = None
    paid_by: str = Field(default="employee", pattern="^(employee|company)$")
    spent_on: date
    amount_minor: int = Field(gt=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    category: str = Field(default="other", pattern="^(cost|software|travel|other)$")
    description: str = Field(min_length=2, max_length=500)
    receipt_key: str | None = Field(default=None, max_length=300)


def _claim(c: hr.ExpenseClaim) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "employee_id": str(c.employee_id) if c.employee_id else None,
        "paid_by": c.paid_by,
        "amount_minor": c.amount_minor,
        "currency": c.currency,
        "category": c.category,
        "description": c.description,
        "status": c.status,
        "bill_id": str(c.bill_id) if c.bill_id else None,
    }


@router.post("/claims", status_code=201)
async def claim(body: ClaimIn, ctx: BusinessDep) -> dict[str, Any]:
    fields = body.model_dump()
    fields["currency"] = (fields["currency"] or ctx.business.currency).upper()
    c = await hr.submit_claim(ctx.session, ctx.business, **fields)
    return _claim(c)


@router.get("/claims")
async def claims(ctx: AdminDep, status: str | None = None) -> dict[str, Any]:
    q = select(hr.ExpenseClaim).order_by(hr.ExpenseClaim.created_at.desc())
    if status:
        q = q.where(hr.ExpenseClaim.status == status)
    return {"items": [_claim(c) for c in (await ctx.session.execute(q)).scalars()]}


class ClaimDecisionIn(BaseModel):
    approve: bool


@router.post("/claims/{claim_id}/decide")
async def decide(claim_id: uuid.UUID, body: ClaimDecisionIn, ctx: AdminDep) -> dict[str, Any]:
    c = await hr.decide_claim(ctx.session, ctx.business, claim_id, approve=body.approve, user_id=ctx.user.id)
    return _claim(c)


class ContractorIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(default="", max_length=320)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    rate_minor: int | None = Field(default=None, gt=0)


@router.post("/contractors", status_code=201)
async def add_contractor(body: ContractorIn, ctx: AdminDep) -> dict[str, Any]:
    c = hr.Contractor(
        business_id=ctx.business_id,
        name=body.name,
        email=body.email,
        currency=(body.currency or ctx.business.currency).upper(),
        rate_minor=body.rate_minor,
    )
    ctx.session.add(c)
    await ctx.session.flush()
    return {"id": str(c.id), "name": c.name}


class ContractorInvoiceIn(BaseModel):
    reference: str = Field(min_length=1, max_length=80)
    amount_minor: int | None = Field(default=None, gt=0)
    hours: float | None = Field(default=None, gt=0, le=1000)
    due_date: date


@router.post("/contractors/{contractor_id}/invoices", status_code=201)
async def contractor_invoice(contractor_id: uuid.UUID, body: ContractorInvoiceIn, ctx: AdminDep) -> dict[str, Any]:
    bill = await hr.contractor_invoice(ctx.session, ctx.business, contractor_id, **body.model_dump())
    return {"bill_id": str(bill.id), "amount_minor": bill.amount_minor, "status": bill.status}


# ---------------------------------------------------------------- hiring


class OpeningIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    team: str = Field(default="general", max_length=60)
    description: str = Field(default="", max_length=4000)
    must_haves: list[str] = Field(default_factory=list, max_length=30)
    salary_min_minor: int = Field(default=0, ge=0)
    salary_max_minor: int = Field(default=0, ge=0)


class OpeningStatusIn(BaseModel):
    status: str


class CandidateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    source: str = Field(default="direct", max_length=60)
    skills: list[str] = Field(default_factory=list, max_length=30)
    notes: str = Field(default="", max_length=4000)


class MoveIn(BaseModel):
    stage: str
    reason: str = Field(default="", max_length=200)
    interview_at: datetime | None = None


class OfferIn(BaseModel):
    salary_minor: int = Field(gt=0)
    start_date: date


class AcceptIn(BaseModel):
    manager_id: uuid.UUID | None = None


@router.get("/openings")
async def openings(ctx: AdminDep, status: str | None = None) -> dict[str, Any]:
    q = select(hiring.Opening).order_by(hiring.Opening.opened_on.desc())
    if status:
        q = q.where(hiring.Opening.status == status)
    out = []
    for o in (await ctx.session.execute(q)).scalars():
        counts: dict[str, int] = {}
        for stage, n in await ctx.session.execute(
            select(hiring.Candidate.stage, func.count())
            .where(hiring.Candidate.opening_id == o.id)
            .group_by(hiring.Candidate.stage)
        ):
            counts[str(stage)] = int(n)
        out.append(hiring.opening_view(o, counts))
    return {"items": out, "numbers": await hiring.numbers(ctx.session, ctx.business_id)}


@router.post("/openings", status_code=201)
async def open_role(body: OpeningIn, ctx: AdminDep) -> dict[str, Any]:
    o = await hiring.open_role(ctx.session, ctx.business, user_id=ctx.user.id, **body.model_dump())
    return hiring.opening_view(o)


@router.post("/openings/{opening_id}/status")
async def opening_status(opening_id: uuid.UUID, body: OpeningStatusIn, ctx: AdminDep) -> dict[str, Any]:
    o = await hiring.get_opening(ctx.session, opening_id, lock=True)
    await hiring.set_opening_status(ctx.session, ctx.business, o, body.status, user_id=ctx.user.id)
    return hiring.opening_view(o)


@router.get("/openings/{opening_id}/candidates")
async def candidates(opening_id: uuid.UUID, ctx: AdminDep) -> dict[str, Any]:
    q = select(hiring.Candidate).where(hiring.Candidate.opening_id == opening_id, hiring.Candidate.erased_at.is_(None))
    rows = (await ctx.session.execute(q.order_by(hiring.Candidate.fit.desc().nulls_last()))).scalars()
    return {"items": [hiring.candidate_view(c) for c in rows]}


@router.post("/openings/{opening_id}/candidates", status_code=201)
async def add_candidate(opening_id: uuid.UUID, body: CandidateIn, ctx: AdminDep) -> dict[str, Any]:
    o = await hiring.get_opening(ctx.session, opening_id)
    c = await hiring.add_candidate(ctx.session, ctx.business_id, o, actor=Actor.user(ctx.user.id), **body.model_dump())
    return hiring.candidate_view(c)


@router.post("/candidates/{candidate_id}/move")
async def move_candidate(candidate_id: uuid.UUID, body: MoveIn, ctx: AdminDep) -> dict[str, Any]:
    c = await hiring.get_candidate(ctx.session, candidate_id, lock=True)
    await hiring.move(
        ctx.session,
        ctx.business_id,
        c,
        body.stage,
        user_id=ctx.user.id,
        reason=body.reason,
        interview_at=body.interview_at,
    )
    return hiring.candidate_view(c)


@router.post("/candidates/{candidate_id}/offer", status_code=202)
async def offer(candidate_id: uuid.UUID, body: OfferIn, ctx: AdminDep) -> dict[str, Any]:
    c = await hiring.get_candidate(ctx.session, candidate_id, lock=True)
    out = await hiring.propose_offer(
        ctx.session, ctx.business, c, salary_minor=body.salary_minor, start_date=body.start_date, user_id=ctx.user.id
    )
    return {"decision_id": str(out.decision_id) if out.decision_id else None, "candidate": hiring.candidate_view(c)}


@router.post("/candidates/{candidate_id}/accept")
async def accept_offer(candidate_id: uuid.UUID, body: AcceptIn, ctx: AdminDep) -> dict[str, Any]:
    c = await hiring.get_candidate(ctx.session, candidate_id, lock=True)
    e = await hiring.accept(ctx.session, ctx.business, c, user_id=ctx.user.id, manager_id=body.manager_id)
    from projectx.modules.people import service as people

    return {"employee": people.employee_view(e), "candidate": hiring.candidate_view(c)}


@router.delete("/candidates/{candidate_id}", status_code=204)
async def erase_candidate(candidate_id: uuid.UUID, ctx: AdminDep) -> None:
    c = await hiring.get_candidate(ctx.session, candidate_id, lock=True)
    await hiring.erase(ctx.session, ctx.business_id, c, Actor.user(ctx.user.id))
