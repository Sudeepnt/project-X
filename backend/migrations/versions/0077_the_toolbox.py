"""The toolbox: each use of a built-in tool for a business, and how the tools run overall (counts and times only).

Revision ID: 0077
Revises: 0076
Create Date: 2026-12-30 13:10:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from projectx.db.rls import enable_rls_statements

revision: str = "0077"
down_revision: str | None = "0076"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tool_runs",
        sa.Column("tool", sa.String(length=60), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("by", sa.String(length=10), nullable=False),
        sa.Column("by_user_id", sa.UUID(), nullable=True),
        sa.Column("by_agent", sa.String(length=60), nullable=True),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("inputs", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("outputs", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("note", sa.String(length=500), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("facts", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("took_ms", sa.Integer(), nullable=True),
        sa.Column("engine", sa.String(length=40), nullable=False),
        sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_tool_runs_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_runs")),
    )
    op.create_index(op.f("ix_tool_runs_business_id"), "tool_runs", ["business_id"], unique=False)
    op.create_index("ix_tool_runs_recent", "tool_runs", ["business_id", "created_at"], unique=False)
    op.create_index("ix_tool_runs_person", "tool_runs", ["business_id", "by_user_id", "created_at"], unique=False)
    op.create_table(
        "tool_use",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("tool", sa.String(length=60), nullable=False),
        sa.Column("by", sa.String(length=10), nullable=False),
        sa.Column("engine", sa.String(length=40), nullable=False),
        sa.Column("runs", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("total_ms", sa.BigInteger(), nullable=False),
        sa.Column("slowest_ms", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("day", "tool", "by", name=op.f("pk_tool_use")),
    )
    for statement in enable_rls_statements(["tool_runs"]):
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("tool_use")
    op.drop_index("ix_tool_runs_person", table_name="tool_runs")
    op.drop_index("ix_tool_runs_recent", table_name="tool_runs")
    op.drop_index(op.f("ix_tool_runs_business_id"), table_name="tool_runs")
    op.drop_table("tool_runs")
