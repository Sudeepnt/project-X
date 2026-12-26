"""Clause library, contract versions and redlines, e-signature, IP register and policy documents."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.modules.legal import drafting as d
from projectx.modules.legal.service import TEMPLATE_NOTE
from projectx.spine.decisions import service as decisions
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/legal", tags=["legal"])
public_router = APIRouter(prefix="/api/v1/public", tags=["public"])


class ClauseIn(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_.-]{2,60}$")
    title: str = Field(min_length=2, max_length=200)
    preferred: str = Field(min_length=10, max_length=20_000)
    acceptable: list[str] = Field(default_factory=list, max_length=10)
    must_have: bool = True


@router.put("/clauses/{key}")
async def put_clause(key: str, body: ClauseIn, ctx: EditorDep) -> dict[str, Any]:
    if body.key != key:  # the short name is how contracts point at the clause, so it never changes
        raise ValidationFailed("A clause keeps the short name it was made with")
    c = await ctx.session.scalar(select(d.Clause).where(d.Clause.key == key))
    if c is None:
        c = d.Clause(business_id=ctx.business_id, **body.model_dump())
        ctx.session.add(c)
    else:
        for k, v in body.model_dump().items():
            setattr(c, k, v)
    await ctx.session.flush()
    return {"key": c.key}


@router.get("/clauses")
async def clauses(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(d.Clause).order_by(d.Clause.key))).scalars()
    return {
        "items": [
            {
                "key": c.key,
                "title": c.title,
                "preferred": c.preferred,
                "acceptable": c.acceptable,
                "must_have": c.must_have,
            }
            for c in rows
        ]
    }


class RenderIn(BaseModel):
    text: str = Field(min_length=1, max_length=100_000)


@router.post("/clauses/expand")
async def expand(body: RenderIn, ctx: BusinessDep) -> dict[str, Any]:
    return {"text": await d.expand_clauses(ctx.session, body.text)}


class VersionIn(BaseModel):
    body: str = Field(min_length=1, max_length=200_000)
    author: str = Field(default="them", pattern="^(us|them)$")


def _version(v: d.ContractVersion) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "version": v.version,
        "author": v.author,
        "status": v.status,
        "diff": v.diff,
        "review": v.review,
        "body": v.body,
        "created_at": v.created_at.isoformat() if v.created_at else None,
    }


@router.post("/contracts/{contract_id}/versions", status_code=201)
async def add_version(contract_id: uuid.UUID, body: VersionIn, ctx: EditorDep) -> dict[str, Any]:
    text = await d.expand_clauses(ctx.session, body.body)
    return _version(await d.add_version(ctx.session, ctx.business, contract_id, body=text, author=body.author))


@router.get("/contracts/{contract_id}/versions")
async def versions(contract_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(
        select(d.ContractVersion)
        .where(d.ContractVersion.contract_id == contract_id)
        .order_by(d.ContractVersion.version)
    )
    return {"items": [_version(v) for v in rows.scalars()]}


@router.post("/versions/{version_id}/accept")
async def accept(version_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    return _version(await d.accept_version(ctx.session, ctx.business, version_id))


class SignerIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr


class SignIn(BaseModel):
    signers: list[SignerIn] = Field(min_length=1, max_length=10)


@router.post("/contracts/{contract_id}/signatures", status_code=201)
async def signatures(contract_id: uuid.UUID, body: SignIn, ctx: EditorDep) -> dict[str, Any]:
    req = await d.request_signatures(
        ctx.session, ctx.business, contract_id, [(s.name, str(s.email)) for s in body.signers]
    )
    return {"id": str(req.id), "sha256": req.document_sha256, "decision_id": str(req.decision_id)}


@router.get("/contracts/{contract_id}/signatures")
async def trail(contract_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return {"items": await d.audit_trail(ctx.session, contract_id)}


@public_router.get("/sign/{token}")
async def page(token: str, request: Request) -> dict[str, Any]:
    return await d.signing_page(request.app.state.services, token)


class SignatureIn(BaseModel):
    typed_name: str = Field(min_length=1, max_length=200)
    agree: bool
    sha256: str = Field(min_length=64, max_length=64)


@public_router.post("/sign/{token}")
async def do_sign(token: str, body: SignatureIn, request: Request) -> dict[str, Any]:
    ip = request.client.host if request.client else None
    return await d.sign(
        request.app.state.services, token, typed_name=body.typed_name, agree=body.agree, sha=body.sha256, ip=ip
    )


class IpIn(BaseModel):
    kind: str = Field(pattern="^(trademark|patent|design|copyright|domain)$")
    name: str = Field(min_length=1, max_length=200)
    number: str = Field(default="", max_length=100)
    jurisdiction: str = Field(default="", max_length=60)
    classes: list[int | str] = Field(default_factory=list, max_length=45)
    status: str = Field(default="registered", pattern="^(filed|registered)$")
    renewal_due: date | None = None


@router.post("/ip", status_code=201)
async def add_ip(body: IpIn, ctx: EditorDep) -> dict[str, Any]:
    a = d.IpAsset(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(a)
    await ctx.session.flush()
    return {"id": str(a.id)}


async def _ip(ctx: BusinessDep, ip_id: uuid.UUID) -> d.IpAsset:
    a = await ctx.session.get(d.IpAsset, ip_id, with_for_update=True)
    if a is None:
        raise NotFound("That isn't on your list any more")
    return a


async def _drop_renewal(ctx: BusinessDep, a: d.IpAsset, reason: str) -> None:
    """The task to renew it goes when its date changed or it left the list; the daily look makes a new one in time."""
    if a.renewal_decision_id:
        await decisions.cancel(ctx.session, ctx.business_id, a.renewal_decision_id, reason=reason)
        a.renewal_decision_id = None


@router.patch("/ip/{ip_id}")
async def edit_ip(ip_id: uuid.UUID, body: IpIn, ctx: EditorDep) -> dict[str, Any]:
    a = await _ip(ctx, ip_id)
    if body.renewal_due != a.renewal_due:
        await _drop_renewal(ctx, a, "Its renewal date was changed.")
    for key, value in body.model_dump().items():
        setattr(a, key, value)
    return {"id": str(a.id)}


@router.delete("/ip/{ip_id}", status_code=204)
async def remove_ip(ip_id: uuid.UUID, ctx: EditorDep) -> None:
    a = await _ip(ctx, ip_id)
    await _drop_renewal(ctx, a, "It was taken off the list.")
    await ctx.session.delete(a)


@router.get("/ip")
async def ip(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(d.IpAsset).order_by(d.IpAsset.renewal_due))).scalars()
    return {
        "items": [
            {
                "id": str(a.id),
                "kind": a.kind,
                "name": a.name,
                "number": a.number,
                "jurisdiction": a.jurisdiction,
                "classes": a.classes,
                "status": a.status,
                "renewal_due": a.renewal_due.isoformat() if a.renewal_due else None,
                "renewal_decision_id": str(a.renewal_decision_id) if a.renewal_decision_id else None,
            }
            for a in rows
        ]
    }


class PolicyIn(BaseModel):
    body: str | None = Field(default=None, max_length=100_000)
    # The address the written policy tells people to write to. Kept for the next time one is written.
    contact_email: EmailStr | None = None


class PolicyDraftIn(BaseModel):
    contact_email: EmailStr | None = None


def _policy_url(ctx: BusinessDep, kind: str) -> str:
    """The page a customer can read (the web app shows the published text there)."""
    return f"{ctx.services.settings.web_url}/policies/{ctx.business.slug}/{kind}"


@router.post("/policies/{kind}", status_code=201)
async def publish(kind: str, body: PolicyIn, ctx: OwnerDep) -> dict[str, Any]:
    if kind not in d.POLICY_KINDS:
        raise ValidationFailed("Policies are privacy, terms or cookies")
    if body.contact_email:
        business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
        assert business is not None
        settings = business.settings or {}
        business.settings = {
            **settings,
            "legal": {**(settings.get("legal") or {}), "privacy_email": str(body.contact_email)},
        }
    doc = await d.publish_policy(ctx.services, ctx.session, ctx.business, kind, body.body)
    return {"kind": doc.kind, "version": doc.version, "body": doc.body, "url": _policy_url(ctx, kind)}


@router.post("/policies/{kind}/draft")
async def draft(kind: str, body: PolicyDraftIn, ctx: BusinessDep) -> dict[str, Any]:
    """The policy written from the business's own facts, to read and change before publishing. Nothing is saved."""
    if kind not in d.POLICY_KINDS:
        raise ValidationFailed("Policies are privacy, terms or cookies")
    contact = str(body.contact_email) if body.contact_email else None
    text = await d.draft_policy(ctx.services, ctx.session, ctx.business, kind, contact)
    return {"kind": kind, "body": text, "note": TEMPLATE_NOTE}


