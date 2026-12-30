"""What the toolbox keeps: each time a function was used for a business, and how the functions run overall."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin

STATUSES = ("waiting", "working", "done", "failed")


class ToolRun(IdMixin, TenantMixin, TimestampMixin, Base):
    """One use of one function. The files it made are kept a week, the row a month (spine/retention.py).

    The files a person handed in are never kept: only their names and sizes, so the list of what was done reads
    sensibly. Options marked secret (a password) are never written here.
    """

    __tablename__ = "tool_runs"
    __table_args__ = (
        Index("ix_tool_runs_recent", "business_id", "created_at"),
        Index("ix_tool_runs_person", "business_id", "by_user_id", "created_at"),
    )

    tool: Mapped[str] = mapped_column(String(60))
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    by: Mapped[str] = mapped_column(String(10), default="person")  # person | ai | code
    by_user_id: Mapped[uuid.UUID | None]  # the person who used it, or on whose asking the AI did
    by_agent: Mapped[str | None] = mapped_column(String(60))  # which part of the AI team, when it was the AI
    options: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    inputs: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # [{name, kind, size, key?}]
    outputs: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # [{name, kind, size, key}]
    note: Mapped[str] = mapped_column(String(500), default="")
    text: Mapped[str | None] = mapped_column(Text)  # an answer in words, cut to what a screen shows
    facts: Mapped[dict[str, Any] | None]
    error: Mapped[str | None] = mapped_column(String(500))
    took_ms: Mapped[int | None] = mapped_column(Integer)
    engine: Mapped[str] = mapped_column(String(40), default="")
    cleared_at: Mapped[datetime | None]  # when its files were removed


class ToolUse(Base):
    """How each function runs, a row a day, across every business: counts and times only, so our own people can see
    what is slow or failing (and what is worth moving to a faster engine) without reading anyone's work."""

    __tablename__ = "tool_use"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    tool: Mapped[str] = mapped_column(String(60), primary_key=True)
    by: Mapped[str] = mapped_column(String(10), primary_key=True)  # person | ai | code | staff
    engine: Mapped[str] = mapped_column(String(40), default="")
    runs: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    total_ms: Mapped[int] = mapped_column(default=0)
    slowest_ms: Mapped[int] = mapped_column(Integer, default=0)
