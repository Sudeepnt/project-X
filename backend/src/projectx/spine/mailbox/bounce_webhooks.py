"""Bounce reports that the platform's mail provider sends only by webhook (Resend, Postmark, SendGrid, Mailgun).

`platform_bounces.py` reads delivery reports that come back by mail. These providers keep the reports and post them to
a webhook instead: `POST /webhooks/mail/{provider}`, switched on by setting that provider's secret. Each request is
checked the way the provider's own library checks it, and only addresses that can't take mail at all count (a full
mailbox or a refusal for now doesn't). As with reports by mail, a report counts only for an address the platform sent
mail to: the business is the one whose mail the report names (by Message-ID), else the one that last mailed that
address in the week before the report.

Formats are taken from each provider's own library (December 2026): `resend` 6.48 (Standard Webhooks, as its
`webhooks.verify` does), `postmark` 5.1 (`BounceWebhook`, `BounceType`, the webhook's `HttpAuth`),
`@sendgrid/eventwebhook` 8.0 (ECDSA over timestamp and body; its test vectors are in the tests) and Mailgun's Python
library 1.11 (HMAC-SHA256 of timestamp and token, 15 minutes at most).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import orjson
import structlog
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.modules.gtm.crm.webhooks import verify_standard_webhook
from projectx.services import Services
from projectx.spine.mailbox.bounces import mark_bounced
from projectx.spine.mailbox.platform_bounces import PlatformMail, address_hash

log = structlog.get_logger(__name__)
public_router = APIRouter(include_in_schema=False)

MAX_BODY = 5 * 1024 * 1024  # Mailgun's library refuses more
MAILGUN_MAX_AGE_S = 900  # as Mailgun's library
LOOK_BACK = timedelta(days=7)  # a report names a mail sent at most this long before it
CLOCK_SKEW = timedelta(minutes=10)
POSTMARK_DEAD = ("HardBounce", "BadEmailAddress")  # Postmark's BounceType values for an address that doesn't exist


@dataclass(frozen=True)
class Dead:
    """One address a report says can't take mail, when, and the Message-IDs it names."""

    address: str
    at: datetime
    message_ids: tuple[str, ...] = ()


# ---------------------------------------------------------------- checking the request


def _secret(value: Any) -> str | None:
    return value.get_secret_value() if value is not None else None


def check_resend(payload: bytes, headers: dict[str, str], secret: str) -> bool:
    """Standard Webhooks; Resend names the headers `svix-*`, the standard `webhook-*`: either is taken."""
    named = {
        f"webhook-{part}": headers.get(f"webhook-{part}") or headers.get(f"svix-{part}") or ""
        for part in ("id", "timestamp", "signature")
    }
    try:
        return verify_standard_webhook(payload, named, secret)
    except (binascii.Error, ValueError):
        return False  # a secret that isn't base64


