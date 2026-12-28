"""When a waiting card is wanted by (a post's time), and the same on our people's queue, so what is due is done first.

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("decisions", sa.Column("wanted_by", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bench_queue", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("bench_queue", "due_at")
    op.drop_column("decisions", "wanted_by")
