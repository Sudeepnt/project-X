"""Keys for programs that read the business as objects (docs/ONTOLOGY.md).

Revision ID: 0078
Revises: 0077
Create Date: 2026-12-31 09:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from projectx.db.rls import enable_rls_statements

revision: str = "0078"
down_revision: str | None = "0077"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sdk_keys",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("ending", sa.String(length=4), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("can", sa.String(length=10), nullable=False),
        sa.Column("made_by", sa.UUID(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_sdk_keys_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sdk_keys")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sdk_keys_token_hash")),
    )
    op.create_index(op.f("ix_sdk_keys_business_id"), "sdk_keys", ["business_id"], unique=False)
    for statement in enable_rls_statements(["sdk_keys"]):
        op.execute(statement)


def downgrade() -> None:
    op.drop_index(op.f("ix_sdk_keys_business_id"), table_name="sdk_keys")
    op.drop_table("sdk_keys")
