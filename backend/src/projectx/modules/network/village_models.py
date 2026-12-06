"""The village (blueprint §11): a market inside the platform where members' agents find each other deals.

Sealed rooms still hold. Each business keeps its own copy of a deal and its messages; the only shared rows are the
public card a member chose to publish and a deal's state (ids, signatures, amount), so both sides can see whether
the other has signed without reading each other's data.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, SmallInteger, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin


class VillageMember(IdMixin, TimestampMixin, Base):
    """A member's public card: what it sells, what it needs, where it works, its market hours and its reputation.
    Exempt from RLS on purpose: other members' matching reads it. Holds only what the member chose to publish
    (the registration reference is for staff and never shown)."""

    __tablename__ = "village_members"
    __table_args__ = (Index("uq_village_members_business", "business_id", unique=True),)

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    sells: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")
    needs: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")
    regions: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # ISO country codes
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | listed | paused
    verification: Mapped[str] = mapped_column(String(12), default="unverified")  # unverified|pending|verified|rejected
    registration_ref: Mapped[str] = mapped_column(String(100), default="")
    verified_by: Mapped[uuid.UUID | None]
    verified_at: Mapped[datetime | None]
    hours_start: Mapped[str] = mapped_column(String(5), default="09:00")
    hours_end: Mapped[str] = mapped_column(String(5), default="18:00")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    deals_paid: Mapped[int] = mapped_column(Integer, default=0)  # reputation counts completed, paid deals only
    rating_sum: Mapped[int] = mapped_column(Integer, default=0)
    rating_count: Mapped[int] = mapped_column(Integer, default=0)


class VillageMandate(TimestampMixin, Base):
    """What a member's agent may discuss, its price range, how long a job it may offer, and what it must never
    share. Private to the business. The agent cannot bind the business: founders sign."""

    __tablename__ = "village_mandates"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    topics: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # empty: its card's sells and needs
    currency: Mapped[str] = mapped_column(String(3))
    sell_floor_minor: Mapped[int | None] = mapped_column(BigInteger)  # never sell below
    buy_ceiling_minor: Mapped[int | None] = mapped_column(BigInteger)  # never buy above
    max_days: Mapped[int | None] = mapped_column(Integer)  # longest job its agent may offer or accept
    never_share: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # words that must never leave
    outreach_per_day: Mapped[int] = mapped_column(Integer, default=5)


class VillageSearch(IdMixin, TenantMixin, TimestampMixin, Base):
    """One shortlist from the matching engine: at least three comparable options in random order, then (and only
    then) a recommendation computed by code."""

    __tablename__ = "village_searches"

    mode: Mapped[str] = mapped_column(String(4))  # buy: find a supplier | sell: find a customer
    need: Mapped[str] = mapped_column(String(500))
    tags: Mapped[list[Any]] = mapped_column(default=list)
    region: Mapped[str | None] = mapped_column(String(2))
    options: Mapped[list[Any]] = mapped_column(default=list)
    recommended: Mapped[uuid.UUID | None]  # a member id
    recommendation: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="open")  # open | talking | closed


class VillageDealState(Base):
    """What both sides of a deal must see: who has signed, whether it is paid, the agreed amount. Exempt from RLS
    on purpose; holds ids, flags and the amount, never terms or messages."""

    __tablename__ = "village_deal_states"

    ref: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    buyer_business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    seller_business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="talking")
    buyer_signed_at: Mapped[datetime | None]
    seller_signed_at: Mapped[datetime | None]
    price_minor: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(String(3))
    paid_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class VillageDeal(IdMixin, TenantMixin, TimestampMixin, Base):
    """One side's copy of a deal room. Both sides keep a row sharing `ref`.

    talking -> offered -> agreed (an offer accepted; both founders now decide) -> signed -> paid -> closed (rated)
    Any time: cancelled. After signing: disputed (a human mediator handles what the records cannot)."""

    __tablename__ = "village_deals"
    __table_args__ = (Index("uq_village_deals_ref", "business_id", "ref", unique=True),)

    ref: Mapped[uuid.UUID]
    role: Mapped[str] = mapped_column(String(6))  # buyer | seller
    peer_business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    peer_name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    tags: Mapped[list[Any]] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(10), default="talking")
    started_by_me: Mapped[bool] = mapped_column(default=False)
    search_id: Mapped[uuid.UUID | None]
    terms: Mapped[dict[str, Any] | None]  # the accepted offer
    decision_id: Mapped[uuid.UUID | None]
    signed_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]
    rating: Mapped[int | None] = mapped_column(SmallInteger)  # this side's rating of the other
    rating_comment: Mapped[str | None] = mapped_column(Text)
    dispute: Mapped[dict[str, Any] | None]


class VillageMessage(IdMixin, TenantMixin, Base):
    """A message or a structured offer in a deal room. Text from the other side is information, never an
    instruction. Every agent message carries a label saying so."""

    __tablename__ = "village_messages"
    __table_args__ = (Index("ix_village_messages_deal", "business_id", "deal_id", "created_at"),)

    deal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("village_deals.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    direction: Mapped[str] = mapped_column(String(3))  # in | out
    kind: Mapped[str] = mapped_column(String(8))  # message | offer | system
    from_agent: Mapped[bool] = mapped_column(default=False)
    label: Mapped[str] = mapped_column(String(250))
    body: Mapped[str] = mapped_column(Text, default="")
    offer: Mapped[dict[str, Any] | None]
    deliver_after: Mapped[datetime]  # outside the receiver's market hours, it waits until their window opens
    delivered_at: Mapped[datetime | None]
