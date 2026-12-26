"""Marketplace endpoints: the kit (reference and dry-run check), partners and their listings, staff review, the
catalog, installs per business, and signed signals from partners' systems."""

from __future__ import annotations

import uuid
from typing import Any

import orjson
from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AuthDep, BusinessDep, OwnerDep, ServicesDep
from projectx.kernel.errors import Forbidden, NotFound, ValidationFailed
from projectx.spine.ledger.service import Actor
from projectx.spine.marketplace import kit
from projectx.spine.marketplace import service as mp

router = APIRouter(prefix="/api/v1/marketplace", tags=["marketplace"])
business_router = APIRouter(prefix="/api/v1/b/{business_id}/marketplace", tags=["marketplace: installs"])


def _staff(auth: Any) -> None:
    if not auth.user.is_staff:
        raise Forbidden("Staff only")


# ---------------------------------------------------------------- the kit


@router.get("/kit")
async def kit_reference(auth: AuthDep) -> dict[str, Any]:
    """Everything a partner needs to write a manifest: the schema and what it may refer to."""
    from projectx.spine.ledger.events import _REGISTRY as EVENTS
    from projectx.spine.modules import load_modules as modules
    from projectx.spine.packs.registry import LOOPS
    from projectx.spine.policy.actions import all_actions
    from projectx.spine.policy.levels import Level

    return {
        "schema": kit.Manifest.model_json_schema(),
        "guide": kit.__doc__,
        "modules": sorted(m.key for m in modules() if m.key not in kit.FORBIDDEN_MODULES),
        "departments": [{"key": m.key, "title": m.title} for m in modules() if m.key not in kit.FORBIDDEN_MODULES],
        "loops": sorted(LOOPS),
        "events": {k: {"description": e.description, "fields": sorted(kit._fields(e))} for k, e in EVENTS.items()},
        "actions": {
            a.key: {"title": a.title, "module": a.module, "most": a.max_level.name}
            for a in all_actions()
            if a.max_level != Level.NEVER
        },
        "professionals": list(kit.PROFESSIONALS),
    }


class ManifestIn(BaseModel):
    manifest: dict[str, Any]
    price_minor: int = Field(default=0, ge=0, le=1_000_000)


@router.post("/kit/check")
async def kit_check(body: ManifestIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        partner = await mp.partner_of(session, auth.user.id)
        return kit.check(body.manifest, partner_slug=partner.slug)


# ---------------------------------------------------------------- partners


class PartnerIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)


def _partner_view(p: mp.PackPartner) -> dict[str, Any]:
    return {"id": str(p.id), "name": p.name, "slug": p.slug, "share_bp": p.share_bp, "status": p.status}


