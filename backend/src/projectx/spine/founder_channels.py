"""The founder decides from their pocket (blueprint §9 Cockpit: "approvals by push or WhatsApp").

Two extra ways to reach the founder, both optional and both added by the founder themself (the free default stays the
app and email):

- WhatsApp: the person adds a phone number, we send a six-digit code to it, they type the code back. From then on a
  card that waits for them is sent to that number as a short message ending "Reply YES AB12CD or NO AB12CD". Their reply
  approves or rejects it. Only a verified number can answer, only for the card the code names, and only once.
  Things that need more than a chat reply (moving money, a professional's sign-off) are announced but must be decided in
  the app. "STOP" ends it.
- Web push: the browser's push endpoint is saved and each waiting card sends an empty "look now" push signed with the
  platform's VAPID key (nothing about the card travels through the push service); the app then fetches the card.

Rules that keep the founder's time short: at most ``founder_prompts_per_day`` prompts a day per person (the rest
wait for the morning brief), none during the person's quiet hours, and only for cards still waiting. Each prompt
is a row with a random code; it expires with the card.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import orjson
import structlog
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from sqlalchemy import LargeBinary, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel import keys
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.bench.review import with_us
from projectx.spine.bus import BusContext, on
from projectx.spine.context.proactive import get_settings, in_quiet_hours, register_deliverer
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job
from projectx.spine.policy.actions import get_action
from projectx.spine.safe_fetch import post_public
from projectx.spine.tenancy.areas import may_decide
from projectx.spine.tenancy.models import Business
from projectx.spine.tenancy.service import get_membership, role_at_least

log = structlog.get_logger("founder_channels")

KINDS = ("whatsapp", "push")
CODE_TRIES = 5
VERIFY_MINUTES = 15
WINDOW = timedelta(hours=24)
REPLY = re.compile(r"^\s*(yes|y|approve|ok|no|n|reject)\s+([a-z0-9]{6})(?:\s+(.{1,300}))?\s*$", re.I | re.S)
STOP = re.compile(r"^\s*(stop|unsubscribe|cancel)\s*$", re.I)


class FounderChannel(IdMixin, TenantMixin, TimestampMixin, Base):
    """A way to reach one person: a verified WhatsApp number or a browser's push endpoint."""

    __tablename__ = "founder_channels"

    user_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(10))  # whatsapp | push
    address: Mapped[str] = mapped_column(String(600))  # E.164 number (digits, no +) or the push endpoint URL
    label: Mapped[str] = mapped_column(String(80), default="")
    verified_at: Mapped[datetime | None]
    code_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    code_expires_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(default=0)
    last_inbound_at: Mapped[datetime | None]  # WhatsApp's 24-hour free-text window opens when they write to us
    revoked_at: Mapped[datetime | None]


class FounderPrompt(IdMixin, TimestampMixin, Base):
    """One card sent to one channel, with the code a reply must carry. Not a tenant table on purpose: an inbound
    message carries only a phone number and a code, and the code is how the right business is found."""

    __tablename__ = "founder_prompts"

    code: Mapped[str] = mapped_column(String(8), unique=True)
    for_business_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    channel_id: Mapped[uuid.UUID]
    decision_id: Mapped[uuid.UUID]
    phone_hash: Mapped[str | None] = mapped_column(String(64), index=True)  # to find a number's channels on STOP
    expires_at: Mapped[datetime]
    answered_at: Mapped[datetime | None]
    answer: Mapped[str | None] = mapped_column(String(10))


# ---------------------------------------------------------------- addresses


def normalise_phone(raw: str) -> str:
    """Digits only, 8 to 15 of them, from something like "+91 98765-43210"."""
    digits = re.sub(r"[\s().-]", "", raw.strip())
    if digits.startswith("+"):
        digits = digits[1:]
    if not digits.isdigit() or not 8 <= len(digits) <= 15:
        raise ValidationFailed("Give the number with its country code, like +91 98765 43210", extra={"field": "phone"})
    return digits


def phone_hash(services: Services, digits: str) -> str:
    key = keys.lasting(services.settings, "founder-phone").encode()
    return hmac.new(key, f"founder-phone:{digits}".encode(), hashlib.sha256).hexdigest()


def _hash_code(code: str) -> bytes:
    return hashlib.sha256(code.encode()).digest()


def view(c: FounderChannel) -> dict[str, Any]:
    tail = c.address[-4:] if c.kind == "whatsapp" else ""
    return {
        "id": str(c.id),
        "kind": c.kind,
        "label": c.label or (f"WhatsApp ending {tail}" if tail else "A browser"),
        "verified": c.verified_at is not None,
        "revoked": c.revoked_at is not None,
    }


