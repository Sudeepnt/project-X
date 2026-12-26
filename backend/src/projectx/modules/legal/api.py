"""Legal and admin endpoints: contracts, obligations, assets, access, settings."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.modules.legal import service as legal
from projectx.modules.legal.models import Access, Asset, Contract, Obligation

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["legal"])


class ContractIn(BaseModel):
    kind: str = Field(pattern="^(customer|supplier|employment|nda|other)$")
    title: str = Field(min_length=1, max_length=200)
    counterparty: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=20, max_length=200_000)
    value_minor: int = Field(default=0, ge=0)
    start_date: date | None = None
    end_date: date | None = None
    auto_renews: bool = False
    notice_days: int = Field(default=30, ge=0, le=365)

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> ContractIn:
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("The contract ends before it starts")
        return self


class AssetIn(BaseModel):
    kind: str = Field(pattern="^(domain|software|device|certificate|other)$")
    name: str = Field(min_length=1, max_length=200)
    vendor: str = Field(default="", max_length=120)
    cost_minor: int = Field(default=0, ge=0)
    billing: str = Field(default="yearly", pattern="^(monthly|yearly|once)$")
    renews_on: date | None = None
    seats: int | None = Field(default=None, ge=0)
    owner_employee_id: uuid.UUID | None = None


class SettingsIn(BaseModel):
    standard_access: list[str] | None = Field(default=None, max_length=40)
    contract_min_value_minor: int | None = Field(default=None, ge=0)
    renewal_notice_days: int | None = Field(default=None, ge=1, le=90)
    templates: dict[str, str] | None = None


@router.get("/legal/contracts")
async def contracts(
    ctx: BusinessDep, status: str | None = None, limit: int | None = None, cursor: str | None = None
) -> dict[str, Any]:
    """Newest first. `next_cursor` is set while there are more."""
    size = clamp_limit(limit)
    stmt = select(Contract).order_by(Contract.created_at.desc(), Contract.id.desc()).limit(size + 1)
    if status:
        stmt = stmt.where(Contract.status.in_(status.split(",")))
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where(or_(Contract.created_at < ts, (Contract.created_at == ts) & (Contract.id < last_id)))
    rows = list((await ctx.session.execute(stmt)).scalars())
    more = len(rows) > size
    rows = rows[:size]
    return {
        "items": [legal.contract_view(c) for c in rows],
        "next_cursor": encode_cursor(rows[-1].created_at, rows[-1].id) if more else None,
    }


@router.get("/legal/contracts/{contract_id}")
async def contract(contract_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    c = await ctx.session.get(Contract, contract_id)
    if c is None:
        raise NotFound("Contract not found")
    return legal.contract_view(c)


@router.post("/legal/contracts", status_code=201)
async def upload(body: ContractIn, ctx: EditorDep) -> dict[str, Any]:
    """Add a signed contract; its dates become reminders and its obligations are read out in the background."""
    c = await legal.upload_contract(ctx.session, ctx.business, **body.model_dump())
    return legal.contract_view(c)


@router.get("/legal/obligations")
async def obligations(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(
        select(Obligation, Contract.title)
        .join(Contract, Contract.id == Obligation.contract_id)
        .order_by(Obligation.due_date)
        .limit(500)
    )
    return {
        "items": [
            {
                "id": str(o.id),
                "contract_id": str(o.contract_id),
                "contract_title": title,
                "kind": o.kind,
                "text": o.text,
                "evidence": o.evidence,
                "due_date": o.due_date.isoformat(),
            }
            for o, title in rows
        ]
    }


@router.get("/admin/assets")
async def assets(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(Asset).order_by(Asset.renews_on))).scalars()
    return {"items": [legal.asset_view(a) for a in rows]}


@router.post("/admin/assets", status_code=201)
async def add_asset(body: AssetIn, ctx: EditorDep) -> dict[str, Any]:
    a = Asset(business_id=ctx.business_id, currency=ctx.business.currency, **body.model_dump())
    ctx.session.add(a)
    await ctx.session.flush()
    return legal.asset_view(a)


@router.get("/admin/access")
async def access(ctx: BusinessDep) -> dict[str, Any]:
    ctx.require("admin")
    rows = (await ctx.session.execute(select(Access).order_by(Access.created_at.desc()).limit(500))).scalars()
    return {
        "items": [
            {
                "id": str(a.id),
                "employee_id": str(a.employee_id),
                "system": a.system,
                "status": a.status,
                "decision_id": str(a.decision_id) if a.decision_id else None,
            }
            for a in rows
        ]
    }


def _settings_view(s: Any) -> dict[str, Any]:
    return {
        **{k: getattr(s, k) for k in SettingsIn.model_fields},
        # What a draft is written from when the business has not put its own wording in.
        "default_templates": legal.TEMPLATES,
        "template_blanks": legal.TEMPLATE_BLANKS,
        "note": legal.TEMPLATE_NOTE,
    }


@router.get("/legal/settings")
async def get_settings(ctx: BusinessDep) -> dict[str, Any]:
    return _settings_view(await legal.settings_for(ctx.session, ctx.business_id))


@router.put("/legal/settings")
async def put_settings(body: SettingsIn, ctx: OwnerDep) -> dict[str, Any]:
    s = await legal.settings_for(ctx.session, ctx.business_id)
    # A field sent empty (null) is a field left alone, the same as one not sent.
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    for kind, text in (changes.get("templates") or {}).items():
        if kind not in legal.TEMPLATES:
            raise ValidationFailed(f"There is no template called {kind}")
        try:
            text.format_map(legal._Safe())
        except (ValueError, IndexError, KeyError, AttributeError) as exc:
            raise ValidationFailed(
                "A curly bracket in your wording has no partner. Write a blank as {counterparty}, with both brackets."
            ) from exc
    for k, v in changes.items():
        setattr(s, k, v)
    return _settings_view(s)
