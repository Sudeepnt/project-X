from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin

KINDS = ("accounting", "tax", "payroll", "legal", "hr", "design", "web", "engineering", "security")
TIERS = {1: "review", 2: "managed", 3: "takeover"}
# open -> (quoted ->) accepted -> signed_off -> filed     (tiers 1 and 3; a takeover's sign-off concludes the matter)
# open -> (quoted ->) accepted -> ended                   (tier 2: owns sign-off for a pack until either side ends it)
# returned: the professional needs more from the founder; cancelled: the founder withdrew it
STATUSES = ("open", "quoted", "accepted", "signed_off", "filed", "returned", "ended", "cancelled")


class Professional(IdMixin, TimestampMixin, Base):
    """A licensed person on the platform's desk. Platform-wide (not one business's data): businesses see only the
    name, kind and rating of whoever accepted their request."""

    __tablename__ = "desk_professionals"
    __table_args__ = (Index("uq_desk_professionals_user", "user_id", unique=True),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))
    licence_no: Mapped[str] = mapped_column(String(100))
    country: Mapped[str] = mapped_column(String(2))
    response_hours: Mapped[int] = mapped_column(Integer, default=48)
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | verified | suspended
    verified_by: Mapped[uuid.UUID | None]
    rating_sum: Mapped[int] = mapped_column(Integer, default=0)
    rating_count: Mapped[int] = mapped_column(Integer, default=0)
    told_at: Mapped[datetime | None]  # last told by email that cases wait: once a day at most
    lapses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # promised response times missed


class DeskQueueItem(Base):
    """What a professional may see before accepting: kind, tier, country and age. Never the case itself."""

    __tablename__ = "desk_queue"

    request_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    tier: Mapped[int] = mapped_column(SmallInteger)
    country: Mapped[str] = mapped_column(String(2))
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | taken | closed
    professional_id: Mapped[uuid.UUID | None]
    respond_by: Mapped[datetime | None]  # when the professional promised an answer; past it, the case goes back
    created_at: Mapped[datetime]


class DeskRequest(IdMixin, TenantMixin, TimestampMixin, Base):
    """One case handed to a professional: the packet, their work, their signature, and the business's rating."""

    __tablename__ = "desk_requests"
    __table_args__ = (Index("ix_desk_requests_decision", "business_id", "decision_id"),)

    tier: Mapped[int] = mapped_column(SmallInteger)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    trigger: Mapped[str] = mapped_column(String(20))  # founder | licence | amount | low_confidence
    packet: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    decision_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(12), default="open")  # see STATUSES
    pack: Mapped[str | None] = mapped_column(String(60))  # tier 2: the pack the professional owns sign-off for
    professional_id: Mapped[uuid.UUID | None]
    professional_name: Mapped[str | None] = mapped_column(String(200))
    accepted_at: Mapped[datetime | None]
    respond_by: Mapped[datetime | None]
    work_log: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")
    final: Mapped[str | None] = mapped_column(Text)
    signed_off_at: Mapped[datetime | None]
    signer_name: Mapped[str | None] = mapped_column(String(200))
    signer_licence: Mapped[str | None] = mapped_column(String(100))
    returned_reason: Mapped[str | None] = mapped_column(Text)
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    rating_comment: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[uuid.UUID | None]
    quote_minor: Mapped[int | None]  # the professional's own fee, billed by them to the business
    quote_currency: Mapped[str | None] = mapped_column(String(3))
    quote_note: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[uuid.UUID | None]  # an item signed under a tier 2 or 3 engagement
    proof: Mapped[dict[str, Any] | None]  # step 6: what was filed, sent or paid, read from the records
    closed_at: Mapped[datetime | None]


class PlatformCharge(IdMixin, TenantMixin, TimestampMixin, Base):
    """What the platform charges a business beyond its plan: the desk fee and, later, village fees.

    Kept apart from the professional's own fee on purpose (blueprint §10): we charge a software fee, the
    professional bills the client for professional work, and nothing is shared between the two."""

    __tablename__ = "platform_charges"
    __table_args__ = (Index("uq_platform_charges_ref", "business_id", "kind", "ref_id", "period", unique=True),)

    kind: Mapped[str] = mapped_column(String(20))  # desk_review | desk_managed | desk_takeover | village_fee
    ref_type: Mapped[str] = mapped_column(String(30))
    ref_id: Mapped[uuid.UUID]
    period: Mapped[str] = mapped_column(String(7), default="")  # "2026-12" for monthly charges, "" for one-off
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="USD", server_default="USD")
    status: Mapped[str] = mapped_column(String(10), default="due")  # due | invoiced | waived
    note: Mapped[str] = mapped_column(Text, default="")
