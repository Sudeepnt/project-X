"""Platform mail notes found by address: a provider's bounce webhook may name only the address and the time, so the
note of the latest mail to that address is looked up by its hash.

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_platform_mail_sent_to_hash_sent_at", "platform_mail_sent", ["to_hash", "sent_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_platform_mail_sent_to_hash_sent_at", table_name="platform_mail_sent")