def readiness(services: Services) -> dict[str, Any]:
    s = services.settings
    wa = bool(s.founder_whatsapp_token and s.founder_whatsapp_number_id)
    push = bool(s.vapid_private_key and s.vapid_public_key)
    return {
        "whatsapp": {"available": wa, "inbound": bool(s.founder_whatsapp_app_secret)},
        "push": {"available": push, "public_key": s.vapid_public_key if push else None},
        "free_default": "The app and email always work without either.",
    }


# ---------------------------------------------------------------- adding and removing a channel


async def start_whatsapp(
    session: AsyncSession, services: Services, business_id: uuid.UUID, user_id: uuid.UUID, phone: str
) -> FounderChannel:
    if not readiness(services)["whatsapp"]["available"]:
        raise Conflict("WhatsApp isn't set up on this platform; the app and email still work")
    digits = normalise_phone(phone)
    row = await session.scalar(
        select(FounderChannel).where(
            FounderChannel.user_id == user_id,
            FounderChannel.kind == "whatsapp",
            FounderChannel.address == digits,
            FounderChannel.revoked_at.is_(None),
        )
    )
    if row is not None and row.verified_at is not None:
        raise Conflict("This number is already connected")
    code = f"{secrets.randbelow(10**6):06d}"
    if row is None:
        row = FounderChannel(business_id=business_id, user_id=user_id, kind="whatsapp", address=digits)
        session.add(row)
    row.code_hash, row.attempts = _hash_code(code), 0
    row.code_expires_at = utcnow() + timedelta(minutes=VERIFY_MINUTES)
    await session.flush()
    await enqueue(
        session,
        "spine.founder_message",
        {"channel_id": str(row.id), "text": f"Your code is {code}. It lasts {VERIFY_MINUTES} minutes."},
        business_id=business_id,
    )
    return row


async def confirm_whatsapp(
    session: AsyncSession, channel_id: uuid.UUID, user_id: uuid.UUID, code: str
) -> FounderChannel:
    c = await session.get(FounderChannel, channel_id, with_for_update=True)
    if c is None or c.user_id != user_id or c.kind != "whatsapp" or c.revoked_at is not None:
        raise NotFound("Channel not found")
    if c.verified_at is not None:
        return c
    if c.code_hash is None or c.code_expires_at is None or c.code_expires_at < utcnow():
        raise Conflict("That code has expired; ask for a new one")
    if c.attempts >= CODE_TRIES:
        raise Conflict("Too many wrong codes; ask for a new one")
    c.attempts += 1
    if not hmac.compare_digest(c.code_hash, _hash_code(code.strip())):
        raise ValidationFailed("That isn't the code we sent", extra={"field": "code"})
    c.verified_at, c.code_hash, c.code_expires_at = utcnow(), None, None
    return c


async def add_push(
    session: AsyncSession, services: Services, business_id: uuid.UUID, user_id: uuid.UUID, endpoint: str, label: str
) -> FounderChannel:
    if not readiness(services)["push"]["available"]:
        raise Conflict("Push isn't set up on this platform; the app and email still work")
    if not endpoint.startswith("https://") or len(endpoint) > 600:
        raise ValidationFailed("A push endpoint is an https address", extra={"field": "endpoint"})
    row = await session.scalar(
        select(FounderChannel).where(
            FounderChannel.user_id == user_id, FounderChannel.kind == "push", FounderChannel.address == endpoint
        )
    )
    if row is None:
        row = FounderChannel(business_id=business_id, user_id=user_id, kind="push", address=endpoint)
        session.add(row)
    row.label, row.revoked_at, row.verified_at = label.strip()[:80], None, utcnow()  # their own browser, signed in
    await session.flush()
    return row


async def remove(session: AsyncSession, channel_id: uuid.UUID, user_id: uuid.UUID) -> None:
    c = await session.get(FounderChannel, channel_id, with_for_update=True)
    if c is None or c.user_id != user_id:
        raise NotFound("Channel not found")
    c.revoked_at = utcnow()
    c.address = c.address[-4:] if c.kind == "whatsapp" else "removed"  # keep no more of it than needed


async def mine(session: AsyncSession, user_id: uuid.UUID) -> list[FounderChannel]:
    return list(
        (
            await session.execute(
                select(FounderChannel)
                .where(FounderChannel.user_id == user_id, FounderChannel.revoked_at.is_(None))
                .order_by(FounderChannel.created_at)
            )
        ).scalars()
    )


