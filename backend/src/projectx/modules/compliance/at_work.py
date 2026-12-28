"""The days things have to be filed by, for the live view."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.compliance.service import ComplianceItem
from projectx.spine.modules import WorkItem

EACH = 15
AHEAD = timedelta(days=45)


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    today = now.date()
    return [
        WorkItem(
            key=f"compliance_item:{i.id}",
            agent="compliance.calendar",
            title=i.title,
            plain="Something to file",
            step={"due": "To be filed now", "missed": "The day has passed"}.get(i.status, "Comes up"),
            column="next" if i.status == "upcoming" else "needs_you",
            at=i.due_date,
            when="due",
            late=i.due_date < today,
        )
        for i in await session.scalars(
            select(ComplianceItem)
            .where(
                ComplianceItem.business_id == business_id,
                ComplianceItem.status.in_(("upcoming", "due", "missed")),
                ComplianceItem.due_date < today + AHEAD,
            )
            .order_by(ComplianceItem.due_date)
            .limit(EACH)
        )
    ]
