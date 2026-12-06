"""Unused seats, purchase requests, trips, document filing and backups."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AdminDep, BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.modules.legal import admin

router = APIRouter(prefix="/api/v1/b/{business_id}/admin", tags=["admin"])
MAX_DOC = 25 * 1024 * 1024


@router.get("/seat-reviews")
async def seat_reviews(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(admin.SeatReview).order_by(admin.SeatReview.renews_on))).scalars()
    return {
        "items": [
            {
                "id": str(r.id),
                "asset_id": str(r.asset_id),
                "renews_on": r.renews_on.isoformat(),
                "seats_paid": r.seats_paid,
                "seats_used": r.seats_used,
                "saving_minor": r.saving_minor,
                "status": r.status,
                "saved_minor": r.saved_minor,
            }
            for r in rows
        ]
    }


class QuoteIn(BaseModel):
    vendor: str = Field(min_length=1, max_length=200)
    amount_minor: int = Field(gt=0)
    note: str = Field(default="", max_length=300)


class BuyIn(BaseModel):
    item: str = Field(min_length=2, max_length=200)
    reason: str = Field(min_length=2, max_length=1000)
    kind: str = Field(default="other", pattern="^(software|device|service|other)$")
    quotes: list[QuoteIn] = Field(default_factory=list, max_length=5)


def _req(r: admin.PurchaseRequest) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "item": r.item,
        "status": r.status,
        "quotes": r.quotes,
        "chosen": r.chosen,
        "decision_id": str(r.decision_id) if r.decision_id else None,
        "bill_id": str(r.bill_id) if r.bill_id else None,
        "asset_id": str(r.asset_id) if r.asset_id else None,
    }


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
    return _req(r)


@router.post("/purchases/{request_id}/quotes")
async def quote(request_id: uuid.UUID, body: QuoteIn, ctx: BusinessDep) -> dict[str, Any]:
    r = await ctx.session.get(admin.PurchaseRequest, request_id, with_for_update=True)
    if r is None:
        raise NotFound("Request not found")
    return _req(await admin.add_quote(ctx.session, ctx.business, r, body.model_dump()))


@router.get("/purchases")
async def purchases(ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(select(admin.PurchaseRequest).order_by(admin.PurchaseRequest.created_at.desc()))
    ).scalars()
    return {"items": [_req(r) for r in rows]}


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
    rows = (await ctx.session.execute(select(admin.Trip).order_by(admin.Trip.start_date.desc()))).scalars()
    return {
        "items": [
            {
                "id": str(t.id),
                "destination": t.destination,
                "status": t.status,
                "budget_minor": t.budget_minor,
                "spent_minor": t.spent_minor,
            }
            for t in rows
        ]
    }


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
async def documents(ctx: BusinessDep, q: str = "", folder: str | None = None) -> dict[str, Any]:
    rows = await admin.search_documents(ctx.session, q, folder)
    return {
        "items": [
            {
                "id": str(d.id),
                "title": d.title,
                "folder": d.folder,
                "date": d.document_date.isoformat(),
                "status": d.status,
                "download": ctx.services.blobs.signed_url(d.blob_key, ttl_s=600),
            }
            for d in rows
        ]
    }


@router.post("/backups", status_code=201)
async def make_backup(ctx: OwnerDep) -> dict[str, Any]:
    await ctx.session.commit()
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
                "verified_at": b.verified_at.isoformat() if b.verified_at else None,
            }
            for b in rows
        ]
    }
