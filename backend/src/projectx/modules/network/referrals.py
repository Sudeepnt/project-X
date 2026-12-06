"""Referrals and reputation in the village (blueprint §6, network: "business profile; matching; deal room;
referrals and reputation"; graded by deals closed between members and value per member).

- Referrals. A listed member introduces one member to another it knows. The one introduced to decides: yes opens
  a shortlist of that single introduced member, so a deal room can start from it (the usual three-option rule is
  for searches; an introduction is a named choice, made by a person). When the two later get a paid deal, the
  referral counts as converted and the member who made it hears about it. Nothing about the deal is shared with
  the referrer beyond that it happened.
- Reputation. One view per member read from records only: paid deals, rating, disputes, introductions made and how
  many turned into paid deals, and a 0-100 score from those. Ratings exist only after paid deals, so the score
  can't be bought with talk.

The referral table holds three business ids, a note and a status. It has no ``business_id`` column on purpose: all
three businesses read it, like the deal state table.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text, func, or_, select
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TimestampMixin
from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business

from .village import _clean, _rating
from .village_models import VillageDeal, VillageDealState, VillageMember, VillageSearch

AGENT = Actor.agent("network.referrals")


class VillageReferral(IdMixin, TimestampMixin, Base):
    __tablename__ = "village_referrals"
    __table_args__ = (Index("ix_village_referrals_pair", "to_business_id", "introduced_business_id"),)

    referrer_business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    to_business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    introduced_business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="sent")  # sent | accepted | declined | converted
    responded_at: Mapped[datetime | None]
    converted_at: Mapped[datetime | None]


class ReferralEvent(EventData):
    referral_id: str
    status: str


register_event(
    "network.referral.changed", "An introduction between members was made, answered or paid off", ReferralEvent
)


async def _member(session: Any, member_id: uuid.UUID) -> VillageMember:
    m: VillageMember | None = await session.get(VillageMember, member_id)
    if m is None or m.status != "listed" or m.verification != "verified":
        raise NotFound("That member isn't listed")
    return m


async def _tell(services: Services, business_id: uuid.UUID, referral_id: uuid.UUID, status: str, title: str) -> None:
    from projectx.spine.notifications.service import notify

    async with services.db.tenant(business_id) as session:
        await append(
            session,
            business_id=business_id,
            type="network.referral.changed",
            actor=AGENT,
            subject=("referral", referral_id),
            data={"referral_id": str(referral_id), "status": status},
        )
        await notify(session, business_id, kind="network.referral", title=title, link="/network/referrals")


async def introduce(
    services: Services, referrer: Business, *, to_member_id: uuid.UUID, introduced_member_id: uuid.UUID, note: str
) -> VillageReferral:
    if to_member_id == introduced_member_id:
        raise ValidationFailed("Introduce two different members")
    async with services.db.session() as session:
        mine = await session.scalar(select(VillageMember).where(VillageMember.business_id == referrer.id))
        if mine is None or mine.verification != "verified":
            raise Forbidden("Only verified members can introduce others", code="not_verified")
        to = await _member(session, to_member_id)
        intro = await _member(session, introduced_member_id)
        if referrer.id in (to.business_id, intro.business_id):
            raise ValidationFailed("Introductions are between two other members")
        open_one = await session.scalar(
            select(VillageReferral.id).where(
                VillageReferral.to_business_id == to.business_id,
                VillageReferral.introduced_business_id == intro.business_id,
                VillageReferral.status.in_(("sent", "accepted")),
            )
        )
        if open_one:
            raise Conflict("These two have already been introduced")
        r = VillageReferral(
            referrer_business_id=referrer.id,
            to_business_id=to.business_id,
            introduced_business_id=intro.business_id,
            note=_clean(note, 1000),
        )
        session.add(r)
        await session.flush()
        session.expunge(r)
        to_bid, mine_name, intro_name = to.business_id, mine.name, intro.name
    await _tell(services, referrer.id, r.id, "sent", f"You introduced {intro_name}")
    await _tell(services, to_bid, r.id, "sent", f"{mine_name} introduced you to {intro_name}")
    return r


async def respond(services: Services, business: Business, referral_id: uuid.UUID, *, accept: bool) -> dict[str, Any]:
    async with services.db.session() as session:
        r = await session.get(VillageReferral, referral_id, with_for_update=True)
        if r is None or r.to_business_id != business.id:
            raise NotFound("Introduction not found")
        if r.status != "sent":
            raise Conflict(f"Already {r.status}")
        r.status, r.responded_at = ("accepted" if accept else "declined"), utcnow()
        intro = await session.scalar(select(VillageMember).where(VillageMember.business_id == r.introduced_business_id))
        to = await session.scalar(select(VillageMember).where(VillageMember.business_id == business.id))
        referrer_id, introduced_id = r.referrer_business_id, r.introduced_business_id
    search_id = None
    if accept and intro is not None:
        sells = {str(x).lower() for x in intro.sells}
        needs = {str(x).lower() for x in (to.needs if to else [])}
        async with services.db.tenant(business.id) as session:
            s = VillageSearch(
                business_id=business.id,
                mode="buy" if sells & needs or not to else "sell",
                need=_clean(f"Introduced: {intro.name}", 500),
                tags=sorted(sells & needs),
                options=[
                    {
                        "member_id": str(intro.id),
                        "name": intro.name,
                        "summary": intro.summary,
                        "sells": intro.sells,
                        "needs": intro.needs,
                        "regions": intro.regions,
                        "matched": sorted(sells & needs),
                        "paid_deals": intro.deals_paid,
                        "rating": _rating(intro),
                        "introduced": True,
                    }
                ],
                recommendation="A member you trust introduced them. It's one named option, not a comparison.",
            )
            session.add(s)
            await session.flush()
            search_id = s.id
        name = to.name if to else "They"
        await _tell(
            services, introduced_id, referral_id, "accepted", f"{name} would like to talk, after an introduction"
        )
    await _tell(
        services,
        referrer_id,
        referral_id,
        "accepted" if accept else "declined",
        "Your introduction was " + ("taken up" if accept else "declined"),
    )
    return {"status": "accepted" if accept else "declined", "search_id": str(search_id) if search_id else None}


@on("network.village.deal", "network.referral_converted", when=lambda d: d.get("step") == "paid")
async def on_paid(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        d = await session.scalar(select(VillageDeal).where(VillageDeal.ref == uuid.UUID(ctx.data["ref"])))
        if d is None:
            return None
        peer = d.peer_business_id
    async with ctx.services.db.session() as session:
        r = await session.scalar(
            select(VillageReferral)
            .where(
                VillageReferral.status == "accepted",
                or_(
                    (VillageReferral.to_business_id == ctx.business_id)
                    & (VillageReferral.introduced_business_id == peer),
                    (VillageReferral.to_business_id == peer)
                    & (VillageReferral.introduced_business_id == ctx.business_id),
                ),
            )
            .with_for_update()
        )
        if r is None:
            return None
        r.status, r.converted_at = "converted", utcnow()
        rid, referrer = r.id, r.referrer_business_id
    await _tell(ctx.services, referrer, rid, "converted", "An introduction you made led to a paid deal")
    return {"converted": str(rid)}


async def mine(services: Services, business_id: uuid.UUID) -> list[dict[str, Any]]:
    async with services.db.session() as session:
        rows = list(
            (
                await session.execute(
                    select(VillageReferral)
                    .where(
                        or_(
                            VillageReferral.referrer_business_id == business_id,
                            VillageReferral.to_business_id == business_id,
                            VillageReferral.introduced_business_id == business_id,
                        )
                    )
                    .order_by(VillageReferral.created_at.desc())
                )
            ).scalars()
        )
        names = {
            m.business_id: m.name
            for m in (
                await session.execute(
                    select(VillageMember).where(
                        VillageMember.business_id.in_(
                            {
                                x
                                for r in rows
                                for x in (r.referrer_business_id, r.to_business_id, r.introduced_business_id)
                            }
                        )
                    )
                )
            ).scalars()
        }
    out = []
    for r in rows:
        role = (
            "referrer"
            if r.referrer_business_id == business_id
            else "to"
            if r.to_business_id == business_id
            else "introduced"
        )
        out.append(
            {
                "id": str(r.id),
                "role": role,
                "status": r.status,
                "referrer": names.get(r.referrer_business_id),
                "to": names.get(r.to_business_id),
                "introduced": names.get(r.introduced_business_id),
                "note": r.note if role == "to" else None,  # the note was written for the one introduced to
                "created_at": r.created_at.isoformat(),
            }
        )
    return out


async def reputation(services: Services, member_id: uuid.UUID) -> dict[str, Any]:
    async with services.db.session() as session:
        m = await session.get(VillageMember, member_id)
        if m is None or m.status == "draft":
            raise NotFound("Member not found")
        disputes = int(
            await session.scalar(
                select(func.count())
                .select_from(VillageDealState)
                .where(
                    VillageDealState.status == "disputed",
                    or_(
                        VillageDealState.buyer_business_id == m.business_id,
                        VillageDealState.seller_business_id == m.business_id,
                    ),
                )
            )
            or 0
        )
        made = int(
            await session.scalar(
                select(func.count())
                .select_from(VillageReferral)
                .where(VillageReferral.referrer_business_id == m.business_id)
            )
            or 0
        )
        converted = int(
            await session.scalar(
                select(func.count())
                .select_from(VillageReferral)
                .where(VillageReferral.referrer_business_id == m.business_id, VillageReferral.status == "converted")
            )
            or 0
        )
    rating = _rating(m)
    score = (
        50 * min(m.deals_paid, 20) / 20
        + 30 * ((rating or 3.0) - 1) / 4 * (1 if m.rating_count else 0.5)
        + 10 * min(converted, 5) / 5
        + (10 if m.verification == "verified" else 0)
        - 15 * min(disputes, 3)
    )
    return {
        "member_id": str(m.id),
        "name": m.name,
        "verified": m.verification == "verified",
        "paid_deals": m.deals_paid,
        "rating": rating,
        "ratings": m.rating_count,
        "disputes": disputes,
        "introductions_made": made,
        "introductions_converted": converted,
        "score": max(0, min(100, round(score))),
    }
