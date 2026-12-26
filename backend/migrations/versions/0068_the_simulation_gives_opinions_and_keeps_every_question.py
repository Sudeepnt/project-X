"""The simulation gives opinions by itself and keeps every question: what it thinks without being asked (and how each
opinion held up later), each automatic look that found a change, and every what-if anyone asked with its answer.

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from projectx.db.rls import enable_rls_statements

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("strategy_questions", "strategy_opinion_runs", "strategy_opinions")


def _json(name: str, default: str | None = "{}") -> sa.Column[object]:
    if default is None:
        return sa.Column(name, postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    return sa.Column(name, postgresql.JSONB(astext_type=sa.Text()), server_default=default, nullable=False)


def _tenant(table: str) -> list[sa.Column[object] | sa.Constraint]:
    return [
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f(f"fk_{table}_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def _stamps() -> list[sa.Column[object]]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "strategy_questions",
        sa.Column("text", sa.String(length=2000), nullable=False),
        sa.Column("text_hash", sa.String(length=64), nullable=False),
        sa.Column("asked_by", sa.UUID(), nullable=True),
        sa.Column("asked_as", sa.String(length=10), nullable=False),
        sa.Column("surface", sa.String(length=20), nullable=False),
        _json("what", None),
        sa.Column("status", sa.String(length=12), nullable=False),
        _json("kinds", "[]"),
        sa.Column("understood", sa.String(length=1000), nullable=False),
        sa.Column("reply", sa.String(length=2000), nullable=False),
        _json("missing", "[]"),
        _json("answer"),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("reader", sa.String(length=8), nullable=False),
        sa.Column("data_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        *_stamps(),
        *_tenant("strategy_questions"),
    )
    op.create_index(op.f("ix_strategy_questions_business_id"), "strategy_questions", ["business_id"], unique=False)
    op.create_index("ix_strategy_questions_recent", "strategy_questions", ["business_id", "created_at"], unique=False)
    op.create_index(
        "ix_strategy_questions_same",
        "strategy_questions",
        ["business_id", "text_hash", "data_fingerprint"],
        unique=False,
    )

    op.create_table(
        "strategy_opinion_runs",
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("opinions", sa.BigInteger(), nullable=False),
        sa.Column("changed", sa.BigInteger(), nullable=False),
        sa.Column("unchanged", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        *_tenant("strategy_opinion_runs"),
    )
    op.create_index(
        op.f("ix_strategy_opinion_runs_business_id"), "strategy_opinion_runs", ["business_id"], unique=False
    )
    op.create_index(
        "ix_strategy_opinion_runs_recent", "strategy_opinion_runs", ["business_id", "created_at"], unique=False
    )

    op.create_table(
        "strategy_opinions",
        sa.Column("slot", sa.String(length=20), nullable=False),
        sa.Column("rank", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("level", sa.String(length=10), nullable=False),
        sa.Column("say", sa.String(length=600), nullable=False),
        sa.Column("reason", sa.String(length=800), nullable=False),
        sa.Column("trust", sa.String(length=8), nullable=False),
        _json("detail"),
        _json("action"),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("replaced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("check_on", sa.Date(), nullable=True),
        sa.Column("outcome", sa.String(length=12), nullable=False),
        sa.Column("outcome_note", sa.String(length=400), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        *_stamps(),
        *_tenant("strategy_opinions"),
    )
    op.create_index(op.f("ix_strategy_opinions_business_id"), "strategy_opinions", ["business_id"], unique=False)
    op.create_index(
        "uq_strategy_opinions_current",
        "strategy_opinions",
        ["business_id", "slot"],
        unique=True,
        postgresql_where=sa.text("status = 'current'"),
    )
    op.create_index(
        "ix_strategy_opinions_due", "strategy_opinions", ["business_id", "outcome", "check_on"], unique=False
    )

    for statement in enable_rls_statements(TABLES):
        op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f'DROP TABLE IF EXISTS "{table}"')