@router.get("/policies")
async def policies(ctx: BusinessDep) -> dict[str, Any]:
    """Each kind of policy with what is public now (nothing yet: `version` is null)."""
    latest: dict[str, d.PolicyDoc] = {}
    for doc in (await ctx.session.execute(select(d.PolicyDoc).order_by(d.PolicyDoc.version))).scalars():
        latest[doc.kind] = doc
    items = []
    for kind in d.POLICY_KINDS:
        found = latest.get(kind)
        items.append(
            {
                "kind": kind,
                "version": found.version if found else None,
                "published_at": found.published_at.isoformat() if found and found.published_at else None,
                "body": found.body if found else None,
                "url": _policy_url(ctx, kind),
            }
        )
    return {"items": items, "note": TEMPLATE_NOTE, "contact_email": d.policy_contact(ctx.business)}


@router.get("/processors")
async def processors(ctx: BusinessDep) -> dict[str, Any]:
    return {"items": await d.processors(ctx.services, ctx.session, ctx.business_id)}


@public_router.get("/policies/{slug}/{kind}")
async def public_policy(slug: str, kind: str, request: Request) -> dict[str, Any]:
    if kind not in d.POLICY_KINDS:
        raise NotFound("Not found")
    return await d.public_policy(request.app.state.services, slug, kind)
