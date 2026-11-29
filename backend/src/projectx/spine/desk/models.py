from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin

KINDS = ("accounting", "tax", "payroll", "legal", "hr", "design", "web", "engineering", "security")
TIERS = {1: "review", 2: "managed", 3: "takeover"}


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
    status: Mapped[str] = mapped_column(String(12), default="open")  # open|accepted|signed_off|returned|cancelled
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
