"""Quotes, credit notes, usage billing, cash forecast, budget, management reports, investor updates, data room."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from projectx.api.deps import AdminDep, BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import today_in, utcnow
from projectx.modules.finance import planning, selling
from projectx.services import Services
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/finance", tags=["finance"])
public_router = APIRouter(prefix="/api/v1/public", tags=["public"])


class LineIn(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    quantity: int = Field(default=1, gt=0)
    unit_minor: int = Field(ge=0)


class QuoteIn(BaseModel):
    lines: list[LineIn] = Field(min_length=1, max_length=50)
    contact_id: uuid.UUID | None = None
    deal_id: uuid.UUID | None = None
    valid_days: int = Field(default=30, ge=1, le=180)
    notes: str = Field(default="", max_length=2000)


@router.post("/quotes", status_code=201)
async def quote(body: QuoteIn, ctx: EditorDep) -> dict[str, Any]:
    q = await selling.create_quote(
        ctx.session,
        ctx.business,
        lines=[x.model_dump() for x in body.lines],
        contact_id=body.contact_id,
        deal_id=body.deal_id,
        valid_days=body.valid_days,
        notes=body.notes,
    )
    return selling.quote_view(q)


@router.get("/quotes")
async def quotes(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(selling.Quote).order_by(selling.Quote.created_at.desc()))
    return {"items": [selling.quote_view(q) for q in rows.scalars()]}


class AnswerIn(BaseModel):
    accept: bool
    reason: str | None = Field(default=None, max_length=500)


@public_router.get("/quotes/{token}")
async def public_quote(token: str, request: Request) -> dict[str, Any]:
    services: Services = request.app.state.services
    ids = selling.quote_ids(services, token)
    if ids is None:
        raise NotFound("Quote not found")
    async with services.db.tenant(ids[0]) as session:
        q = await session.get(selling.Quote, ids[1])
        business = await session.get(Business, ids[0])
        if q is None or business is None or q.status == "draft":
            raise NotFound("Quote not found")
        view = selling.quote_view(q)
        return {
            "from": business.name,
            **{
                k: view[k]
                for k in (
                    "number",
                    "currency",
                    "lines",
                    "subtotal_minor",
                    "tax_minor",
                    "total_minor",
                    "valid_until",
                    "status",
                )
            },
        }


@public_router.post("/quotes/{token}/answer")
async def public_answer(token: str, body: AnswerIn, request: Request) -> dict[str, Any]:
    services: Services = request.app.state.services
    ids = selling.quote_ids(services, token)
    if ids is None:
        raise NotFound("Quote not found")
    q = await selling.answer_quote(services, ids[0], ids[1], accept=body.accept, reason=body.reason)
    return {"status": q.status}


class CreditIn(BaseModel):
    amount_minor: int = Field(gt=0)
    reason: str = Field(min_length=2, max_length=500)


@router.post("/invoices/{invoice_id}/credit-notes", status_code=201)
async def credit(invoice_id: uuid.UUID, body: CreditIn, ctx: EditorDep) -> dict[str, Any]:
    note = await selling.propose_credit(
        ctx.session, ctx.business, invoice_id, amount_minor=body.amount_minor, reason=body.reason
    )
    return selling.credit_view(note)


@router.get("/credit-notes")
async def credit_notes(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(selling.CreditNote).order_by(selling.CreditNote.created_at.desc()))
    return {"items": [selling.credit_view(n) for n in rows.scalars()]}


class MeterIn(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_.-]{2,60}$")
    name: str = Field(min_length=2, max_length=200)
    unit: str = Field(default="unit", max_length=30)
    unit_price_minor: int = Field(ge=0)
    included_units: int = Field(default=0, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


@router.post("/usage/meters", status_code=201)
async def meter(body: MeterIn, ctx: EditorDep) -> dict[str, Any]:
    m = selling.UsageMeter(
        business_id=ctx.business_id,
        **body.model_dump(exclude={"currency"}),
        currency=(body.currency or ctx.business.currency).upper(),
    )
    ctx.session.add(m)
    await ctx.session.flush()
    return {"id": str(m.id), "key": m.key}


class UsageIn(BaseModel):
    meter: str
    contact_id: uuid.UUID
    quantity: int = Field(gt=0)
    occurred_on: date | None = None
    idempotency_key: str = Field(min_length=1, max_length=120)


@router.post("/usage")
async def usage(body: UsageIn, ctx: EditorDep) -> dict[str, Any]:
    new = await selling.record_usage(
        ctx.session,
        ctx.business_id,
        meter_key=body.meter,
        contact_id=body.contact_id,
        quantity=body.quantity,
        occurred_on=body.occurred_on or today_in(ctx.business.timezone),
        idempotency_key=body.idempotency_key,
    )
    return {"recorded": new}


@router.get("/forecast")
async def cash_forecast(ctx: BusinessDep) -> dict[str, Any]:
    f = await planning.forecast(ctx.session, ctx.business, today_in(ctx.business.timezone))
    past = (
        await ctx.session.execute(
            select(planning.CashForecast.error_bp).where(planning.CashForecast.error_bp.is_not(None))
        )
    ).scalars()
    errors = [int(e) for e in past if e is not None]
    f["past_error_bp"] = sum(errors) // len(errors) if errors else None
    return f


class BudgetIn(BaseModel):
    lines: dict[str, int] = Field(max_length=30)


@router.put("/budget/{period}")
async def budget(period: str, body: BudgetIn, ctx: AdminDep) -> dict[str, Any]:
    date.fromisoformat(period + "-01")
    n = await planning.set_budget(ctx.session, ctx.business_id, period, body.lines)
    return {"period": period, "lines": n}


@router.get("/budget/{period}")
async def budget_variance(period: str, ctx: BusinessDep) -> dict[str, Any]:
    date.fromisoformat(period + "-01")
    return {"period": period, "lines": await planning.variance(ctx.session, period)}


@router.get("/reports/management/{period}")
async def report(period: str, ctx: BusinessDep) -> dict[str, Any]:
    date.fromisoformat(period + "-01")
    row = await planning.management_report(ctx.session, ctx.business, period)
    return row.body


class InvestorsIn(BaseModel):
    emails: list[EmailStr] = Field(max_length=200)


@router.put("/investors")
async def investors(body: InvestorsIn, ctx: AdminDep) -> dict[str, Any]:
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "investors": {"emails": [str(e) for e in body.emails]}}
    return {"investors": len(body.emails)}


@router.get("/investor-updates")
async def updates(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(planning.InvestorUpdate).order_by(planning.InvestorUpdate.period.desc()))
    return {
        "items": [
            {
                "id": str(u.id),
                "period": u.period,
                "status": u.status,
                "text": u.text,
                "recipients": u.recipients,
                "decision_id": str(u.decision_id) if u.decision_id else None,
            }
            for u in rows.scalars()
        ]
    }


class DocIn(BaseModel):
    folder: str = Field(pattern="^(finance|legal|people|product|company)$")
    title: str = Field(min_length=1, max_length=200)
    blob_key: str = Field(min_length=3, max_length=300)


@router.post("/data-room/documents", status_code=201)
async def add_doc(body: DocIn, ctx: AdminDep) -> dict[str, Any]:
    d = planning.RoomDocument(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(d)
    await ctx.session.flush()
    return {"id": str(d.id)}


@router.get("/data-room")
async def room(ctx: AdminDep) -> dict[str, Any]:
    docs = (await ctx.session.execute(select(planning.RoomDocument).order_by(planning.RoomDocument.folder))).scalars()
    links = (await ctx.session.execute(select(planning.RoomLink))).scalars()
    views = (await ctx.session.execute(select(planning.RoomView))).scalars()
    seen: dict[str, int] = {}
    for v in views:
        seen[str(v.link_id)] = seen.get(str(v.link_id), 0) + 1
    return {
        "documents": [{"id": str(d.id), "folder": d.folder, "title": d.title, "source": d.source} for d in docs],
        "links": [
            {
                "id": str(x.id),
                "label": x.label,
                "folders": x.folders,
                "expires_at": x.expires_at.isoformat(),
                "revoked": x.revoked_at is not None,
                "views": seen.get(str(x.id), 0),
            }
            for x in links
        ],
    }


class ShareIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    folders: list[str] = Field(min_length=1, max_length=5)
    days: int = Field(default=14, ge=1, le=90)


@router.post("/data-room/links", status_code=201)
async def share(body: ShareIn, ctx: AdminDep) -> dict[str, Any]:
    link, url = await planning.share_room(ctx.services, ctx.session, ctx.business_id, **body.model_dump())
    return {"id": str(link.id), "url": url}


@router.post("/data-room/links/{link_id}/revoke")
async def revoke(link_id: uuid.UUID, ctx: AdminDep) -> dict[str, Any]:
    link = await ctx.session.get(planning.RoomLink, link_id, with_for_update=True)
    if link is None:
        raise NotFound("Link not found")
    link.revoked_at = link.revoked_at or utcnow()
    return {"revoked": True}


@public_router.get("/data-room/{token}")
async def public_room(token: str, request: Request) -> dict[str, Any]:
    return await planning.open_room(request.app.state.services, token, None)


@public_router.get("/data-room/{token}/{document_id}")
async def public_doc(token: str, document_id: uuid.UUID, request: Request) -> dict[str, Any]:
    return await planning.open_room(request.app.state.services, token, document_id)
