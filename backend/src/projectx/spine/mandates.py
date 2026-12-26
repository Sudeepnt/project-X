"""Signed permissions for agents, in the shape of AP2 (blueprint §9 standards, glossary "AP2, mandate").

"A mandate is the signed permission that limits what an agent may spend." Each business gets its own Ed25519
signing key: the private half lives in the vault, the public half is published (JWKS) so anyone can check a
signature without asking us.

- Intent mandate: what the business's agent may do without a person in the loop of the conversation: topics, a
  price range, the longest job, an expiry. The founder signs it; the agent shows it to other agents so they know
  its limits (an agent can't bind the business beyond them).
- Cart mandate: the exact payment a person approved: action, payee, amount, currency, who approved and when.
  Signed when an approved money-moving action runs, and handed to the executor to give the payee or processor.

Tokens are compact JWS (EdDSA). Anyone can verify one at the public endpoint; a revoked mandate stops verifying.
"""

from __future__ import annotations

import base64
import uuid
from datetime import datetime, timedelta
from typing import Any

import orjson
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
from sqlalchemy import DateTime, ForeignKey, Index, String, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append

TYP = "ap2-mandate+jwt"
KINDS = ("intent", "cart")


class AgentKey(IdMixin, TimestampMixin, Base):
    """A business's public signing key, published so others can verify its mandates. Holds no secrets."""

    __tablename__ = "agent_keys"
    __table_args__ = (Index("ix_agent_keys_business", "business_id", "revoked_at"),)

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    public_key: Mapped[str] = mapped_column(String(100))  # base64url, raw 32 bytes
    secret_id: Mapped[uuid.UUID]  # the private half, in the vault
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SignedMandate(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "signed_mandates"
    __table_args__ = (Index("ix_signed_mandates_decision", "business_id", "decision_id"),)

    kind: Mapped[str] = mapped_column(String(10))
    claims: Mapped[dict[str, Any]] = mapped_column(default=dict)
    token: Mapped[str] = mapped_column(String(4000))
    decision_id: Mapped[uuid.UUID | None]
    signed_by: Mapped[uuid.UUID | None]  # the person whose yes it carries
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MandateSigned(EventData):
    mandate_id: str
    kind: str
    decision_id: str | None = None


register_event("spine.mandate.signed", "A signed permission for the business's agent was issued", MandateSigned)
register_event("spine.mandate.revoked", "A signed permission for the business's agent was withdrawn", MandateSigned)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


async def _key(services: Services, session: AsyncSession, business_id: uuid.UUID) -> tuple[AgentKey, Ed25519PrivateKey]:
    # One signer at a time per business, so two payments running together don't both create the first key.
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"agent-key:{business_id}"})
    key = await session.scalar(
        select(AgentKey)
        .where(AgentKey.business_id == business_id, AgentKey.revoked_at.is_(None))
        .order_by(AgentKey.created_at.desc())
        .limit(1)
    )
    if key is None:
        private = Ed25519PrivateKey.generate()
        raw = private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        secret_id = await services.vault.put(
            session, business_id, kind="agent_signing_key", label="agent signing key", secret={"ed25519": _b64(raw)}
        )
        public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        key = AgentKey(business_id=business_id, public_key=_b64(public), secret_id=secret_id)
        session.add(key)
        await session.flush()
        return key, private
    secret = await services.vault.borrow(
        session, business_id, key.secret_id, purpose="sign a mandate", actor="spine.mandates"
    )
    return key, Ed25519PrivateKey.from_private_bytes(_unb64(secret["ed25519"]))


async def sign(
    services: Services,
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    kind: str,
    body: dict[str, Any],
    ttl: timedelta,
    signed_by: uuid.UUID | None,
    decision_id: uuid.UUID | None = None,
) -> SignedMandate:
    if kind not in KINDS:
        raise ValueError(kind)
    key, private = await _key(services, session, business_id)
    now = utcnow()
    mandate_id = uuid.uuid4()
    claims = {
        "iss": f"{services.settings.base_url}/a2a/business/{business_id}",
        "jti": str(mandate_id),
        "kind": kind,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
        **body,
    }
    header = {"alg": "EdDSA", "typ": TYP, "kid": str(key.id)}
    signing_input = f"{_b64(orjson.dumps(header))}.{_b64(orjson.dumps(claims, option=orjson.OPT_SORT_KEYS))}"
    token = f"{signing_input}.{_b64(private.sign(signing_input.encode()))}"
    row = SignedMandate(
        id=mandate_id,
        business_id=business_id,
        kind=kind,
        claims=claims,
        token=token,
        decision_id=decision_id,
        signed_by=signed_by,
        expires_at=now + ttl,
    )
    session.add(row)
    await append(
        session,
        business_id=business_id,
        type="spine.mandate.signed",
        actor=Actor.user(signed_by) if signed_by else Actor.system("mandates"),
        subject=("mandate", mandate_id),
        data={"mandate_id": str(mandate_id), "kind": kind, "decision_id": str(decision_id) if decision_id else None},
    )
    await session.flush()
    return row


