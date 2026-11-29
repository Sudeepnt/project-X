"""Product tables: roadmap items, the customer feedback behind them, and releases."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin


class Item(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "product_items"
    __table_args__ = (Index("ix_product_items_rank", "business_id", "status", "score"),)

    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10), default="feature")  # feature | bug | chore
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="idea")  # idea | planned | building | shipped | wont_do
    effort: Mapped[int] = mapped_column(Integer, default=3)  # 1 (hours) to 5 (weeks), set by a person
    requesters: Mapped[int] = mapped_column(Integer, default=0)
    value_minor: Mapped[int] = mapped_column(default=0)  # lifetime value of the customers who asked
    score: Mapped[float] = mapped_column(Float, default=0.0)
    spec: Mapped[str | None] = mapped_column(Text)
    spec_status: Mapped[str] = mapped_column(String(10), default="none")  # none | drafting | ready
    shipped_at: Mapped[datetime | None]


class FeedbackLink(IdMixin, TenantMixin, Base):
    __tablename__ = "product_feedback"
    __table_args__ = (Index("uq_product_feedback_ticket", "business_id", "ticket_id", unique=True),)

    ticket_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ops_tickets.id", ondelete="CASCADE"))
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_items.id", ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Release(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "product_releases"

    version: Mapped[str] = mapped_column(String(40))
    notes: Mapped[str] = mapped_column(Text)
    item_ids: Mapped[list[Any]] = mapped_column(default=list)
    published_at: Mapped[datetime | None]


class Site(IdMixin, TenantMixin, TimestampMixin, Base):
    """A business's website: pages of sections, a theme, and the way it was made (free, advanced or agency)."""

    __tablename__ = "product_sites"

    name: Mapped[str] = mapped_column(String(200))
    way: Mapped[str] = mapped_column(String(10), default="free")  # free | advanced | human
    theme: Mapped[str] = mapped_column(String(20), default="clean")
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft | publishing | published
    pages: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # [{slug, title, sections: [...]}]
    custom_css: Mapped[str] = mapped_column(Text, default="")  # advanced way only, cleaned
    settings: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # colours, logo, contact
    version: Mapped[int] = mapped_column(Integer, default=0)
    published: Mapped[dict[str, Any] | None]  # the live copy: what visitors see while drafts change
    published_at: Mapped[datetime | None]
    desk_request_id: Mapped[uuid.UUID | None]  # the agency job, for the human way


class SiteDomain(IdMixin, TenantMixin, TimestampMixin, Base):
    """A domain the business owns, pointed at its site. Verified through DNS before anything is served on it."""

    __tablename__ = "product_site_domains"
    __table_args__ = (Index("uq_product_site_domains_host", "hostname", unique=True),)

    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_sites.id", ondelete="CASCADE"))
    hostname: Mapped[str] = mapped_column(String(253))
    verify_token: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | verified | failed
    checked_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    primary: Mapped[bool] = mapped_column(default=False)
