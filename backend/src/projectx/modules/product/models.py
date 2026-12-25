"""Product tables: roadmap items, the customer feedback behind them, releases, websites, what the business sells,
and what a living website remembers about its visitors."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, func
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
    # The living site: the switch, the privacy settings and the draft words (see `live.py`). Words visitors can
    # see are only the approved copy inside `published["live"]`.
    live: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")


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


class Offer(IdMixin, TenantMixin, TimestampMixin, Base):
    """One thing the business sells: its name, what kind of thing it is, the price as it is shown, and how it is
    bought (ask, book or pay). One list for the whole product: the site's service sections, the nudges on a living
    site, and later quotes and what-ifs read it. Filled from the published site and the brand book.

    Kept while the business is active (it is the business's own catalogue, not personal data)."""

    __tablename__ = "offers"
    __table_args__ = (Index("uq_offers_key", "business_id", "key", unique=True),)

    key: Mapped[str] = mapped_column(String(80))  # made from the name; what pages, memory and counts refer to
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default="service")  # service | product | plan | other
    description: Mapped[str] = mapped_column(Text, default="")
    price_text: Mapped[str] = mapped_column(String(60), default="")  # as shown; the same for every visitor
    price_minor: Mapped[int | None]
    currency: Mapped[str | None] = mapped_column(String(3))
    buy: Mapped[str] = mapped_column(String(10), default="ask")  # ask | book | pay
    buy_url: Mapped[str | None] = mapped_column(String(500))
    source: Mapped[str] = mapped_column(String(10), default="site")  # site | brand | person
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    position: Mapped[int] = mapped_column(Integer, default=0)


class SiteVisitor(IdMixin, TenantMixin, Base):
    """What a living website remembers about one browser: which pages and offers it looked at, which lines it was
    shown, and what the visitor allowed (consent per purpose, where the answer came from, when). The browser holds
    only a random token in a cookie; this row is found by that token's hash, and nothing typed by the visitor, no
    address and no browser details are kept here. It joins a contact when the visitor sends their details.

    Short-lived: deleted `retention_days` (a setting on the site, 90 by default) after the last visit, by the daily
    job in batches; deleted at once when the visitor asks the site to forget them or the contact is erased."""

    __tablename__ = "product_site_visitors"
    __table_args__ = (
        Index("uq_product_site_visitors_token", "token_hash", unique=True),
        Index("ix_product_site_visitors_seen", "business_id", "site_id", "last_seen_at"),
        Index("ix_product_site_visitors_contact", "business_id", "contact_id"),
    )

    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_sites.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    visits: Mapped[int] = mapped_column(Integer, default=1)
    views: Mapped[int] = mapped_column(Integer, default=0)
    lang: Mapped[str | None] = mapped_column(String(8))
    memory: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # {"v": 1, pages, offers, …}
    consent: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # {"v": 1, purposes: {…}}
    plain: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # sees the unchanged site
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    enquired_at: Mapped[datetime | None]


class SiteCount(IdMixin, TenantMixin, Base):
    """Counts per site and day: views, visitors, who came back, what interested them, which line was shown and what
    followed. Numbers only: no visitor can be found from a row here.

    Kept 25 months (so one year can be compared with the one before), then deleted by the daily job."""

    __tablename__ = "product_site_counts"
    __table_args__ = (Index("uq_product_site_counts", "site_id", "day", "kind", "key", unique=True),)

    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_sites.id", ondelete="CASCADE"))
    day: Mapped[date]
    kind: Mapped[str] = mapped_column(String(24))
    key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    n: Mapped[int] = mapped_column(default=0)
