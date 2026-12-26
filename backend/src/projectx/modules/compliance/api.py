"""Compliance calendar, rules, licences and audit bundles."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import today_in
from projectx.modules.compliance import service as c
from projectx.modules.compliance.calendars import CALENDARS, STARTER_NOTE
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/compliance", tags=["tax and compliance"])


@router.get("/calendar")
async def calendar(ctx: BusinessDep) -> dict[str, Any]:
    await c.plan(ctx.session, ctx.business, today_in(ctx.business.timezone))
    rows = await ctx.session.execute(select(c.ComplianceItem).order_by(c.ComplianceItem.due_date))
    return {
        "country": ctx.business.country,
        "starter_rules": [r.key for r in CALENDARS.get(ctx.business.country or "", ())],
        "note": STARTER_NOTE,
        "items": [c.item_view(i) for i in rows.scalars()],
    }


class RuleIn(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_.-]{2,40}$")
    title: str = Field(min_length=2, max_length=200)
    authority: str = Field(default="", max_length=200)
    area: str = Field(default="tax", pattern="^(tax|payroll|legal|admin)$")
    kind: str = Field(default="filing", pattern="^(filing|payment|year_end|registration)$")
    monthly_day: int | None = Field(default=None, ge=1, le=28)
    quarterly_offset_days: int | None = Field(default=None, ge=0, le=365)
    yearly: list[tuple[int, int]] = Field(default_factory=list, max_length=12)
    lead_days: int = Field(default=c.DEFAULT_LEAD_DAYS, ge=1, le=120)


@router.post("/rules", status_code=201)
async def add_rule(body: RuleIn, ctx: EditorDep) -> dict[str, Any]:
    if not (body.monthly_day or body.quarterly_offset_days is not None or body.yearly):
        raise ValidationFailed("Say when it's due: a day each month, days after each quarter, or dates each year")
    for m, d in body.yearly:
        try:
            date(2025, m, d)  # not a leap year: a date that only exists some years is refused too
        except ValueError as exc:
            raise ValidationFailed(f"There is no day {d} in month {m}") from exc
    if await ctx.session.scalar(select(c.ComplianceRule.id).where(c.ComplianceRule.key == body.key).limit(1)):
        raise Conflict("You already have a deadline with this name")
    r = c.ComplianceRule(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(r)
    await ctx.session.flush()
    return {"id": str(r.id), "key": f"custom:{r.key}"}


def _when(r: Any) -> dict[str, Any]:
    return {
        "monthly_day": r.monthly_day,
        "quarterly_offset_days": r.quarterly_offset_days,
        "yearly": [[int(m), int(d)] for m, d in (r.yearly or ())],
    }


@router.get("/rules")
async def rules(ctx: BusinessDep) -> dict[str, Any]:
    """The starter rules for the business's country (and which are turned off), and the rules it added itself."""
    disabled = set(((ctx.business.settings or {}).get("compliance") or {}).get("disabled_rules") or [])
    own = (await ctx.session.execute(select(c.ComplianceRule).order_by(c.ComplianceRule.created_at))).scalars()
    return {
        "country": ctx.business.country,
        "note": STARTER_NOTE,
        "starter": [
            {
                "key": r.key,
                "title": r.title,
                "authority": r.authority,
                "area": r.module,
                "kind": r.kind,
                "professional": r.handshake,
                "off": r.key in disabled,
                **_when(r),
            }
            for r in CALENDARS.get(ctx.business.country or "", ())
        ],
        "own": [
            {
                "id": str(r.id),
                "key": f"custom:{r.key}",
                "title": r.title,
                "authority": r.authority,
                "area": r.area,
                "kind": r.kind,
                "lead_days": r.lead_days,
                **_when(r),
            }
            for r in own
        ],
        "disabled_rules": sorted(disabled),
    }


class DisableIn(BaseModel):
    disabled_rules: list[str] = Field(default_factory=list, max_length=100)


