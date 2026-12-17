"""What the founder agreed for each pack, and every version of the agreement."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin

# off: agents leave it alone · shadow: they prepare, nothing goes out · approve: each one waits for a yes ·
# exception: they work within the limits and ask about the rest
MODES = ("off", "shadow", "approve", "exception")


class PackRule(TimestampMixin, Base):
    """How far agents may go in one pack for one business, and who is asked."""

    __tablename__ = "pack_rules"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    pack: Mapped[str] = mapped_column(String(60), primary_key=True)
    mode: Mapped[str] = mapped_column(String(10), default="approve")
    limit_minor: Mapped[int | None] = mapped_column(BigInteger)  # above this it asks; None: no line of its own
    limits: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # {action type: minor units}
    new_customer_asks: Mapped[bool] = mapped_column(default=True)  # the first time with a customer always asks
    started_at: Mapped[datetime | None]  # first switched on
    live_since: Mapped[datetime | None]  # left shadow mode
    shadow_until: Mapped[datetime | None]
    # Who takes over when the first person asked (the help rule for this pack) hasn't answered in time.
    then_handler: Mapped[str | None] = mapped_column(String(12))
    then_assignee_id: Mapped[uuid.UUID | None]
    after_hours: Mapped[int] = mapped_column(Integer, default=24)


class ActivationContract(IdMixin, TenantMixin, TimestampMixin, Base):
    """One version of the agreement, word for word. A change makes the next version; none is ever edited."""

    __tablename__ = "activation_contracts"
    __table_args__ = (Index("uq_activation_contracts", "business_id", "version", unique=True),)

    version: Mapped[int] = mapped_column(Integer)
    terms: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    agreed_by: Mapped[uuid.UUID]
    agreed_at: Mapped[datetime]
    change: Mapped[str] = mapped_column(Text, default="")


class PackCase(IdMixin, TenantMixin, TimestampMixin, Base):
    """A correction kept as a test: what the agent proposed, what a person made of it, and why."""

    __tablename__ = "pack_cases"
    __table_args__ = (
        Index("uq_pack_cases_decision", "business_id", "decision_id", unique=True),
        Index("ix_pack_cases_action", "business_id", "action_type", "created_at"),
    )

    pack: Mapped[str] = mapped_column(String(60))
    action_type: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(10))  # edited | rejected | shadow | undone
    decision_id: Mapped[uuid.UUID]
    subject_type: Mapped[str | None] = mapped_column(String(50))
    subject_id: Mapped[uuid.UUID | None]
    before: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # what was proposed
    after: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # only the parts corrected
    reason_code: Mapped[str | None] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(Text, default="")
    correlation_id: Mapped[uuid.UUID | None]
    retired: Mapped[bool] = mapped_column(default=False)  # the owner said it was a one-off
