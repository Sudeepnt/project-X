"""Onboarding import endpoints: preview a file, commit it, follow progress."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, OwnerDep
from projectx.kernel.errors import Conflict, NotFound
from projectx.spine import history_import as hi

router = APIRouter(prefix="/api/v1/b/{business_id}/onboarding/import", tags=["onboarding"])


class PreviewIn(BaseModel):
    kind: str
    csv: str = Field(min_length=3, max_length=2_100_000)
    chase_open: bool = False  # chase imported open invoices like any other (customers get reminders)


@router.get("/kinds")
async def kinds(ctx: BusinessDep) -> dict[str, Any]:
    return {
        "kinds": {
            "contacts": {
                "columns": ["email", "name", "company", "phone", "type (customer or lead)", "tags"],
                "needs": "an email or a phone number on every row",
            },
            "invoices": {
                "columns": ["date", "total", "paid_on", "email", "name", "number", "due", "currency", "description"],
                "needs": "date and total; leave paid_on empty for open invoices",
            },
            "bills": {
                "columns": ["supplier", "date", "total", "paid_on", "due", "category", "currency"],
                "needs": "supplier, date and total",
            },
        },
        "max_rows": hi.MAX_ROWS,
        "promise": "Nothing is sent to anyone, no one becomes a subscriber, and open invoices are not chased "
        "unless you say so.",
    }


@router.post("/preview", status_code=201)
async def preview(body: PreviewIn, ctx: OwnerDep) -> dict[str, Any]:
    imp = await hi.preview(ctx.session, ctx.business, body.kind, body.csv, chase_open=body.chase_open)
    return hi.view(imp)


@router.post("/{import_id}/commit")
async def commit(import_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    return hi.view(await hi.commit(ctx.session, ctx.business, import_id))


@router.get("")
async def list_imports(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(hi.HistoryImport).order_by(hi.HistoryImport.created_at.desc()))).scalars()
    return {"items": [hi.view(r) for r in rows]}


@router.get("/{import_id}")
async def one(import_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    imp = await ctx.session.get(hi.HistoryImport, import_id)
    if imp is None:
        raise NotFound("Import not found")
    return hi.view(imp)


@router.delete("/{import_id}", status_code=204)
async def discard(import_id: uuid.UUID, ctx: OwnerDep) -> None:
    """A preview nobody goes on with is thrown away, with the copy of the file it holds."""
    imp = await ctx.session.get(hi.HistoryImport, import_id, with_for_update=True)
    if imp is None:
        raise NotFound("Import not found")
    if imp.status != "previewed":
        raise Conflict("Only a file that hasn't been brought in yet can be thrown away")
    await ctx.session.delete(imp)
