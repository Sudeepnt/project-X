"""Room for what comes next: a member limited to some departments, a client on special terms, a notice that names the
record it is about, and a place on the permanent record to check from (with an index for following one task through it).

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("memberships", sa.Column("areas", postgresql.ARRAY(sa.String(length=20)), nullable=True))
    op.add_column("businesses", sa.Column("terms", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("notifications", sa.Column("subject_kind", sa.String(length=40), nullable=True))
    op.add_column("notifications", sa.Column("subject_id", sa.UUID(), nullable=True))
    op.add_column("ledger_heads", sa.Column("checked_seq", sa.BigInteger(), server_default="0", nullable=False))
    op.add_column("ledger_heads", sa.Column("checked_hash", sa.LargeBinary(), nullable=True))
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_ledger_events_correlation",
            "ledger_events",
            ["business_id", "correlation_id"],
            unique=False,
            postgresql_where=sa.text("correlation_id IS NOT NULL"),
            postgresql_concurrently=True,
            if_not_exists=True,
        )


def downgrade() -> None:
    op.drop_index("ix_ledger_events_correlation", table_name="ledger_events", if_exists=True)
    op.drop_column("ledger_heads", "checked_hash")
    op.drop_column("ledger_heads", "checked_seq")
    op.drop_column("notifications", "subject_id")
    op.drop_column("notifications", "subject_kind")
    op.drop_column("businesses", "terms")
    op.drop_column("memberships", "areas")
