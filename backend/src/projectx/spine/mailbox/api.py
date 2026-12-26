"""Mailbox endpoints: connect by app password or by signing in, read, search, disconnect."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Literal
from urllib.parse import urlencode

import structlog
from fastapi import APIRouter, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field, SecretStr
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotConfigured, NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.services import Services
from projectx.spine.calendar import sync as oauth
from projectx.spine.identity.service import consume_email_token, issue_email_token
from projectx.spine.ledger.service import Actor
from projectx.spine.mailbox import service
from projectx.spine.mailbox.models import Mailbox, MailMessage

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["mail"])
public_router = APIRouter(include_in_schema=False)
log = structlog.get_logger("mailbox")


class ImapIn(BaseModel):
    """An address and its app password are enough for the usual providers; servers only for the others."""

    address: EmailStr
    password: SecretStr = Field(min_length=1, max_length=500)
    username: str | None = Field(default=None, max_length=254)
    imap_host: str | None = Field(default=None, max_length=253)
    imap_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_host: str | None = Field(default=None, max_length=253)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    # No encryption. Ignored unless this install allows mail servers on its own network.
    plain: bool = False


@router.get("/mailboxes")
async def mailboxes(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(Mailbox).order_by(Mailbox.created_at))).scalars()
    s = ctx.services.settings
    return {
        "items": [service.mailbox_view(b) for b in rows],
        "sign_in": {
            "google": bool(s.google_client_id and s.google_client_secret),
            "microsoft": bool(s.microsoft_client_id and s.microsoft_client_secret),
        },
    }


@router.post("/mailboxes", status_code=status.HTTP_201_CREATED)
async def connect(body: ImapIn, ctx: OwnerDep) -> dict[str, Any]:
    """Free with any provider. Both reading and sending are tried before anything is saved."""
    box = await service.connect_imap(
        ctx.session,
        ctx.services,
        ctx.business_id,
        address=str(body.address),
        password=body.password.get_secret_value(),
        servers=body.model_dump(exclude={"address", "password"}, exclude_none=True),
        user_id=ctx.user.id,
    )
    return service.mailbox_view(box)


@router.post("/mailboxes/sign-in/{provider}")
async def sign_in(provider: Literal["google", "microsoft"], ctx: OwnerDep) -> dict[str, str]:
    try:
        config = service.oauth_config(provider, ctx.services.settings)
    except NotConfigured as exc:
        name = "Google" if provider == "google" else "Microsoft"
        raise NotConfigured(f"Signing in with {name} isn't set up here yet") from exc
    verifier, challenge = oauth.pkce_pair()
    state = await issue_email_token(
        ctx.session,
        user_id=ctx.user.id,
        purpose="mailbox_oauth",
        ttl=timedelta(minutes=15),
        payload={"business_id": str(ctx.business_id), "provider": provider, "verifier": verifier},
    )
    params = {
        "client_id": config.client_id,
        "redirect_uri": _redirect(ctx.services, provider),
        "response_type": "code",
        "scope": " ".join(config.scopes),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        **dict(config.extra),
    }
    return {"url": f"{config.authorize_url}?{urlencode(params)}"}


def _redirect(services: Services, provider: str) -> str:
    return f"{services.settings.base_url}/oauth/mail/{provider}/callback"


@public_router.get("/oauth/mail/{provider}/callback")
async def signed_in(provider: str, request: Request) -> RedirectResponse:
    services: Services = request.app.state.services
    back = f"{services.settings.web_url}/settings/mail"
    code, state = request.query_params.get("code"), request.query_params.get("state")
    if request.query_params.get("error") or not code or not state or provider not in service.SCOPES:
        return RedirectResponse(f"{back}?error=denied", status_code=303)
    async with services.db.session() as session:
        try:
            row = await consume_email_token(session, state, "mailbox_oauth")
        except ValidationFailed:
            return RedirectResponse(f"{back}?error=expired", status_code=303)
        payload, user_id = row.payload, row.user_id
    if payload.get("provider") != provider or user_id is None:
        return RedirectResponse(f"{back}?error=mismatch", status_code=303)
    business_id = uuid.UUID(payload["business_id"])
    config = service.oauth_config(provider, services.settings)
    try:
        res = await services.http.post(
            config.token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": _redirect(services, provider),
                "client_id": config.client_id,
                "client_secret": config.client_secret,
                "code_verifier": payload["verifier"],
            },
        )
        if res.status_code >= 400:
            raise ValidationFailed(f"The sign-in was refused: {res.text[:200]}")
        tokens = res.json()
        granted = str(tokens.get("scope") or "").lower()
        wanted = ("gmail.readonly", "gmail.send") if provider == "google" else ("mail.read", "mail.send")
        if granted and not all(w in granted for w in wanted):  # Google lets people untick boxes
            return RedirectResponse(f"{back}?error=permission_missing", status_code=303)
        credentials = oauth.with_expiry(tokens)
        address = await _address(provider, services, credentials["access_token"])
    except Exception as exc:
        log.warning("mailbox.sign_in_failed", provider=provider, error=str(exc)[:300])
        return RedirectResponse(f"{back}?error=connect_failed", status_code=303)
    async with services.db.tenant(business_id) as session:
        await service.save(session, services, business_id, provider, address, credentials, {}, user_id)
    return RedirectResponse(f"{back}?connected={provider}", status_code=303)


async def _address(provider: str, services: Services, access_token: str) -> str:
    headers = {"Authorization": f"Bearer {access_token}"}
    if provider == "google":
        res = await services.http.get("https://gmail.googleapis.com/gmail/v1/users/me/profile", headers=headers)
        address = res.json().get("emailAddress") if res.status_code < 400 else None
    else:
        res = await services.http.get(
            "https://graph.microsoft.com/v1.0/me", params={"$select": "mail,userPrincipalName"}, headers=headers
        )
        body = res.json() if res.status_code < 400 else {}
        address = body.get("mail") or body.get("userPrincipalName")
    if not address:
        raise ValidationFailed("The account has no mailbox")
    return str(address)


async def _box(ctx: BusinessDep, mailbox_id: uuid.UUID) -> Mailbox:
    box = await ctx.session.get(Mailbox, mailbox_id)
    if box is None:
        raise NotFound("Mailbox not found")
    return box


@router.post("/mailboxes/{mailbox_id}/sync", status_code=status.HTTP_202_ACCEPTED)
async def sync_now(mailbox_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    await service._queue_sync(ctx.session, await _box(ctx, mailbox_id), f"now:{uuid.uuid4().hex[:8]}")
    return {"queued": True}


@router.delete("/mailboxes/{mailbox_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(mailbox_id: uuid.UUID, ctx: OwnerDep) -> None:
    """Forgets the password and deletes the stored copies of its mail. The mailbox itself isn't touched."""
    await service.remove(ctx.session, ctx.services, await _box(ctx, mailbox_id), actor=Actor.user(ctx.user.id))


@router.get("/mail")
async def mail(
    ctx: EditorDep, q: str | None = None, kind: str | None = None, limit: int | None = None, cursor: str | None = None
) -> dict[str, Any]:
    """Newest first, cut with a cursor. A search gives the best matches first and has no next page."""
    n = clamp_limit(limit)
    before = decode_cursor(cursor) if cursor else None
    rows = await service.search(ctx.session, q, kind=kind, limit=n + 1, before=before)
    more, rows = len(rows) > n, rows[:n]
    searching = bool(q and q.strip())
    return {
        "items": [service.mail_view(m) for m in rows],
        "next_cursor": encode_cursor(rows[-1].received_at, rows[-1].id) if more and not searching else None,
        "more_matches": more and searching,
    }


@router.get("/mail/{mail_id}")
async def one(mail_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    m = await ctx.session.get(MailMessage, mail_id)
    if m is None:
        raise NotFound("Mail not found")
    return service.mail_view(m, full=True)
