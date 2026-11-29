from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin


class Forecast(IdMixin, TenantMixin, TimestampMixin, Base):
    """What an action was expected to do, checked against what happened when its time is up."""

    __tablename__ = "brain_forecasts"
    __table_args__ = (
        Index("uq_brain_forecasts_decision", "business_id", "decision_id", unique=True),
        Index("ix_brain_forecasts_due", "business_id", "status", "due_at"),
    )

    decision_id: Mapped[uuid.UUID]
    action_type: Mapped[str] = mapped_column(String(100))
    module: Mapped[str] = mapped_column(String(30))
    metric: Mapped[str] = mapped_column(String(100))
    baseline: Mapped[float | None] = mapped_column(Float)
    expected: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)
    due_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(14), default="open")  # open | hit | miss | unmeasurable
    actual: Mapped[float | None] = mapped_column(Float)
    error_pct: Mapped[float | None] = mapped_column(Float)
    checked_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(Text)


class Signal(IdMixin, TenantMixin, TimestampMixin, Base):
    """The change detector's latest reading of one input, so a shift is announced once, not every check."""

    __tablename__ = "brain_signals"
    __table_args__ = (Index("uq_brain_signals_key", "business_id", "key", unique=True),)

    key: Mapped[str] = mapped_column(String(40))
    module: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10), default="normal")  # normal | shifted | thin
    since: Mapped[datetime | None]
    recent: Mapped[float | None] = mapped_column(Float)
    usual: Mapped[float | None] = mapped_column(Float)
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    checks: Mapped[int] = mapped_column(Integer, default=0)
