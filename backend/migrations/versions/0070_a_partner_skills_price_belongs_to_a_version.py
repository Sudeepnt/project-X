"""The price of a partner's skill belongs to the version we read, so a draft can't change what businesses see.

Revision ID: 0070
Revises: 0069
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0070"
down_revision: str | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("pack_versions", sa.Column("price_minor", sa.BigInteger(), server_default="0", nullable=False))
    op.execute("UPDATE pack_versions v SET price_minor = l.price_minor FROM pack_listings l WHERE l.id = v.listing_id")


def downgrade() -> None:
    op.drop_column("pack_versions", "price_minor")