def check_postmark(headers: dict[str, str], password: str) -> bool:
    """Postmark signs nothing: the webhook is given a user name and password (`HttpAuth`), sent as basic auth."""
    scheme, _, value = headers.get("authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        _user, _, given = base64.b64decode(value, validate=True).decode().partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    return hmac.compare_digest(given.encode(), password.encode())


def check_sendgrid(payload: bytes, headers: dict[str, str], public_key: str) -> bool:
    """ECDSA (P-256, SHA-256) over the timestamp header followed by the body, as `@sendgrid/eventwebhook`."""
    signature = headers.get("x-twilio-email-event-webhook-signature", "")
    timestamp = headers.get("x-twilio-email-event-webhook-timestamp", "")
    if not signature or not timestamp:
        return False
    pem = public_key.strip()
    if not pem.startswith("-----BEGIN"):  # SendGrid shows the key as bare base64
        pem = f"-----BEGIN PUBLIC KEY-----\n{pem}\n-----END PUBLIC KEY-----\n"
    try:
        key = load_pem_public_key(pem.encode())
        if not isinstance(key, ec.EllipticCurvePublicKey):
            return False
        key.verify(base64.b64decode(signature), timestamp.encode() + payload, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, binascii.Error):
        return False
    return True


def check_mailgun(event: dict[str, Any], signing_key: str, now: float | None = None) -> bool:
    """HMAC-SHA256 of timestamp and token with the webhook signing key, no older than 15 minutes."""
    sig = event.get("signature")
    if not isinstance(sig, dict):
        return False
    token, stamp, given = sig.get("token"), sig.get("timestamp"), sig.get("signature")
    if not isinstance(token, str) or not isinstance(given, str) or isinstance(stamp, bool):
        return False
    if not isinstance(stamp, (str, int)) or not str(stamp).strip().isdigit():
        return False
    if abs((now or time.time()) - int(stamp)) > MAILGUN_MAX_AGE_S:
        return False
    expected = hmac.new(signing_key.encode(), f"{str(stamp).strip()}{token}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, given)


# ---------------------------------------------------------------- reading the report


def _when(value: Any) -> datetime:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(value, UTC)
    if isinstance(value, str):
        text = re.sub(r"(\.\d{6})\d+", r"\1", value.strip())  # .NET gives seven decimals (Postmark)
        try:
            at = datetime.fromisoformat(text)
        except ValueError:
            return utcnow()
        return at if at.tzinfo else at.replace(tzinfo=UTC)
    return utcnow()


def _ids(*values: Any) -> tuple[str, ...]:
    return tuple(str(v).strip() for v in values if isinstance(v, str) and v.strip())


def from_resend(event: Any) -> list[Dead]:
    if not isinstance(event, dict) or event.get("type") != "email.bounced":
        return []
    data = event.get("data") or {}
    if str((data.get("bounce") or {}).get("type", "")).lower() != "permanent":
        return []
    at = _when(data.get("created_at") or event.get("created_at"))
    return [Dead(str(to), at, _ids(data.get("message_id"))) for to in data.get("to") or [] if to]


def from_postmark(event: Any) -> list[Dead]:
    if not isinstance(event, dict) or event.get("RecordType") != "Bounce" or event.get("Type") not in POSTMARK_DEAD:
        return []
    return [Dead(str(event["Email"]), _when(event.get("BouncedAt")))] if event.get("Email") else []


def from_sendgrid(events: Any) -> list[Dead]:
    out = []
    for e in events if isinstance(events, list) else []:
        if not isinstance(e, dict) or not e.get("email"):
            continue
        bounced = e.get("event") == "bounce" and e.get("type", "bounce") == "bounce"  # "blocked" is for now
        dropped = e.get("event") == "dropped" and e.get("reason") == "Bounced Address"
        if bounced or dropped:
            out.append(Dead(str(e["email"]), _when(e.get("timestamp")), _ids(e.get("smtp-id"))))
    return out


def from_mailgun(event: Any) -> list[Dead]:
    data = event.get("event-data") if isinstance(event, dict) else None
    if not isinstance(data, dict) or data.get("event") != "failed" or data.get("severity") != "permanent":
        return []
    if not data.get("recipient"):
        return []
    headers = (data.get("message") or {}).get("headers") or {}
    return [Dead(str(data["recipient"]), _when(data.get("timestamp")), _ids(headers.get("message-id")))]


# ---------------------------------------------------------------- whose mail it was


def _both_forms(message_ids: tuple[str, ...]) -> list[str]:
    """We keep Message-IDs as sent (`<…>`); some providers give them without the brackets."""
    out = []
    for m in message_ids:
        bare = m.strip("<>")
        out += [f"<{bare}>", bare]
    return out


async def whose(services: Services, dead: Dead) -> uuid.UUID | None:
    hashed = address_hash(services, dead.address)
    async with services.db.session() as session:
        if dead.message_ids:
            named = await session.scalar(
                select(PlatformMail.business_id).where(
                    PlatformMail.message_id.in_(_both_forms(dead.message_ids)), PlatformMail.to_hash == hashed
                )
            )
            if named is not None:
                return named
        latest: uuid.UUID | None = await session.scalar(
            select(PlatformMail.business_id)
            .where(
                PlatformMail.to_hash == hashed,
                PlatformMail.sent_at <= dead.at + CLOCK_SKEW,
                PlatformMail.sent_at >= dead.at - LOOK_BACK,
            )
            .order_by(PlatformMail.sent_at.desc())
            .limit(1)
        )
    return latest


async def take(services: Services, reports: list[Dead]) -> int:
    """Mark each dead address for the business whose mail it was; returns how many contacts were marked."""
    marked = 0
    for dead in reports:
        business_id = await whose(services, dead)
        if business_id is None:
            continue
        async with services.db.tenant(business_id) as session:
            marked += len(await mark_bounced(session, business_id, [dead.address]))
    return marked


# ---------------------------------------------------------------- the webhook


@public_router.post("/webhooks/mail/{provider}")
async def bounce_webhook(provider: str, request: Request) -> JSONResponse:
    services: Services = request.app.state.services
    s = services.settings
    secret = {
        "resend": _secret(s.resend_webhook_secret),
        "postmark": _secret(s.postmark_webhook_password),
        "sendgrid": s.sendgrid_webhook_public_key,
        "mailgun": _secret(s.mailgun_webhook_signing_key),
    }.get(provider)
    if not secret:
        return JSONResponse({"error": "not configured"}, status_code=404)
    payload = await request.body()
    if len(payload) > MAX_BODY:
        return JSONResponse({"error": "too large"}, status_code=413)
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        event = orjson.loads(payload)
    except orjson.JSONDecodeError:
        event = None
    signed = {
        "resend": lambda: check_resend(payload, headers, secret),
        "postmark": lambda: check_postmark(headers, secret),
        "sendgrid": lambda: check_sendgrid(payload, headers, secret),
        "mailgun": lambda: check_mailgun(event, secret) if isinstance(event, dict) else False,
    }[provider]()
    if not signed:
        return JSONResponse({"error": "bad signature"}, status_code=401)
    if event is None:
        return JSONResponse({"error": "bad payload"}, status_code=400)
    reports = {"resend": from_resend, "postmark": from_postmark, "sendgrid": from_sendgrid, "mailgun": from_mailgun}[
        provider
    ](event)
    marked = await take(services, reports)
    log.info("mail.bounce_webhook", provider=provider, reports=len(reports), marked=marked)
    return JSONResponse({"ok": True, "reports": len(reports), "marked": marked})
