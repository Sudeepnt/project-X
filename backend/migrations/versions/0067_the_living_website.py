"""The living website: what the business sells, what a site remembers about a visitor, and the counts

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from projectx.db.rls import enable_rls_statements

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("offers", "product_site_visitors", "product_site_counts")


def upgrade() -> None:
    # A new column with a constant default does not rewrite the table.
    op.add_column(
        "product_sites",
        sa.Column("live", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
    )
    op.create_table(
        "offers",
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("price_text", sa.String(length=60), nullable=False),
        sa.Column("price_minor", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("buy", sa.String(length=10), nullable=False),
        sa.Column("buy_url", sa.String(length=500), nullable=True),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f("fk_offers_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_offers")),
    )
    op.create_index(op.f("ix_offers_business_id"), "offers", ["business_id"], unique=False)
    op.create_index("uq_offers_key", "offers", ["business_id", "key"], unique=True)
    op.create_table(
        "product_site_visitors",
        sa.Column("site_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("visits", sa.Integer(), nullable=False),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.Column("lang", sa.String(length=8), nullable=True),
        sa.Column("memory", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("consent", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("plain", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("contact_id", sa.UUID(), nullable=True),
        sa.Column("enquired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_product_site_visitors_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_product_site_visitors_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["site_id"],
            ["product_sites.id"],
            name=op.f("fk_product_site_visitors_site_id_product_sites"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_site_visitors")),
    )
    op.create_index(
        op.f("ix_product_site_visitors_business_id"), "product_site_visitors", ["business_id"], unique=False
    )
    op.create_index("uq_product_site_visitors_token", "product_site_visitors", ["token_hash"], unique=True)
    op.create_index(
        "ix_product_site_visitors_seen",
        "product_site_visitors",
        ["business_id", "site_id", "last_seen_at"],
        unique=False,
    )
    op.create_index(
        "ix_product_site_visitors_contact", "product_site_visitors", ["business_id", "contact_id"], unique=False
    )
    op.create_table(
        "product_site_counts",
        sa.Column("site_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("key", sa.String(length=120), server_default="", nullable=False),
        sa.Column("n", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_product_site_counts_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["site_id"],
            ["product_sites.id"],
            name=op.f("fk_product_site_counts_site_id_product_sites"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_site_counts")),
    )
    op.create_index(op.f("ix_product_site_counts_business_id"), "product_site_counts", ["business_id"], unique=False)
    op.create_index("uq_product_site_counts", "product_site_counts", ["site_id", "day", "kind", "key"], unique=True)
    for statement in enable_rls_statements(TABLES):
        op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f'DROP TABLE IF EXISTS "{table}"')
    op.execute('ALTER TABLE "product_sites" DROP COLUMN IF EXISTS "live"')
