"""Lead research, outreach, meeting briefs and notes, pipeline hygiene, proposals, price guide, partners."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.modules.gtm import sales
from projectx.modules.gtm import sales_views as views
from projectx.spine.ledger.service import Actor
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Deal

router = APIRouter(prefix="/api/v1/b/{business_id}/gtm/sales", tags=["gtm: sales"])


async def _business(ctx: Any) -> Business:
    business: Business | None = await ctx.session.get(Business, ctx.business_id)
    if business is None:
        raise NotFound("Business not found")
    return business


def _card(r: sales.LeadResearch) -> dict[str, Any]:
    return {
        "contact_id": str(r.contact_id),
        "company": r.company,
        "website": r.website,
        "facts": r.facts,
        "fit_score": r.fit_score,
        "fit_reasons": r.fit_reasons,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


@router.post("/research/{contact_id}")
async def research(contact_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    await ctx.session.commit()  # research opens its own sessions
    row = await sales.research(ctx.services, ctx.business_id, contact_id)
    return _card(row)


@router.get("/research/{contact_id}")
async def get_research(contact_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    row = await ctx.session.scalar(select(sales.LeadResearch).where(sales.LeadResearch.contact_id == contact_id))
    if row is None:
        raise NotFound("No research yet")
    return _card(row)


@router.post("/outreach/{contact_id}", status_code=201)
async def outreach(contact_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    o = await sales.draft_outreach(ctx.session, await _business(ctx), contact_id)
    (view,) = await views.outreach_rows(ctx.session, [o])
    return view


@router.get("/meetings/{event_id}/brief")
async def brief(event_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """As things stand now, not as they stood when the meeting was booked. A meeting that was called off (or whose
    person is gone) still shows the brief that was kept. Reading writes nothing, so any member may."""
    built = await sales.build_brief(ctx.session, event_id)
    if built is not None:
        contact_id, brief = built
        return {**brief, "contact_id": str(contact_id)}
    prep = await ctx.session.scalar(select(sales.MeetingPrep).where(sales.MeetingPrep.event_id == event_id))
    if prep is None:
        raise NotFound("No meeting with a contact here")
    return {**prep.brief, "contact_id": str(prep.contact_id)}


class NotesIn(BaseModel):
    text: str = Field(min_length=3, max_length=50_000)
    event_id: uuid.UUID | None = None
    deal_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None


@router.post("/notes", status_code=201)
async def notes(body: NotesIn, ctx: EditorDep) -> dict[str, Any]:
    n = await sales.take_notes(
        ctx.session,
        await _business(ctx),
        text=body.text,
        event_id=body.event_id,
        deal_id=body.deal_id,
        contact_id=body.contact_id,
        actor=Actor.user(ctx.user.id),
    )
    return {"id": str(n.id), "actions": n.actions, "deal_id": str(n.deal_id) if n.deal_id else None}


@router.post("/pipeline/check")
async def check(ctx: EditorDep) -> dict[str, int]:
    return await sales.check_pipeline(ctx.session, await _business(ctx))


@router.get("/pipeline/issues")
async def issues(ctx: BusinessDep) -> dict[str, Any]:
    """The open problems, as of the last check (a deal a person changes is looked at again at once), each with the
    deal it is about."""
    found = (
        await ctx.session.execute(
            select(sales.HygieneIssue, Deal)
            .join(Deal, Deal.id == sales.HygieneIssue.deal_id)
            .where(sales.HygieneIssue.status == "open", Deal.status == "open")
            .order_by(Deal.value_minor.desc(), Deal.id, sales.HygieneIssue.kind)
        )
    ).all()
    deals = {d.id: d for _, d in found}
    rows = {v["id"]: v for v in await views.deal_rows(ctx.session, list(deals.values()), issues=False)}
    return {
        "items": [
            {
                "deal_id": str(i.deal_id),
                "kind": i.kind,
                "detail": i.detail,
                "since": i.created_at.isoformat(),
                "deal": rows[str(i.deal_id)],
            }
            for i, _ in found
        ]
    }


class LineIn(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    quantity: int = Field(default=1, ge=1, le=100_000)
    unit_minor: int | None = Field(default=None, ge=0)


class ProposalIn(BaseModel):
    lines: list[LineIn] = Field(min_length=1, max_length=50)
    discount_bp: int = Field(default=0, ge=0, le=9000)
    valid_days: int = Field(default=30, ge=1, le=365)


@router.post("/deals/{deal_id}/proposal", status_code=201)
async def proposal(deal_id: uuid.UUID, body: ProposalIn, ctx: EditorDep) -> dict[str, Any]:
    p = await sales.write_proposal(
        ctx.session,
        await _business(ctx),
        deal_id,
        lines=[x.model_dump() for x in body.lines],
        discount_bp=body.discount_bp,
        owner=ctx.role == "owner",
        valid_days=body.valid_days,
    )
    (view,) = await views.proposal_rows(ctx.session, [p])
    return view


@router.get("/price-guide")
async def guide(ctx: BusinessDep, deal_type: str | None = None) -> dict[str, Any]:
    return await sales.price_guide(ctx.session, deal_type)


@router.get("/scorecard")
async def scorecard(ctx: BusinessDep) -> dict[str, Any]:
    return await sales.scorecard(ctx.session)


class PartnerIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    kind: str = Field(default="referral", pattern="^(referral|reseller|integration)$")
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    commission_bp: int = Field(default=1000, ge=0, le=5000)


@router.post("/partners", status_code=201)
async def add_partner(body: PartnerIn, ctx: EditorDep) -> dict[str, Any]:
    p = await sales.add_partner(ctx.session, await _business(ctx), **body.model_dump())
    return {"id": str(p.id), "code": p.code, "source": sales.partner_source(p)}


@router.get("/partners")
async def partners(ctx: BusinessDep) -> dict[str, Any]:
    rows = list((await ctx.session.execute(select(sales.Partner).order_by(sales.Partner.name))).scalars())
    return {"items": [await views.partner_row(ctx.session, p, ctx.business.currency) for p in rows]}
