"""The business's own map: versions, the draft, own records, their links, own details on built-in things.

Revision ID: 0079
Revises: 0078
Create Date: 2026-12-31 15:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from projectx.db.rls import enable_rls_statements

revision: str = "0079"
down_revision: str | None = "0078"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ["map_versions", "map_drafts", "map_records", "map_links", "map_extras"]


def _base(table: str) -> list[Any]:
    return [
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"], name=op.f(f"fk_{table}_business_id_businesses"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def _contact(table: str) -> Any:
    return sa.ForeignKeyConstraint(
        ["contact_id"], ["contacts.id"], name=op.f(f"fk_{table}_contact_id_contacts"), ondelete="CASCADE"
    )


def _json(name: str, default: str | None = None) -> Any:
    return sa.Column(
        name,
        postgresql.JSONB(astext_type=sa.Text()),
        server_default=sa.text(f"'{default}'") if default else None,
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "map_versions",
        sa.Column("number", sa.Integer(), nullable=False),
        _json("shape"),
        sa.Column("note", sa.String(length=300), nullable=False),
        _json("changes", "[]"),
        sa.Column("side", sa.String(length=10), nullable=False),
        sa.Column("by_user_id", sa.UUID(), nullable=True),
        sa.Column("by_name", sa.String(length=120), nullable=False),
        sa.Column("back_to", sa.Integer(), nullable=True),
        *_base("map_versions"),
    )
    op.create_index("uq_map_versions_number", "map_versions", ["business_id", "number"], unique=True)
    op.create_table(
        "map_drafts",
        _json("shape"),
        sa.Column("rev", sa.Integer(), nullable=False),
        sa.Column("side", sa.String(length=10), nullable=False),
        sa.Column("by_user_id", sa.UUID(), nullable=True),
        sa.Column("by_name", sa.String(length=120), nullable=False),
        sa.Column("decision_id", sa.UUID(), nullable=True),
        *_base("map_drafts"),
    )
    op.create_index("uq_map_drafts_business", "map_drafts", ["business_id"], unique=True)
    op.create_table(
        "map_records",
        sa.Column("kind", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        _json("values", "{}"),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        *_base("map_records"),
    )
    op.create_index("ix_map_records_kind", "map_records", ["business_id", "kind", "removed_at", "id"])
    op.create_index(
        "ix_map_records_values",
        "map_records",
        ["values"],
        postgresql_using="gin",
        postgresql_ops={"values": "jsonb_path_ops"},
    )
    op.create_table(
        "map_links",
        sa.Column("link", sa.String(length=80), nullable=False),
        sa.Column("from_id", sa.UUID(), nullable=False),
        sa.Column("to_kind", sa.String(length=60), nullable=False),
        sa.Column("to_id", sa.UUID(), nullable=False),
        sa.Column("contact_id", sa.UUID(), nullable=True),
        *_base("map_links"),
        _contact("map_links"),
        sa.ForeignKeyConstraint(
            ["from_id"], ["map_records.id"], name=op.f("fk_map_links_from_id_map_records"), ondelete="CASCADE"
        ),
    )
    op.create_index("uq_map_links_once", "map_links", ["business_id", "from_id", "link", "to_id"], unique=True)
    op.create_index("ix_map_links_to", "map_links", ["business_id", "to_id", "link"])
    op.create_index(op.f("ix_map_links_from_id"), "map_links", ["from_id"])
    op.create_table(
        "map_extras",
        sa.Column("kind", sa.String(length=60), nullable=False),
        sa.Column("thing_id", sa.UUID(), nullable=False),
        _json("values", "{}"),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("contact_id", sa.UUID(), nullable=True),
        *_base("map_extras"),
        _contact("map_extras"),
    )
    op.create_index("uq_map_extras_thing", "map_extras", ["business_id", "kind", "thing_id"], unique=True)
    for table in TABLES:
        op.create_index(op.f(f"ix_{table}_business_id"), table, ["business_id"])
    for table in ("map_links", "map_extras"):
        op.create_index(op.f(f"ix_{table}_contact_id"), table, ["contact_id"])
    for statement in enable_rls_statements(TABLES):
        op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
