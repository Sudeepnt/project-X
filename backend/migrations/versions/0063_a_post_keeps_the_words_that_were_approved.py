"""A post keeps the words that were approved (a fingerprint of them); a post whose words changed is held.

Revision ID: 0063
Revises: 0062
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0063"
down_revision: str | None = "0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Posts scheduled before this have none and go out as before.
    op.add_column("gtm_posts", sa.Column("approved_words", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("gtm_posts", "approved_words")