# ---------------------------------------------------------------- sending


async def _wa_send(services: Services, channel: FounderChannel, text: str) -> bool:
    """Free text inside the 24-hour window, the approved template outside it. False when it can't be sent."""
    s = services.settings
    if not (s.founder_whatsapp_token and s.founder_whatsapp_number_id):
        return False
    in_window = channel.last_inbound_at is not None and utcnow() - channel.last_inbound_at < WINDOW
    body: dict[str, Any] = {"messaging_product": "whatsapp", "to": channel.address}
    if in_window:
        body |= {"type": "text", "text": {"body": text[:4000]}}
    elif s.founder_whatsapp_template:
        body |= {
            "type": "template",
            "template": {
                "name": s.founder_whatsapp_template,
                "language": {"code": "en"},
                "components": [
                    {"type": "body", "parameters": [{"type": "text", "text": text[:1000].replace("\n", " ")}]}
                ],
            },
        }
    else:
        return False
    response = await services.http.post(
        f"https://graph.facebook.com/{s.whatsapp_graph_version}/{s.founder_whatsapp_number_id}/messages",
        json=body,
        headers={"Authorization": f"Bearer {s.founder_whatsapp_token.get_secret_value()}"},
    )
    if response.status_code >= 400:
        log.warning("founder_whatsapp.rejected", status=response.status_code)
        return False
    return True


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def vapid_headers(services: Services, endpoint: str, now: datetime | None = None) -> dict[str, str]:
    """The Authorization header for an empty push: an ES256 token naming the push service, valid 12 hours."""
    s = services.settings
    assert s.vapid_private_key is not None
    assert s.vapid_public_key is not None
    parts = endpoint.split("/", 3)
    audience = f"{parts[0]}//{parts[2]}"
    exp = int(((now or datetime.now(UTC)) + timedelta(hours=12)).timestamp())
    head = _b64(orjson.dumps({"typ": "JWT", "alg": "ES256"}))
    claims = _b64(orjson.dumps({"aud": audience, "exp": exp, "sub": s.vapid_subject}))
    key = serialization.load_pem_private_key(s.vapid_private_key.get_secret_value().encode(), password=None)
    assert isinstance(key, ec.EllipticCurvePrivateKey)
    r, sig_s = decode_dss_signature(key.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    signature = _b64(r.to_bytes(32, "big") + sig_s.to_bytes(32, "big"))
    return {
        "Authorization": f"vapid t={head}.{claims}.{signature}, k={s.vapid_public_key}",
        "TTL": "3600",
        "Urgency": "high",
        "Content-Length": "0",
    }


async def _push_send(services: Services, channel: FounderChannel) -> bool | None:
    """True sent, False failed, None when the browser says the subscription is gone."""
    if not readiness(services)["push"]["available"]:
        return False
    try:
        status = await post_public(channel.address, headers=vapid_headers(services, channel.address))
    except Exception:
        return False
    if status in (404, 410):
        return None
    return 200 <= status < 300


async def send_to(services: Services, channel: FounderChannel, text: str) -> bool | None:
    return await (_wa_send(services, channel, text) if channel.kind == "whatsapp" else _push_send(services, channel))


@job("spine.founder_message", max_attempts=3, timeout_s=30)
async def send_message(ctx: JobContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:  # type: ignore[arg-type]
        c = await session.get(FounderChannel, uuid.UUID(ctx.payload["channel_id"]))
        if c is None or c.revoked_at is not None:
            return {"skipped": "channel gone"}
    sent = await send_to(ctx.services, c, str(ctx.payload["text"]))
    return {"sent": bool(sent)}


# ---------------------------------------------------------------- prompting about a waiting card


def can_answer_in_chat(d: Decision) -> bool:
    """A chat reply is enough for ordinary cards; money and professional sign-offs wait for the app."""
    action = get_action(d.action_type)
    if action is not None and action.moves_money:
        return False
    return not (d.payload or {}).get("sign_off_required") and d.kind in ("approval", "choice", "manual_task")


async def _new_code(session: AsyncSession) -> str:
    for _ in range(8):
        code = secrets.token_hex(3).upper()
        if await session.scalar(select(FounderPrompt.id).where(FounderPrompt.code == code)) is None:
            return code
    raise Conflict("Could not make a code")


def card_text(d: Decision, code: str | None) -> str:
    lines = [f"A decision is waiting: {d.title}"]
    if d.summary:
        lines.append(d.summary[:300])
    if d.if_no:
        lines.append(f"If no: {d.if_no[:160]}")
    lines.append(f"Reply YES {code} or NO {code}." if code else "Open the app to decide this one.")
    return "\n".join(lines)


@on("spine.action.proposed", "spine.founder_prompt", when=lambda d: bool(d.get("decision_id")))
async def on_proposed(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        d = await session.get(Decision, uuid.UUID(ctx.data["decision_id"]))
        if d is None or d.status != "pending":
            return {"skipped": "not waiting"}
        if await session.scalar(select(Decision.id).where(Decision.id == d.id, with_us())) is not None:
            return {"skipped": "the Project X team has it"}
        has = await session.scalar(
            select(func.count())
            .select_from(FounderChannel)
            .where(FounderChannel.verified_at.is_not(None), FounderChannel.revoked_at.is_(None))
        )
        if not has:
            return {"skipped": "no phone channels"}
        await enqueue(
            session,
            "spine.founder_prompt",
            {"decision_id": str(d.id)},
            business_id=ctx.business_id,
            idempotency_key=f"founder_prompt:{d.id}",
        )
    return {"queued": True}


@job("spine.founder_prompt", max_attempts=3, timeout_s=60)
async def prompt_job(ctx: JobContext) -> dict[str, Any] | None:
    assert ctx.business_id is not None
    sent = 0
    now = utcnow()
    async with ctx.services.db.tenant(ctx.business_id) as session:
        d = await session.get(Decision, uuid.UUID(ctx.payload["decision_id"]))
        business = await session.get(Business, ctx.business_id)
        if d is None or business is None or d.status != "pending":
            return {"skipped": "not waiting"}
        chat_ok = can_answer_in_chat(d)
        channels = list(
            (
                await session.execute(
                    select(FounderChannel).where(
                        FounderChannel.verified_at.is_not(None), FounderChannel.revoked_at.is_(None)
                    )
                )
            ).scalars()
        )
        todo: list[tuple[FounderChannel, str, str | None]] = []
        tz = ZoneInfo(business.timezone)
        for c in channels:
            member = await get_membership(session, c.user_id, ctx.business_id)
            if member is None or not role_at_least(member.role, "editor"):
                continue
            if not may_decide(member.areas, d.action_type, member.role):
                continue
            if await session.scalar(
                select(FounderPrompt.id).where(FounderPrompt.decision_id == d.id, FounderPrompt.channel_id == c.id)
            ):
                continue
            prefs = await get_settings(session, ctx.business_id, c.user_id)
            if in_quiet_hours(prefs, now.astimezone(tz)):
                continue
            today = await session.scalar(
                select(func.count())
                .select_from(FounderPrompt)
                .where(FounderPrompt.user_id == c.user_id, FounderPrompt.created_at >= now - timedelta(hours=24))
            )
            if int(today or 0) >= ctx.services.settings.founder_prompts_per_day:
                continue
            code = await _new_code(session) if (chat_ok and c.kind == "whatsapp") else None
            if c.kind == "whatsapp" and code:
                session.add(
                    FounderPrompt(
                        code=code,
                        for_business_id=ctx.business_id,
                        user_id=c.user_id,
                        channel_id=c.id,
                        decision_id=d.id,
                        phone_hash=phone_hash(ctx.services, c.address),
                        expires_at=d.expires_at or now + timedelta(days=7),
                    )
                )
            elif c.kind == "push":
                session.add(
                    FounderPrompt(
                        code=await _new_code(session),
                        for_business_id=ctx.business_id,
                        user_id=c.user_id,
                        channel_id=c.id,
                        decision_id=d.id,
                        expires_at=d.expires_at or now + timedelta(days=7),
                        answered_at=now,
                        answer="notified",
                    )
                )
            todo.append((c, card_text(d, code), code))
    dead: list[uuid.UUID] = []
    for c, text, _ in todo:
        result = await send_to(ctx.services, c, text)
        if result is None:
            dead.append(c.id)
        elif result:
            sent += 1
    if dead:
        async with ctx.services.db.tenant(ctx.business_id) as session:
            for cid in dead:
                row = await session.get(FounderChannel, cid)
                if row is not None:
                    row.revoked_at = utcnow()
    return {"sent": sent, "channels": len(todo)}


# ---------------------------------------------------------------- inbound WhatsApp


async def _reply(services: Services, digits: str, text: str) -> None:
    probe = FounderChannel(
        business_id=uuid.UUID(int=0),
        user_id=uuid.UUID(int=0),
        kind="whatsapp",
        address=digits,
        last_inbound_at=utcnow(),
    )
    try:
        await _wa_send(services, probe, text)  # they just wrote to us, so the window is open
    except Exception:
        log.exception("founder_whatsapp.reply_failed")


async def handle_whatsapp(services: Services, sender: str, text: str) -> str:
    """Act on one inbound message from ``sender`` (digits). Returns what happened, for logs and tests."""
    digits = normalise_phone(sender)
    if STOP.match(text):
        return await _stop(services, digits)
    m = REPLY.match(text)
    if m is None:
        await _reply(services, digits, "Reply YES or NO followed by the code in the message, or STOP to turn this off.")
        return "unrecognised"
    word, code, rest = m.group(1).lower(), m.group(2).upper(), (m.group(3) or "").strip()
    approve = word in ("yes", "y", "approve", "ok")
    async with services.db.session() as session:
        prompt = await session.scalar(select(FounderPrompt).where(FounderPrompt.code == code).with_for_update())
        if prompt is None or prompt.phone_hash != phone_hash(services, digits):
            await _reply(services, digits, "That code isn't valid for this number.")
            return "unknown_code"
        if prompt.answered_at is not None or prompt.expires_at < utcnow():
            await _reply(services, digits, "That one is already decided or has expired.")
            return "closed"
        pid, bid, uid, cid, did = (
            prompt.id,
            prompt.for_business_id,
            prompt.user_id,
            prompt.channel_id,
            prompt.decision_id,
        )
    answer = "approved" if approve else "rejected"
    async with services.db.tenant(bid) as session:
        channel = await session.get(FounderChannel, cid, with_for_update=True)
        member = await get_membership(session, uid, bid)
        d = await session.get(Decision, did)
        if (
            channel is None
            or channel.revoked_at is not None
            or channel.verified_at is None
            or channel.address != digits
            or member is None
            or d is None
            or not may_decide(member.areas, d.action_type, member.role)
            or not role_at_least(member.role, "editor")
            or d is None
        ):
            await _reply(services, digits, "That code isn't valid for this number.")
            return "not_allowed"
        channel.last_inbound_at = utcnow()
        if not can_answer_in_chat(d):
            await _reply(services, digits, "This one needs you in the app.")
            return "needs_app"
        try:
            if approve:
                await decisions.approve(session, bid, did, uid, note="Approved by WhatsApp")
            else:
                await decisions.reject(
                    session, bid, did, uid, reason_code="other", note=(rest or "Declined by WhatsApp")[:300]
                )
        except (Conflict, ValidationFailed) as exc:
            msg = str(getattr(exc, "detail", None) or exc)
            await _reply(services, digits, f"Couldn't do that: {msg[:200]}")
            return "refused"
        title = d.title
    async with services.db.session() as session:
        row = await session.get(FounderPrompt, pid, with_for_update=True)
        if row is not None:
            row.answered_at, row.answer = utcnow(), answer
    await _reply(services, digits, f"{'Approved' if approve else 'Declined'}: {title[:120]}")
    return answer


async def _stop(services: Services, digits: str) -> str:
    async with services.db.session() as session:
        rows = (
            await session.execute(
                select(FounderPrompt.for_business_id, FounderPrompt.channel_id)
                .where(FounderPrompt.phone_hash == phone_hash(services, digits))
                .distinct()
            )
        ).all()
    for bid, cid in rows:
        async with services.db.tenant(bid) as session:
            c = await session.get(FounderChannel, cid)
            if c is not None and c.revoked_at is None:
                c.revoked_at = utcnow()
    await _reply(services, digits, "Stopped. You won't get decisions here any more.")
    return "stopped"


def signature_ok(services: Services, raw: bytes, header: str | None) -> bool:
    secret = services.settings.founder_whatsapp_app_secret
    if secret is None or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.get_secret_value().encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def messages_in(payload: dict[str, Any]) -> list[tuple[str, str]]:
    """(sender, text) for every plain text message in a Meta webhook body."""
    out: list[tuple[str, str]] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                if msg.get("type") == "text" and msg.get("from"):
                    out.append((str(msg["from"]), str(msg.get("text", {}).get("body", ""))))
    return out


# ---------------------------------------------------------------- the assistant's brief on these channels


def _deliverer(kind: str) -> Any:
    async def deliver(services: Services, business_id: uuid.UUID, user_id: uuid.UUID, title: str, body: str) -> None:
        async with services.db.tenant(business_id) as session:
            rows = [c for c in await mine(session, user_id) if c.kind == kind and c.verified_at is not None]
        for c in rows:
            await send_to(services, c, f"{title}\n{body}"[:1000])

    return deliver


register_deliverer("whatsapp", _deliverer("whatsapp"))
register_deliverer("push", _deliverer("push"))