@router.post("/partners", status_code=201)
async def become_partner(body: PartnerIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        return _partner_view(await mp.become_partner(session, auth.user.id, body.name, auth.user.email))


@router.get("/partners/me")
async def partner_me(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        p = await mp.partner_of(session, auth.user.id)
        listings = (await session.execute(select(mp.PackListing).where(mp.PackListing.partner_id == p.id))).scalars()
        out = []
        for lst in listings:
            versions = list(
                (
                    await session.execute(
                        select(mp.PackVersion)
                        .where(mp.PackVersion.listing_id == lst.id)
                        .order_by(mp.PackVersion.version.desc())
                    )
                ).scalars()
            )
            newest = versions[0].manifest if versions else {}  # what the partner goes on writing from
            out.append(
                {**mp.listing_view(lst, p.name), "versions": [_version_view(v) for v in versions], "manifest": newest}
            )
        return {"partner": _partner_view(p), "listings": out, "earnings": await mp.earnings(session, p.id)}


def _version_view(v: mp.PackVersion) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "version": v.version,
        "status": v.status,
        "ok": bool(v.report.get("ok")),
        "problems": v.report.get("problems", []),
        "review_note": v.review_note,
        "price_minor": v.price_minor,
    }


@router.post("/listings", status_code=201)
async def save_listing(body: ManifestIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        p = await mp.partner_of(session, auth.user.id)
        listing, version = await mp.save_version(session, p, body.manifest, price_minor=body.price_minor)
        return {**mp.listing_view(listing, p.name), "version": _version_view(version)}


@router.post("/listings/{listing_id}/submit")
async def submit(listing_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        p = await mp.partner_of(session, auth.user.id)
        return _version_view(await mp.submit(session, p, listing_id))


# ---------------------------------------------------------------- staff review


@router.get("/review")
async def review_queue(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        rows = (
            await session.execute(
                select(mp.PackVersion, mp.PackListing, mp.PackPartner.name)
                .join(mp.PackListing, mp.PackListing.id == mp.PackVersion.listing_id)
                .join(mp.PackPartner, mp.PackPartner.id == mp.PackListing.partner_id)
                .where(mp.PackVersion.status == "in_review")
                .order_by(mp.PackVersion.updated_at)
            )
        ).all()
        return {
            "items": [
                {
                    **mp.listing_view(lst, partner),  # price, country, who uses it now
                    **_version_view(v),
                    "key": lst.key,
                    "title": str(v.manifest.get("title") or lst.title),  # the version's own words, not what is on offer
                    "description": str(v.manifest.get("description") or ""),
                    "module": str(v.manifest.get("module") or lst.module),
                    "country": v.manifest.get("country") or None,
                    "manifest": v.manifest,
                    **mp.reach(kit.Manifest.model_validate(v.manifest)),  # only a clean manifest gets this far
                }
                for v, lst, partner in rows
            ]
        }


class ReviewIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=2000)


@router.post("/versions/{version_id}/review")
async def review(version_id: uuid.UUID, body: ReviewIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        v = await mp.review(
            session, services.settings, version_id, approve=body.approve, note=body.note, staff_id=auth.user.id
        )
        return _version_view(v)


@router.get("/payouts")
async def payouts(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        return {"items": await mp.owed(session)}


class PaidIn(BaseModel):
    through: str = Field(pattern=r"^\d{4}-\d{2}$")
    amount_minor: int = Field(gt=0)
    reference: str = Field(default="", max_length=200)


@router.post("/payouts/{partner_id}/paid")
async def paid(partner_id: uuid.UUID, body: PaidIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    async with services.db.session() as session:
        total = await mp.mark_paid(session, services.settings, partner_id, **body.model_dump())
        return {"paid_minor": total}


# ---------------------------------------------------------------- catalog


@router.get("/packs")
async def catalog(
    auth: AuthDep, services: ServicesDep, country: str | None = None, module: str | None = None
) -> dict[str, Any]:
    async with services.db.session() as session:
        return {"items": await mp.catalog(session, country=country, module=module)}


@router.get("/packs/{listing_id}")
async def listing(listing_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    async with services.db.session() as session:
        lst = await session.get(mp.PackListing, listing_id)
        if lst is None or lst.status != "live" or lst.live_version is None:
            raise NotFound("That pack isn't available")
        m = await mp.live_manifest(session, lst.id, lst.live_version)
        partner = await session.get(mp.PackPartner, lst.partner_id)
        return {
            **mp.listing_view(lst, partner.name if partner else None),
            "playbook": m.playbook,
            "graded_by": m.graded_by,
            **mp.reach(m),
            "proposes": sorted({t.propose.action for t in m.triggers}),
            "reacts_to": sorted({t.event for t in m.triggers}),
            "compliance_rules": [r.title for r in m.compliance_rules],
            "handshake": m.handshake,
        }


# ---------------------------------------------------------------- installs


class InstallIn(BaseModel):
    listing_id: uuid.UUID
    confirm_cost: bool = False


def _install_view(row: mp.PackInstall, listing: mp.PackListing | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "listing_id": str(row.listing_id),
        "title": listing.title if listing else None,
        "available": listing is not None and listing.status == "live",
        "installed_at": row.created_at.isoformat() if row.created_at else None,
        "version": row.version,
        "status": row.status,
        "price_minor": row.price_minor,
        "rules_added": row.rules,
        "proposed": row.proposed,
        "rating": row.rating,
    }


@business_router.post("/installs", status_code=201)
async def install(body: InstallIn, ctx: OwnerDep) -> dict[str, Any]:
    row, secret = await mp.install(
        ctx.services, ctx.business, body.listing_id, confirm_cost=body.confirm_cost, actor=Actor.user(ctx.user.id)
    )
    base = ctx.services.settings.base_url.rstrip("/")
    return {
        **_install_view(row),
        "signals": {  # give these to the partner's system, once; it signs each signal body with the secret
            "url": f"{base}/api/v1/marketplace/signals/{ctx.business_id}/{row.id}",
            "secret": secret,
            "header": "X-Signature (hex HMAC-SHA256 of the body)",
        },
    }


@business_router.get("/installs")
async def installs(ctx: BusinessDep) -> dict[str, Any]:
    rows = list((await ctx.session.execute(select(mp.PackInstall).order_by(mp.PackInstall.created_at))).scalars())
    async with ctx.services.db.session() as session:  # listings belong to no business
        found = await session.execute(
            select(mp.PackListing).where(mp.PackListing.id.in_([r.listing_id for r in rows] or [uuid.UUID(int=0)]))
        )
        listings = {x.id: x for x in found.scalars()}
    return {"items": [_install_view(r, listings.get(r.listing_id)) for r in rows]}


@business_router.delete("/installs/{install_id}", status_code=204)
async def uninstall(install_id: uuid.UUID, ctx: OwnerDep) -> None:
    await mp.uninstall(ctx.services, ctx.business, install_id, Actor.user(ctx.user.id))


class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)


@business_router.post("/installs/{install_id}/rating")
async def rate(install_id: uuid.UUID, body: RateIn, ctx: OwnerDep) -> dict[str, Any]:
    await mp.rate(ctx.services, ctx.business, install_id, body.stars)
    return {"rated": body.stars}


@business_router.get("/installs/{install_id}/signals")
async def signals(install_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(
            select(mp.PartnerSignal)
            .where(mp.PartnerSignal.install_id == install_id)
            .order_by(mp.PartnerSignal.created_at.desc())
            .limit(200)
        )
    ).scalars()
    return {
        "items": [
            {
                "id": str(s.id),
                "kind": s.kind,
                "ref": s.ref,
                "status": s.status,
                "data": s.data,
                "at": s.created_at.isoformat(),
            }
            for s in rows
        ]
    }


# ---------------------------------------------------------------- signals from partners' systems (no login: signed)


@router.post("/signals/{business_id}/{install_id}")
async def signal(
    business_id: uuid.UUID,
    install_id: uuid.UUID,
    request: Request,
    services: ServicesDep,
    x_signature: str = Header(default=""),
) -> dict[str, Any]:
    body = await request.body()
    if len(body) > 64_000:
        raise ValidationFailed("A signal is at most 64 KB")
    try:
        payload = orjson.loads(body)
    except orjson.JSONDecodeError as exc:
        raise ValidationFailed("A signal is JSON") from exc
    if not isinstance(payload, dict):
        raise ValidationFailed("A signal is a JSON object")
    return await mp.signal(services, business_id, install_id, body, x_signature, payload)