async def verify(services: Services, token: str) -> dict[str, Any]:
    """Check a mandate from any business on the platform: signature, expiry, and that it hasn't been withdrawn."""
    try:
        h64, c64, s64 = token.split(".")
        header = orjson.loads(_unb64(h64))
        claims = orjson.loads(_unb64(c64))
        kid = uuid.UUID(header["kid"])
    except (ValueError, KeyError, orjson.JSONDecodeError):
        raise ValidationFailed("That isn't a signed permission") from None
    if header.get("alg") != "EdDSA" or header.get("typ") != TYP:
        raise ValidationFailed("That isn't a signed permission")
    async with services.db.session() as session:
        key = await session.get(AgentKey, kid)
    if key is None or key.revoked_at is not None:
        raise ValidationFailed("Signed with a key we don't know")
    try:
        Ed25519PublicKey.from_public_bytes(_unb64(key.public_key)).verify(_unb64(s64), f"{h64}.{c64}".encode())
    except InvalidSignature:
        raise ValidationFailed("The signature doesn't match") from None
    if int(claims.get("exp", 0)) < int(utcnow().timestamp()):
        raise ValidationFailed("This permission has expired")
    async with services.db.tenant(key.business_id) as session:
        row = await session.get(SignedMandate, uuid.UUID(claims["jti"]))
    if row is None or row.revoked_at is not None:
        raise ValidationFailed("This permission was withdrawn")
    return dict(claims)


async def revoke(session: AsyncSession, business_id: uuid.UUID, mandate_id: uuid.UUID, user_id: uuid.UUID) -> None:
    row = await session.get(SignedMandate, mandate_id, with_for_update=True)
    if row is None:
        raise NotFound("Permission not found")
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        await append(
            session,
            business_id=business_id,
            type="spine.mandate.revoked",
            actor=Actor.user(user_id),
            subject=("mandate", mandate_id),
            data={"mandate_id": str(mandate_id), "kind": row.kind},
        )


async def jwks(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    keys = (
        await session.execute(
            select(AgentKey).where(AgentKey.business_id == business_id, AgentKey.revoked_at.is_(None))
        )
    ).scalars()
    return {"keys": [{"kty": "OKP", "crv": "Ed25519", "x": k.public_key, "kid": str(k.id), "use": "sig"} for k in keys]}


async def sign_intent_from_village(
    services: Services, session: AsyncSession, business_id: uuid.UUID, user_id: uuid.UUID, days: int
) -> SignedMandate:
    """The founder signs the village mandate so other agents can check its limits."""
    from projectx.modules.network.village import mandate_of
    from projectx.spine.tenancy.models import Business

    business = await session.get(Business, business_id)
    assert business is not None
    m = await mandate_of(session, business)
    for old in (
        await session.execute(
            select(SignedMandate).where(SignedMandate.kind == "intent", SignedMandate.revoked_at.is_(None))
        )
    ).scalars():
        await revoke(session, business_id, old.id, user_id)  # one live intent mandate at a time
    return await sign(
        services,
        session,
        business_id,
        kind="intent",
        body={
            "may_discuss": list(m.topics),
            "currency": m.currency,
            "sell_floor_minor": m.sell_floor_minor,
            "buy_ceiling_minor": m.buy_ceiling_minor,
            "max_days": m.max_days,
            "binds_business": False,  # agreements still need a person's signature
        },
        ttl=timedelta(days=days),
        signed_by=user_id,
    )


async def current_intent(session: AsyncSession) -> SignedMandate | None:
    row: SignedMandate | None = await session.scalar(
        select(SignedMandate)
        .where(SignedMandate.kind == "intent", SignedMandate.revoked_at.is_(None), SignedMandate.expires_at > utcnow())
        .order_by(SignedMandate.created_at.desc())
        .limit(1)
    )
    return row


def payee_of(payload: dict[str, Any]) -> str | None:
    for field in ("payee", "vendor", "to", "contact_name", "supplier"):
        value = payload.get(field)
        if isinstance(value, str) and value:
            return value[:200]
    return None


async def sign_cart(
    services: Services, session: AsyncSession, business_id: uuid.UUID, decision: Any
) -> SignedMandate | None:
    """The exact payment a person approved, signed. Only for money-moving actions with a person's yes."""
    from projectx.spine.policy.actions import get_action

    action = get_action(decision.action_type)
    if action is None or not action.moves_money or decision.decided_by is None:
        return None
    existing = await session.scalar(
        select(SignedMandate).where(SignedMandate.decision_id == decision.id, SignedMandate.kind == "cart")
    )
    if existing is not None:
        return existing
    return await sign(
        services,
        session,
        business_id,
        kind="cart",
        body={
            "decision_id": str(decision.id),
            "action": decision.action_type,
            "payee": payee_of(decision.payload or {}),
            "amount_minor": decision.cost_minor,  # the amount on the card the person approved
            "currency": decision.currency,
            "approved_by": str(decision.decided_by),
            "approved_at": decision.decided_at.isoformat() if decision.decided_at else None,
        },
        ttl=timedelta(days=7),
        signed_by=decision.decided_by,
        decision_id=decision.id,
    )


def view(m: SignedMandate) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "kind": m.kind,
        "claims": m.claims,
        "token": m.token,
        "decision_id": str(m.decision_id) if m.decision_id else None,
        "expires_at": m.expires_at.isoformat(),
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "revoked": m.revoked_at is not None,
    }
