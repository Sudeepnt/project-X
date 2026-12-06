"""Strategy tables: objectives measured from department numbers, and weekly steering reviews."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import Float, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin


class Objective(IdMixin, TenantMixin, TimestampMixin, Base):
    """A goal measured by a number a department already reports, e.g. "finance.revenue_mtd_minor" ≥ 500000."""

    __tablename__ = "strategy_objectives"

    title: Mapped[str] = mapped_column(String(200))
    metric: Mapped[str] = mapped_column(String(80))  # "<module>.<number key>"
    target: Mapped[float] = mapped_column(Float)
    direction: Mapped[str] = mapped_column(String(4), default="up")  # up: at least the target | down: at most
    due_date: Mapped[date]
    start_value: Mapped[float | None] = mapped_column(Float)
    last_value: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | met | missed | dropped


class Review(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "strategy_reviews"
    __table_args__ = (Index("uq_strategy_review_week", "business_id", "week", unique=True),)

    week: Mapped[str] = mapped_column(String(8))  # 2026-W48
    numbers: Mapped[dict[str, Any]] = mapped_column(default=dict)
    risks: Mapped[list[Any]] = mapped_column(default=list)
    objectives: Mapped[list[Any]] = mapped_column(default=list)
    summary: Mapped[str] = mapped_column(String(2000), default="")


class SimulationRun(IdMixin, TenantMixin, TimestampMixin, Base):
    """A question asked of the simulation, the settings it ran with, and what came out."""

    __tablename__ = "strategy_simulations"

    asked: Mapped[str] = mapped_column(String(2000), default="")
    question: Mapped[dict[str, Any]] = mapped_column(default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(default=dict)
    summary: Mapped[str] = mapped_column(String(2000), default="")
    created_by: Mapped[uuid.UUID | None]


class DemandCheck(IdMixin, TenantMixin, TimestampMixin, Base):
    """Does anyone want this, before anything is built? A simple page, a sign-up target and real conversations."""

    __tablename__ = "strategy_demand_checks"

    idea: Mapped[str] = mapped_column(String(300))
    promise: Mapped[str] = mapped_column(String(300))
    landing_page_id: Mapped[uuid.UUID | None]
    target_signups: Mapped[int] = mapped_column(default=100)
    target_conversations: Mapped[int] = mapped_column(default=3)
    deadline: Mapped[date]
    status: Mapped[str] = mapped_column(String(10), default="running")  # running | passed | failed | stopped
    conversations: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")
    result: Mapped[dict[str, Any] | None]


class RiskEntry(IdMixin, TenantMixin, TimestampMixin, Base):
    """One line of the risk register: found by the weekly review or written by a person, scored, owned and tracked
    until it is closed or knowingly accepted."""

    __tablename__ = "strategy_risks"
    __table_args__ = (Index("uq_strategy_risk_key", "business_id", "key", unique=True),)

    key: Mapped[str] = mapped_column(String(80))  # a rule's key for found risks; "manual:<id>" for written ones
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(8), default="found")  # found | manual
    module: Mapped[str] = mapped_column(String(30), default="")
    severity: Mapped[str] = mapped_column(String(6), default="medium")  # high | medium | low
    likelihood: Mapped[int] = mapped_column(default=3)  # 1 (rare) .. 5 (almost certain)
    impact: Mapped[int] = mapped_column(default=3)  # 1 (minor) .. 5 (severe)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | mitigating | accepted | closed
    mitigation: Mapped[str] = mapped_column(String(1000), default="")
    owner_user_id: Mapped[uuid.UUID | None]
    first_seen: Mapped[date]
    last_seen: Mapped[date]
    review_by: Mapped[date | None]  # an accepted risk comes back for another look on this date
    closed_at: Mapped[date | None]
    closed_reason: Mapped[str] = mapped_column(String(200), default="")