@router.put("/settings")
async def settings(body: DisableIn, ctx: OwnerDep) -> dict[str, Any]:
    """Turn off starter rules that don't apply (e.g. not VAT-registered)."""
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "compliance": body.model_dump()}
    return body.model_dump()


class LicenceIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    number: str = Field(default="", max_length=100)
    authority: str = Field(default="", max_length=200)
    expires_on: date
    lead_days: int = Field(default=30, ge=1, le=180)


@router.post("/licences", status_code=201)
async def add_licence(body: LicenceIn, ctx: EditorDep) -> dict[str, Any]:
    lic = c.Licence(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(lic)
    await ctx.session.flush()
    return {"id": str(lic.id), "name": lic.name, "expires_on": lic.expires_on.isoformat()}


async def _licence(ctx: BusinessDep, licence_id: uuid.UUID) -> c.Licence:
    lic = await ctx.session.get(c.Licence, licence_id, with_for_update=True)
    if lic is None:
        raise NotFound("That licence isn't on your list any more")
    return lic


@router.patch("/licences/{licence_id}")
async def edit_licence(licence_id: uuid.UUID, body: LicenceIn, ctx: EditorDep) -> dict[str, Any]:
    lic = await _licence(ctx, licence_id)
    if body.expires_on != lic.expires_on or body.name != lic.name:
        await c.drop_licence_items(ctx.session, ctx.business_id, lic.id, "The licence was changed.")
    for key, value in body.model_dump().items():
        setattr(lic, key, value)
    return {"id": str(lic.id), "name": lic.name, "expires_on": lic.expires_on.isoformat()}


@router.delete("/licences/{licence_id}", status_code=204)
async def remove_licence(licence_id: uuid.UUID, ctx: EditorDep) -> None:
    lic = await _licence(ctx, licence_id)
    await c.drop_licence_items(ctx.session, ctx.business_id, lic.id, "The licence was taken off the list.")
    await ctx.session.delete(lic)


@router.get("/licences")
async def licences(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(c.Licence).order_by(c.Licence.expires_on))).scalars()
    return {
        "items": [
            {
                "id": str(x.id),
                "name": x.name,
                "number": x.number,
                "authority": x.authority,
                "expires_on": x.expires_on.isoformat(),
                "lead_days": x.lead_days,
                "status": x.status,
            }
            for x in rows
        ]
    }


class BundleIn(BaseModel):
    start: date
    end: date


def _bundle(row: c.AuditBundle, ctx: BusinessDep) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "period_start": row.period_start.isoformat(),
        "period_end": row.period_end.isoformat(),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "contents": row.contents,
        "download": ctx.services.blobs.signed_url(row.blob_key),
    }


@router.post("/audit-bundles", status_code=201)
async def bundle(body: BundleIn, ctx: EditorDep) -> dict[str, Any]:
    return _bundle(await c.build_bundle(ctx.services, ctx.session, ctx.business, body.start, body.end), ctx)


@router.get("/audit-bundles")
async def bundles(ctx: BusinessDep, limit: int | None = None, cursor: str | None = None) -> dict[str, Any]:
    """Every pack built so far, newest first, each with a fresh download link."""
    size = clamp_limit(limit)
    stmt = select(c.AuditBundle).order_by(c.AuditBundle.created_at.desc(), c.AuditBundle.id.desc()).limit(size + 1)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where(
            or_(c.AuditBundle.created_at < ts, (c.AuditBundle.created_at == ts) & (c.AuditBundle.id < last_id))
        )
    rows = list((await ctx.session.execute(stmt)).scalars())
    more = len(rows) > size
    rows = rows[:size]
    return {
        "items": [_bundle(r, ctx) for r in rows],
        "next_cursor": encode_cursor(rows[-1].created_at, rows[-1].id) if more else None,
    }


@router.get("/audit-bundles/{bundle_id}")
async def get_bundle(bundle_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    row = await ctx.session.get(c.AuditBundle, bundle_id)
    if row is None:
        raise NotFound("Bundle not found")
    return _bundle(row, ctx)
