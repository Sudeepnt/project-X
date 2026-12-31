"""What the map keeps: its versions and the one draft; the records, their links, and own details on built-in things."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin

SIDES = ("client", "projectx")


class MapVersion(IdMixin, TenantMixin, TimestampMixin, Base):
    """One published version of a business's own map. The newest is in use; the others are kept to go back to."""

    __tablename__ = "map_versions"
    __table_args__ = (Index("uq_map_versions_number", "business_id", "number", unique=True),)

    number: Mapped[int] = mapped_column(Integer)
    shape: Mapped[dict[str, Any]]
    note: Mapped[str] = mapped_column(String(300), default="")
    changes: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # in plain words, as shown before
    side: Mapped[str] = mapped_column(String(10), default="client")
    by_user_id: Mapped[uuid.UUID | None]
    by_name: Mapped[str] = mapped_column(String(120), default="")
    back_to: Mapped[int | None] = mapped_column(Integer)  # it went back to this version


class MapDraft(IdMixin, TenantMixin, TimestampMixin, Base):
    """Changes not published yet. One for a business, whoever works on it."""

    __tablename__ = "map_drafts"
    __table_args__ = (Index("uq_map_drafts_business", "business_id", unique=True),)

    shape: Mapped[dict[str, Any]]
    rev: Mapped[int] = mapped_column(Integer, default=1)  # goes up with each save, so two people can't overwrite
    side: Mapped[str] = mapped_column(String(10), default="client")
    by_user_id: Mapped[uuid.UUID | None]
    by_name: Mapped[str] = mapped_column(String(120), default="")
    decision_id: Mapped[uuid.UUID | None]  # the card asking the owner, when one of ours takes something away


class MapRecord(IdMixin, TenantMixin, TimestampMixin, Base):
    """One thing of an own kind: this case, that brief. Its values are checked against the map when they are written."""

    __tablename__ = "map_records"
    __table_args__ = (
        Index("ix_map_records_kind", "business_id", "kind", "removed_at", "id"),
        Index("ix_map_records_values", "values", postgresql_using="gin", postgresql_ops={"values": "jsonb_path_ops"}),
    )

    kind: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(300))
    values: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    created_by: Mapped[uuid.UUID | None]
    updated_by: Mapped[uuid.UUID | None]
    removed_at: Mapped[datetime | None]  # taken away by a person; can be put back for 30 days (spine/retention.py)


class MapLink(IdMixin, TenantMixin, TimestampMixin, Base):
    """From one record to another thing on the map, own or built-in."""

    __tablename__ = "map_links"
    __table_args__ = (
        Index("uq_map_links_once", "business_id", "from_id", "link", "to_id", unique=True),
        Index("ix_map_links_to", "business_id", "to_id", "link"),
    )

    link: Mapped[str] = mapped_column(String(80))
    from_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("map_records.id", ondelete="CASCADE"), index=True)
    to_kind: Mapped[str] = mapped_column(String(60))
    to_id: Mapped[uuid.UUID]
    # Set when the other end is a person or a client, so forgetting them reaches this record (spine/erasure.py)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)


class MapExtra(IdMixin, TenantMixin, TimestampMixin, Base):
    """The own details of one built-in thing: the case number a law firm keeps on a client."""

    __tablename__ = "map_extras"
    __table_args__ = (Index("uq_map_extras_thing", "business_id", "kind", "thing_id", unique=True),)

    kind: Mapped[str] = mapped_column(String(60))
    thing_id: Mapped[uuid.UUID]
    values: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    updated_by: Mapped[uuid.UUID | None]
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
