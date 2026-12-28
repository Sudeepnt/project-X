"""Checks by our people that a plan includes: which month's included check pays for a piece of work.

Revision ID: 0076
Revises: 0075
Create Date: 2026-12-28 10:05:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0076"
down_revision: str | None = "0075"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("help_items", sa.Column("included_in", sa.String(length=7), nullable=True))


def downgrade() -> None:
    op.drop_column("help_items", "included_in")
