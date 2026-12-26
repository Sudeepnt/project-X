"""Unused seats, purchase requests, trips, document filing and backups, and the corrections a person makes by hand to
the equipment and access lists (the lists themselves are in `api.py`)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from projectx.api.deps import AdminDep, BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit
from projectx.modules.legal import admin, office

router = APIRouter(prefix="/api/v1/b/{business_id}/admin", tags=["admin"])
MAX_DOC = 25 * 1024 * 1024


class AssetChange(BaseModel):
    """Only what is sent changes; a date, a seat count or an owner can be sent empty to clear it."""

    name: str = Field(default="", min_length=1, max_length=200)
    vendor: str = Field(default="", max_length=120)
    cost_minor: int = Field(default=0, ge=0)
    billing: str = Field(default="yearly", pattern="^(monthly|yearly|once)$")
    renews_on: date | None = None
    seats: int | None = Field(default=None, ge=0, le=100_000)
    owner_employee_id: uuid.UUID | None = None
    status: str = Field(default="active", pattern="^(active|cancelled)$")


@router.patch("/assets/{asset_id}")
async def change_asset(asset_id: uuid.UUID, body: AssetChange, ctx: EditorDep) -> dict[str, Any]:
    a = await office.change_asset(ctx.session, ctx.business, asset_id, body.model_dump(exclude_unset=True))
    return (await office.assets_view(ctx.session, [a]))[0]


class AccessIn(BaseModel):
    employee_id: uuid.UUID
    system: str = Field(min_length=2, max_length=80)


@router.post("/access", status_code=201)
async def record_access(body: AccessIn, ctx: AdminDep) -> dict[str, Any]:
    """Note an account someone already has."""
    a = await office.record_access(ctx.session, ctx.business, body.employee_id, body.system, ctx.user.id)
    return (await office.access_view(ctx.session, ctx.business, [a]))[0]


@router.post("/access/{access_id}/remove")
async def remove_access(access_id: uuid.UUID, ctx: AdminDep) -> dict[str, Any]:
    """Someone should no longer have it: makes the task for a person to remove it."""
    a = await office.ask_removal(ctx.session, ctx.business, access_id, ctx.user.id)
    return (await office.access_view(ctx.session, ctx.business, [a]))[0]


@router.get("/seat-reviews")
async def seat_reviews(ctx: BusinessDep) -> dict[str, Any]:
    return {"items": await office.seat_reviews(ctx.session)}


class QuoteIn(BaseModel):
    vendor: str = Field(min_length=1, max_length=200)
    amount_minor: int = Field(gt=0)
    note: str = Field(default="", max_length=300)


class BuyIn(BaseModel):
    item: str = Field(min_length=2, max_length=200)
    reason: str = Field(min_length=2, max_length=1000)
    kind: str = Field(default="other", pattern="^(software|device|service|other)$")
    quotes: list[QuoteIn] = Field(default_factory=list, max_length=5)


@router.post("/purchases", status_code=201)
async def buy(body: BuyIn, ctx: BusinessDep) -> dict[str, Any]:
    r = await admin.ask_to_buy(
        ctx.session,
        ctx.business,
        user_id=ctx.user.id,
        item=body.item,
        reason=body.reason,
        kind=body.kind,
        quotes=[q.model_dump() for q in body.quotes],
    )
    return (await office.purchases_view(ctx.session, [r]))[0]


@router.post("/purchases/{request_id}/quotes")
async def quote(request_id: uuid.UUID, body: QuoteIn, ctx: BusinessDep) -> dict[str, Any]:
    r = await ctx.session.get(admin.PurchaseRequest, request_id, with_for_update=True)
    if r is None:
        raise NotFound("Request not found")
    r = await admin.add_quote(ctx.session, ctx.business, r, body.model_dump())
    return (await office.purchases_view(ctx.session, [r]))[0]


@router.get("/purchases")
async def purchases(ctx: BusinessDep) -> dict[str, Any]:
    rows = list(
        (
            await ctx.session.execute(select(admin.PurchaseRequest).order_by(admin.PurchaseRequest.created_at.desc()))
        ).scalars()
    )
    limit = (ctx.business.settings or {}).get("admin", {}).get("two_quotes_above_minor")
    return {
        "items": await office.purchases_view(ctx.session, rows),
        "two_quotes_above_minor": admin.DEFAULT_QUOTE_THRESHOLD_MINOR if limit is None else int(limit),
        "currency": ctx.business.currency,
    }


class TripIn(BaseModel):
    employee_id: uuid.UUID
    destination: str = Field(min_length=2, max_length=200)
    purpose: str = Field(min_length=2, max_length=500)
    start_date: date
    end_date: date
    budget_minor: int = Field(gt=0)


@router.post("/trips", status_code=201)
async def trip(body: TripIn, ctx: BusinessDep) -> dict[str, Any]:
    t = await admin.ask_to_travel(ctx.session, ctx.business, **body.model_dump())
    return {"id": str(t.id), "status": t.status, "decision_id": str(t.decision_id)}


@router.get("/trips")
async def trips(ctx: BusinessDep) -> dict[str, Any]:
    rows = list((await ctx.session.execute(select(admin.Trip).order_by(admin.Trip.start_date.desc()))).scalars())
    return {"items": await office.trips_view(ctx.session, rows)}


@router.post("/documents", status_code=201)
async def upload(
    ctx: EditorDep, file: UploadFile = File(...), title: str = Form(""), document_date: date | None = Form(None)
) -> dict[str, Any]:
    data = await file.read(MAX_DOC + 1)
    if len(data) > MAX_DOC:
        raise ValidationFailed("Files up to 25 MB")
    doc, new = await admin.file_document(
        ctx.services,
        ctx.session,
        ctx.business,
        title=title or file.filename or "document",
        data=data,
        content_type=file.content_type or "application/octet-stream",
        document_date=document_date,
    )
    return {
        "id": str(doc.id),
        "folder": doc.folder,
        "duplicate": not new,
        "keep_until": doc.keep_until.isoformat() if doc.keep_until else None,
    }


@router.get("/documents")
async def documents(
    ctx: BusinessDep,
    q: str = "",
    folder: str | None = None,
    status: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict[str, Any]:
    """The latest document date first. `next_cursor` is set while there are more."""
    rows, more = await office.documents_page(
        ctx.session, q=q, folder=folder, status=status, size=clamp_limit(limit), cursor=cursor
    )
    return {"items": [office.document_view(ctx.services, d) for d in rows], "next_cursor": more}


class DocumentChange(BaseModel):
    """Only what is sent changes; an empty `keep_until` keeps it for good."""

    title: str = Field(default="", min_length=1, max_length=300)
    folder: str = Field(default="other")
    document_date: date = Field(default_factory=date.today)
    keep_until: date | None = None

    @field_validator("folder")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in office.FOLDERS:
            raise ValueError(f"The folder is one of: {', '.join(office.FOLDERS)}")
        return v


@router.patch("/documents/{document_id}")
async def change_document(document_id: uuid.UUID, body: DocumentChange, ctx: EditorDep) -> dict[str, Any]:
    d = await office.change_document(ctx.session, ctx.business, document_id, body.model_dump(exclude_unset=True))
    return office.document_view(ctx.services, d)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: uuid.UUID, ctx: OwnerDep) -> None:
    await office.delete_document(ctx.services, ctx.session, ctx.business, document_id, ctx.user.id)


@router.get("/records/{record_id}")
async def record(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """Whatever this id is on the office lists, with its details."""
    return await office.record(
        ctx.services, ctx.session, ctx.business, record_id, may_admin=ctx.role in ("owner", "admin")
    )


@router.post("/backups", status_code=201)
async def make_backup(ctx: OwnerDep) -> dict[str, Any]:
    b = await admin.backup(ctx.services, ctx.business_id)
    return {"id": str(b.id), "status": b.status, "files": b.files, "size": b.size}


@router.get("/backups")
async def backups(ctx: AdminDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(admin.Backup).order_by(admin.Backup.created_at.desc()))).scalars()
    return {
        "items": [
            {
                "id": str(b.id),
                "status": b.status,
                "files": b.files,
                "size": b.size,
                "made_at": b.created_at.isoformat(),
                "verified_at": b.verified_at.isoformat() if b.verified_at else None,
            }
            for b in rows
        ]
    }
