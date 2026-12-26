"""Strategy tables: objectives measured from department numbers, and weekly steering reviews."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Float, Index, String, func, text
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


class SimQuestion(IdMixin, TenantMixin, TimestampMixin, Base):
    """A what-if someone asked, in their own words or by a button, and what came back: an answer, a question back,
    or a plain "this can't be simulated yet" with what is missing. Every one is kept, also the ones that did not run.

    How long rows live: kept while the business is active (they are its own record of what it asked and was told);
    they go when the business is deleted. No ledger event ever carries the words."""

    __tablename__ = "strategy_questions"
    __table_args__ = (
        Index("ix_strategy_questions_recent", "business_id", "created_at"),
        Index("ix_strategy_questions_same", "business_id", "text_hash", "data_fingerprint"),
    )

    text: Mapped[str] = mapped_column(String(2000))  # e-mail addresses and phone numbers are taken out first
    text_hash: Mapped[str] = mapped_column(String(64))
    asked_by: Mapped[uuid.UUID | None]
    asked_as: Mapped[str] = mapped_column(String(10), default="member")  # member | operator | staff
    surface: Mapped[str] = mapped_column(String(20), default="what_if")  # what_if | cockpit | desk | ...
    # A question asked by a button carries exact settings instead of words: {"v": 1, "<what-if key>": {...}}.
    what: Mapped[dict[str, Any] | None]
    status: Mapped[str] = mapped_column(String(12), default="queued")
    # queued | running | answered | needs_more (a question back) | cannot (says what is missing) | failed
    kinds: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # the what-ifs it was read as
    understood: Mapped[str] = mapped_column(String(1000), default="")  # "what I ran", written by code
    reply: Mapped[str] = mapped_column(String(2000), default="")  # the plain sentence when it did not run
    missing: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # what would have to be on record
    answer: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # {"v": 1, ...} for the screens
    run_id: Mapped[uuid.UUID | None]  # the stored run in strategy_simulations
    reader: Mapped[str] = mapped_column(String(8), default="")  # model | rules | exact | cache
    data_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    finished_at: Mapped[datetime | None]


class OpinionRun(IdMixin, TenantMixin, Base):
    """One automatic look at a business's numbers that found something had changed and wrote opinions. The newest
    row holds the fingerprint the next look compares against; a look that finds nothing changed only moves
    `checked_at` and adds one to `unchanged`.

    How long rows live: kept while the business is active (a few a week at most)."""

    __tablename__ = "strategy_opinion_runs"
    __table_args__ = (Index("ix_strategy_opinion_runs_recent", "business_id", "created_at"),)

    trigger: Mapped[str] = mapped_column(String(20))  # daily | goal | campaign | asked: what set it off
    fingerprint: Mapped[str] = mapped_column(String(64))
    as_of: Mapped[date]
    opinions: Mapped[int] = mapped_column(default=0)  # how many it ended with
    changed: Mapped[int] = mapped_column(default=0)  # how many were new or replaced an older one
    unchanged: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    checked_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Opinion(IdMixin, TenantMixin, TimestampMixin, Base):
    """Something the simulation says without being asked: an estimate with its chance, why, how far to trust it,
    what it is based on, one thing to do, and the guesses it rests on so it can be checked against what happened.
    One current opinion per slot; a new one replaces the old, which stays as history. It never acts.

    How long rows live: kept while the business is active, so the track record ("how often it held up") is real."""

    __tablename__ = "strategy_opinions"
    __table_args__ = (
        Index(
            "uq_strategy_opinions_current",
            "business_id",
            "slot",
            unique=True,
            postgresql_where=text("status = 'current'"),
        ),
        Index("ix_strategy_opinions_due", "business_id", "outcome", "check_on"),
    )

    slot: Mapped[str] = mapped_column(String(20))  # goal | outlook | move | campaign | cash | data
    rank: Mapped[int] = mapped_column(default=50)  # lower is shown first
    status: Mapped[str] = mapped_column(String(10), default="current")  # current | replaced
    level: Mapped[str] = mapped_column(String(10), default="info")  # info | good | warning
    say: Mapped[str] = mapped_column(String(600))
    reason: Mapped[str] = mapped_column(String(800), default="")
    trust: Mapped[str] = mapped_column(String(8), default="none")  # high | medium | low | none
    # {"v": 1, "trust_reason", "based_on": [...], "missing": [...], "rests_on": [...], "claim": {...} | null}
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    action: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # {"label", "area", ...}
    trigger: Mapped[str] = mapped_column(String(20), default="daily")
    run_id: Mapped[uuid.UUID | None]  # the look (strategy_opinion_runs) that wrote it
    as_of: Mapped[date]
    confirmed_at: Mapped[datetime] = mapped_column(server_default=func.now())  # the last look that still agreed
    replaced_at: Mapped[datetime | None]
    check_on: Mapped[date | None]  # when what it said can be set beside what happened
    outcome: Mapped[str] = mapped_column(String(12), default="none")  # none | open | held | missed | cannot_tell
    outcome_note: Mapped[str] = mapped_column(String(400), default="")
    checked_at: Mapped[datetime | None]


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
