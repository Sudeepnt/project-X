"""Tables of the outside world. All of them are shared and hold nothing about a business, except `world_reach`,
which says which businesses an item touches, by id and state only."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TimestampMixin

KINDS = ("release", "price", "rule", "news")
STATES = ("new", "checked", "dropped")


class WorldItem(IdMixin, TimestampMixin, Base):
    """One thing that happened outside, kept once however many places told of it."""

    __tablename__ = "world_items"
    __table_args__ = (
        Index("uq_world_items_key", "key", unique=True),
        Index("ix_world_items_seen", "status", "seen_at"),
        Index("ix_world_items_name", "name", "seen_at"),
    )

    key: Mapped[str] = mapped_column(String(64))  # a hash of its address
    kind: Mapped[str] = mapped_column(String(12), default="release")
    name: Mapped[str] = mapped_column(String(120), default="")  # the product or subject, to join stories about it
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(String(1000), default="")  # what it says about itself
    url: Mapped[str] = mapped_column(String(800))
    source: Mapped[str] = mapped_column(String(40))  # a source's key, or "person"
    published_on: Mapped[date | None]
    seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    work: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # the kinds of work it does
    found_by: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # the searches that found it
    countries: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # empty: everywhere
    strength: Mapped[str] = mapped_column(String(8), default="possible")  # strong | possible
    signals: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # why: votes, stories...
    price_text: Mapped[str] = mapped_column(String(60), default="")  # as it is shown, e.g. "$20 a month"
    price_minor: Mapped[int | None]
    price_currency: Mapped[str | None] = mapped_column(String(3))
    price_per: Mapped[str] = mapped_column(String(8), default="")  # month | year | once | ""
    status: Mapped[str] = mapped_column(String(10), default="new")  # new | checked | dropped
    note: Mapped[str] = mapped_column(String(600), default="")  # what our person says about it, shown to clients
    checked_by: Mapped[uuid.UUID | None]
    checked_at: Mapped[datetime | None]


class WorldSearch(TimestampMixin, Base):
    """Words to look for, once for everyone who needs them. No link to who that is."""

    __tablename__ = "world_searches"

    words: Mapped[str] = mapped_column(String(80), primary_key=True)
    work: Mapped[str | None] = mapped_column(String(40))  # the kind of work it stands for; empty: someone's own words
    wanted_at: Mapped[datetime] = mapped_column(server_default=func.now())  # looked for only while still wanted
    looked: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # source -> when, ISO time


class WorldSource(TimestampMixin, Base):
    """How each source is doing, so a source that goes quiet is seen."""

    __tablename__ = "world_sources"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    tried_at: Mapped[datetime | None]
    worked_at: Mapped[datetime | None]
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # in a row
    problem: Mapped[str] = mapped_column(String(300), default="")
    kept: Mapped[int] = mapped_column(default=0, server_default="0")  # how many things it has brought


class WorldFeed(IdMixin, TimestampMixin, Base):
    """A page with a feed (RSS or Atom) our people chose to follow: a trade paper, a regulator, a maker's news."""

    __tablename__ = "world_feeds"
    __table_args__ = (Index("uq_world_feeds_url", "url", unique=True),)

    url: Mapped[str] = mapped_column(String(500))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12), default="news")
    active: Mapped[bool] = mapped_column(default=True, server_default="true")
    added_by: Mapped[uuid.UUID | None]
    read_at: Mapped[datetime | None]
    problem: Mapped[str] = mapped_column(String(300), default="")


class WorldFigure(TimestampMixin, Base):
    """A number from a public institution: prices rising in a country, one currency in another."""

    __tablename__ = "world_figures"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)  # "inflation:IN", "rate:USD:INR"
    value: Mapped[float | None]
    as_of: Mapped[str] = mapped_column(String(10), default="")  # "2025" or a day
    source: Mapped[str] = mapped_column(String(80), default="")
    url: Mapped[str] = mapped_column(String(300), default="")
    wanted_at: Mapped[datetime] = mapped_column(server_default=func.now())
    read_at: Mapped[datetime | None]


class WorldReach(TimestampMixin, Base):
    """Which businesses an item touches, for our own people's desk. Ids and a state only; the words, the figures and
    the answer are in the business's own `world_hits`."""

    __tablename__ = "world_reach"
    __table_args__ = (Index("ix_world_reach_business", "business_id", "state"),)

    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("world_items.id", ondelete="CASCADE"), primary_key=True)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[str] = mapped_column(String(10), default="waiting")
