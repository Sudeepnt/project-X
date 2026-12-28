"""What the website and product side has going on now and next, for the live view."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.product.models import Item, Site
from projectx.modules.product.reliability import BugInfo, Monitor
from projectx.spine.brain.words import count
from projectx.spine.modules import WorkItem

EACH = 12


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    out: list[WorkItem] = []
    today = now.date()
    for m in await session.scalars(
        select(Monitor)
        .where(Monitor.business_id == business_id, Monitor.active.is_(True), Monitor.status == "down")
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"monitor:{m.id}",
                agent="product.monitoring",
                title=f"{m.name} does not answer",
                plain="A website that does not answer",
                step="Tried again every few minutes",
                at=m.down_since,
                late=True,
            )
        )
    up, looked = (
        await session.execute(
            select(func.count(), func.max(Monitor.last_checked_at)).where(
                Monitor.business_id == business_id, Monitor.active.is_(True), Monitor.status == "up"
            )
        )
    ).one()
    if up:
        out.append(
            WorkItem(
                key="monitors:up",
                agent="product.monitoring",
                title=f"{count(up, 'address answers', 'addresses answer')}",
                plain="Websites that answer",
                step="Watched day and night",
                at=looked,
            )
        )
    items = await session.execute(
        select(Item, BugInfo.fix_by)
        .outerjoin(BugInfo, BugInfo.item_id == Item.id)
        .where(Item.business_id == business_id, Item.status.in_(("building", "planned")))
        .order_by(Item.score.desc())
        .limit(EACH)
    )
    for i, fix_by in items.tuples():
        building = i.status == "building"
        out.append(
            WorkItem(
                key=f"item:{i.id}",
                agent="product.bugs" if i.kind == "bug" else "product",
                title=i.title,
                plain="A bug to fix" if i.kind == "bug" else "Something to build",
                step="Being built" if building else "Planned",
                column="working" if building else "next",
                at=fix_by or i.updated_at,
                when="due" if fix_by else "since",
                late=fix_by is not None and fix_by < today,
            )
        )
    for s in await session.scalars(
        select(Site).where(Site.business_id == business_id, Site.status.in_(("draft", "publishing"))).limit(EACH)
    ):
        going = s.status == "publishing"
        out.append(
            WorkItem(
                key=f"site:{s.id}",
                agent="product.website",
                title=s.name,
                plain="A website",
                step="Going live" if going else "A draft, not live yet",
                at=s.updated_at,
            )
        )
    return out
