"""Delivery reports for mail sent from the platform's address: which business each such mail was for (with a keyed
hash of the address, not the address), and where reading the bounce mailbox got to. Platform tables, like jobs: a
report arrives before the business is known (listed in RLS_EXEMPT).

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "platform_cursors",
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_platform_cursors")),
    )
    op.create_table(
        "platform_mail_sent",
        sa.Column("message_id", sa.String(length=400), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("to_hash", sa.String(length=64), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_platform_mail_sent_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("message_id", name=op.f("pk_platform_mail_sent")),
    )
    op.create_index(op.f("ix_platform_mail_sent_business_id"), "platform_mail_sent", ["business_id"], unique=False)
    op.create_index(op.f("ix_platform_mail_sent_sent_at"), "platform_mail_sent", ["sent_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_platform_mail_sent_sent_at"), table_name="platform_mail_sent")
    op.drop_index(op.f("ix_platform_mail_sent_business_id"), table_name="platform_mail_sent")
    op.drop_table("platform_mail_sent")
    op.drop_table("platform_cursors")
