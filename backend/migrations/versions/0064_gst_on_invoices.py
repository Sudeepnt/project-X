"""GST on invoices: the business's legal and tax details, its customers' billing details, and on each invoice the
place of supply, the taxes that make up its tax (CGST and SGST, or IGST) and the parties as they were when issued.

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from projectx.db.rls import enable_rls_statements

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fin_billing_details",
        sa.Column("contact_id", sa.UUID(), nullable=False),
        sa.Column("legal_name", sa.String(length=200), nullable=True),
        sa.Column("address", sa.Text(), server_default="", nullable=False),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column("tax_number", sa.String(length=30), nullable=True),
        sa.Column("state", sa.String(length=2), nullable=True),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_fin_billing_details_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"], ["contacts.id"], name=op.f("fk_fin_billing_details_contact_id_contacts"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("contact_id", name=op.f("pk_fin_billing_details")),
    )
    op.create_index(op.f("ix_fin_billing_details_business_id"), "fin_billing_details", ["business_id"], unique=False)
    op.add_column("fin_invoices", sa.Column("place_of_supply", sa.String(length=2), nullable=True))
    op.add_column(
        "fin_invoices",
        sa.Column("tax_lines", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
    )
    op.add_column(
        "fin_invoices",
        sa.Column("parties", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
    )
    op.add_column("fin_settings", sa.Column("legal_name", sa.String(length=200), nullable=True))
    op.add_column("fin_settings", sa.Column("address", sa.Text(), server_default="", nullable=False))
    op.add_column("fin_settings", sa.Column("tax_number", sa.String(length=30), nullable=True))
    op.add_column("fin_settings", sa.Column("state", sa.String(length=2), nullable=True))
    op.add_column("fin_settings", sa.Column("service_code", sa.String(length=10), nullable=True))
    for statement in enable_rls_statements(("fin_billing_details",)):
        op.execute(statement)


def downgrade() -> None:
    op.drop_column("fin_settings", "service_code")
    op.drop_column("fin_settings", "state")
    op.drop_column("fin_settings", "tax_number")
    op.drop_column("fin_settings", "address")
    op.drop_column("fin_settings", "legal_name")
    op.drop_column("fin_invoices", "parties")
    op.drop_column("fin_invoices", "tax_lines")
    op.drop_column("fin_invoices", "place_of_supply")
    op.drop_index(op.f("ix_fin_billing_details_business_id"), table_name="fin_billing_details")
    op.drop_table("fin_billing_details")
