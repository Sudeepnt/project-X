"""Quotes, credit notes, usage billing, cash forecast, budget, management reports, investor updates, data room."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select

from projectx.api.deps import AdminDep, BusinessDep, EditorDep
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.modules.finance import bank, books, lookups, planning, selling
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
    from projectx.modules.finance.money_api import quote_rows

    await lookups.known_customer(ctx.session, body.contact_id)
    q = await selling.create_quote(
        ctx.session,
        ctx.business,
        lines=[x.model_dump() for x in body.lines],
        contact_id=body.contact_id,
        deal_id=body.deal_id,
        valid_days=body.valid_days,
        notes=body.notes,
    )
    await ctx.session.flush()  # the card's id is on the row before it is read back
    await ctx.session.refresh(q)
    # The card it just made (None when this business lets quotes go out by themselves).
    return (await quote_rows(ctx, [q]))[0] | {"decision_id": str(q.decision_id) if q.decision_id else None}


@router.get("/quotes")
async def quotes(
    ctx: BusinessDep, status: str | None = None, cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    """Newest first, with the customer's name and the page the customer opens. Follow `next_cursor` for more."""
    from projectx.modules.finance.money_api import quote_rows

    stmt = select(selling.Quote)
    if status:
        stmt = stmt.where(selling.Quote.status.in_(status.split(",")))
    rows, more = await lookups.page(ctx.session, stmt, selling.Quote, cursor, limit, default=200)
    return {"items": await quote_rows(ctx, rows), "next_cursor": more}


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
        # Past its date, it can no longer be accepted, whether or not the nightly check has marked it yet.
        if q.status == "sent" and q.valid_until < today_in(business.timezone):
            view["status"] = "expired"
        return {
            "from": business.name,
            "answered_at": q.answered_at.isoformat() if q.answered_at else None,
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
    from projectx.modules.finance.money_api import credit_rows

    note = await selling.propose_credit(
        ctx.session, ctx.business, invoice_id, amount_minor=body.amount_minor, reason=body.reason
    )
    await ctx.session.flush()  # the card's id is on the row before it is read back
    await ctx.session.refresh(note)
    return (await credit_rows(ctx, [note]))[0] | {"decision_id": str(note.decision_id) if note.decision_id else None}


@router.get("/credit-notes")
async def credit_notes(
    ctx: BusinessDep, invoice_id: uuid.UUID | None = None, cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    """Newest first, with the invoice's number, its customer and the reason. Follow `next_cursor` for more."""
    from projectx.modules.finance.money_api import credit_rows

    stmt = select(selling.CreditNote)
    if invoice_id:
        stmt = stmt.where(selling.CreditNote.invoice_id == invoice_id)
    rows, more = await lookups.page(ctx.session, stmt, selling.CreditNote, cursor, limit, default=200)
    return {"items": await credit_rows(ctx, rows), "next_cursor": more}


class MeterIn(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_.-]{2,60}$")
    name: str = Field(min_length=2, max_length=200)
    unit: str = Field(default="unit", max_length=30)
    unit_price_minor: int = Field(ge=0)
    included_units: int = Field(default=0, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


@router.post("/usage/meters", status_code=201)
async def meter(body: MeterIn, ctx: EditorDep) -> dict[str, Any]:
    taken = await ctx.session.scalar(select(selling.UsageMeter.id).where(selling.UsageMeter.key == body.key))
    if taken is not None:
        raise Conflict("You already charge for something with that short name. Change it there, or pick another.")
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
    await lookups.known_customer(ctx.session, body.contact_id)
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


def _period(period: str) -> str:
    """A month as YYYY-MM, or a plain "no" (never a crash)."""
    try:
        bank.bounds(period)
    except ValueError:
        raise ValidationFailed("Use YYYY-MM") from None
    if len(period) != 7:
        raise ValidationFailed("Use YYYY-MM")
    return period


@router.put("/budget/{period}")
async def budget(period: str, body: BudgetIn, ctx: AdminDep) -> dict[str, Any]:
    _period(period)
    if any(amount < 0 for amount in body.lines.values()):
        raise ValidationFailed("A planned amount can't be below zero")
    n = await planning.set_budget(ctx.session, ctx.business_id, period, body.lines)
    return {"period": period, "lines": n}


@router.get("/budget/{period}")
async def budget_variance(period: str, ctx: BusinessDep) -> dict[str, Any]:
    _period(period)
    await books.setup(ctx.session, ctx.business)
    return {
        "period": period,
        "currency": ctx.business.currency,
        "lines": await planning.variance(ctx.session, period),
        # The lines a plan can be set for, so a screen never has to know the list of accounts.
        "accounts": [
            {"code": code, "name": name, "kind": kind} for code, name, kind in books.CHART if kind in planning.PLANNED
        ],
    }


@router.get("/reports/management/{period}")
async def report(period: str, ctx: BusinessDep) -> dict[str, Any]:
    """The month's report. It is kept (and filed in the data room) only once the month is closed; before that the
    same numbers are worked out and shown, and nothing is saved."""
    _period(period)
    await books.setup(ctx.session, ctx.business)
    closed = bool(
        await ctx.session.scalar(
            select(bank.MonthClose.id).where(bank.MonthClose.period == period, bank.MonthClose.status == "closed")
        )
    )
    saved = await ctx.session.scalar(
        select(planning.ManagementReport.id).where(planning.ManagementReport.period == period)
    )
    if closed or saved:
        body = (await planning.management_report(ctx.session, ctx.business, period)).body
    else:
        body = await planning.report_body(ctx.session, ctx.business, period)
    return {**body, "closed": closed}


@router.get("/records/{record_id}")
async def find_record(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """What a record of the books is, from its id alone, so a link that names only the id opens the right screen."""
    from projectx.modules.finance.models import Bill, TaxFiling

    kinds: tuple[tuple[str, Any], ...] = (
        ("bill", Bill),
        ("bank_transaction", bank.BankTransaction),
        ("month_close", bank.MonthClose),
        ("tax_filing", TaxFiling),
        ("investor_update", planning.InvestorUpdate),
        ("management_report", planning.ManagementReport),
        ("cash_forecast", planning.CashForecast),
        ("data_room_document", planning.RoomDocument),
        ("room_link", planning.RoomLink),
    )
    for kind, model in kinds:
        row = await ctx.session.get(model, record_id)
        if row is not None:
            return {"id": str(record_id), "kind": kind, "period": getattr(row, "period", None)}
    raise NotFound("Record not found")


class InvestorsIn(BaseModel):
    emails: list[EmailStr] = Field(max_length=200)


@router.put("/investors")
async def investors(body: InvestorsIn, ctx: AdminDep) -> dict[str, Any]:
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "investors": {"emails": [str(e) for e in body.emails]}}
    return {"investors": len(body.emails)}


@router.get("/investors")
async def investor_list(ctx: AdminDep) -> dict[str, Any]:
    return {"emails": planning.investor_emails(ctx.business)}


@router.get("/investor-updates")
async def updates(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(planning.InvestorUpdate).order_by(planning.InvestorUpdate.period.desc()))
    return {
        "items": [
            {
                "id": str(u.id),
                "period": u.period,
                "status": u.status,
                "subject": u.subject,
                "text": u.text,
                "recipients": u.recipients,
                "decision_id": str(u.decision_id) if u.decision_id else None,
                "sent_at": u.sent_at.isoformat() if u.sent_at else None,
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
    """File something already stored for this business (a brand library file, say) in the data room."""
    if not body.blob_key.startswith(f"{ctx.business_id}/") or ".." in body.blob_key:
        raise ValidationFailed("That file isn't one of this business's files")
    d = planning.RoomDocument(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(d)
    await ctx.session.flush()
    return {"id": str(d.id)}


MB = 1024 * 1024
ROOM_UPLOAD = 25 * MB
# What a data room holds: the first bytes of the file, then how it is served and its ending.
_ROOM_TYPES: tuple[tuple[bytes, str, str], ...] = (
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
)
_OFFICE = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def _room_type(head: bytes, filename: str) -> tuple[str, str] | None:
    for magic, mime, ext in _ROOM_TYPES:
        if head.startswith(magic):
            return mime, ext
    ending = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if head.startswith(b"PK\x03\x04") and ending in _OFFICE:
        return _OFFICE[ending], ending
    return None


@router.post("/data-room/documents/upload", status_code=201)
async def upload_doc(
    ctx: AdminDep,
    file: UploadFile = File(...),
    folder: str = Form(..., pattern="^(finance|legal|people|product|company)$"),
    title: str = Form("", max_length=200),
) -> dict[str, Any]:
    """Put a file straight into the data room. It is served only through a share link, for ten minutes at a time."""
    data = await file.read(ROOM_UPLOAD + 1)
    if not data:
        raise ValidationFailed("The file is empty")
    if len(data) > ROOM_UPLOAD:
        raise ValidationFailed("Files up to 25 MB")
    name = (file.filename or "").rsplit("/", 1)[-1]
    kind = _room_type(data[:16], name)
    if kind is None:
        raise ValidationFailed("Upload a PDF, a Word, Excel or PowerPoint file, or a PNG or JPEG image")
    mime, ext = kind
    doc_id = uuid.uuid4()
    key = f"{ctx.business_id}/data-room/{doc_id}.{ext}"
    await ctx.services.blobs.put(key, data, mime)
    shown = title.strip() or name.rsplit(".", 1)[0][:200] or "Document"
    d = planning.RoomDocument(id=doc_id, business_id=ctx.business_id, folder=folder, title=shown, blob_key=key)
    ctx.session.add(d)
    await ctx.session.flush()
    return {"id": str(d.id), "folder": d.folder, "title": d.title, "source": d.source}


@router.delete("/data-room/documents/{document_id}", status_code=204)
async def remove_doc(document_id: uuid.UUID, ctx: AdminDep) -> None:
    """Take a document out of the data room: every share link stops showing it at once. A file put here is deleted."""
    d = await ctx.session.get(planning.RoomDocument, document_id)
    if d is None:
        raise NotFound("Document not found")
    key = d.blob_key
    await ctx.session.delete(d)
    await ctx.session.flush()
    if key and key.startswith(f"{ctx.business_id}/data-room/"):  # a brand library file stays in the library
        await ctx.services.blobs.delete(key)


@router.get("/data-room")
async def room(ctx: AdminDep) -> dict[str, Any]:
    docs = (
        await ctx.session.execute(
            select(planning.RoomDocument).order_by(planning.RoomDocument.folder, planning.RoomDocument.created_at)
        )
    ).scalars()
    links = (
        await ctx.session.execute(select(planning.RoomLink).order_by(planning.RoomLink.created_at.desc()))
    ).scalars()
    views = (await ctx.session.execute(select(planning.RoomView))).scalars()
    now = utcnow()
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
                # The page to send, while the link is live (it can be worked out again at any time).
                "url": planning.room_url(ctx.services, ctx.business_id, x.id)
                if x.revoked_at is None and x.expires_at > now
                else None,
            }
            for x in links
        ],
    }


class ShareIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    folders: list[str] = Field(min_length=1, max_length=5)
    days: int = Field(default=14, ge=1, le=90)

    @field_validator("folders")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        if any(f not in planning.FOLDERS for f in v):
            raise ValueError("Choose from: " + ", ".join(planning.FOLDERS))
        return sorted(set(v), key=planning.FOLDERS.index)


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
