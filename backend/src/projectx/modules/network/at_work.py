"""What is going on with other businesses, for the live view."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.network.models import HandshakeMeeting
from projectx.modules.network.village_models import VillageDeal, VillageSearch
from projectx.spine.modules import WorkItem

EACH = 12
STEP = {
    "talking": "Talking about the terms",
    "offered": "An offer is on the table",
    "agreed": "Agreed, waiting for both to sign",
    "signed": "Signed, waiting for the payment",
    "paid": "Paid, the work is on",
    "disputed": "A person helps the two of you agree",
}


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    out: list[WorkItem] = []
    for d in await session.scalars(
        select(VillageDeal)
        .where(VillageDeal.business_id == business_id, VillageDeal.status.in_(tuple(STEP)))
        .order_by(VillageDeal.updated_at.desc())
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"village_deal:{d.id}",
                agent="network.village",
                title=f"{d.title}, with {d.peer_name}",
                plain="A deal with another business",
                step=STEP[d.status],
                waits=d.status in ("offered", "agreed", "signed"),
                at=d.updated_at,
                late=d.status == "disputed",
            )
        )
    for s in await session.scalars(
        select(VillageSearch)
        .where(VillageSearch.business_id == business_id, VillageSearch.status == "open")
        .order_by(VillageSearch.created_at.desc())
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"village_search:{s.id}",
                agent="network.village",
                title=s.need[:160],
                plain="A search for another business",
                step="The options wait for your pick",
                column="needs_you",
                at=s.created_at,
            )
        )
    for m in await session.scalars(
        select(HandshakeMeeting)
        .where(
            HandshakeMeeting.business_id == business_id,
            HandshakeMeeting.status.in_(("proposed", "booked")),
            HandshakeMeeting.starts_at > now,
        )
        .order_by(HandshakeMeeting.starts_at)
        .limit(EACH)
    ):
        booked = m.status == "booked"
        out.append(
            WorkItem(
                key=f"meeting:{m.id}",
                agent="network.handshake",
                title=m.title,
                plain="A meeting with another business",
                step="On both calendars" if booked else "Proposed, not booked yet",
                column="next",
                at=m.starts_at,
                when="starts",
            )
        )
    return out
