"""What the planning side and the simulation have going on now and next, for the live view."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.strategy.models import DemandCheck, Objective, RiskEntry, SimQuestion
from projectx.modules.strategy.steering import PriceTest
from projectx.spine.modules import WorkItem

EACH = 12
STUCK = timedelta(hours=2)  # a question that never got an answer is not work going on


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    out: list[WorkItem] = []
    today = now.date()
    for q in await session.scalars(
        select(SimQuestion)
        .where(
            SimQuestion.business_id == business_id,
            SimQuestion.status.in_(("queued", "running")),
            SimQuestion.created_at > now - STUCK,
        )
        .order_by(SimQuestion.created_at)
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"question:{q.id}",
                agent="strategy.scenarios",
                title=q.text[:160] or "A what-if",
                plain="A what-if question",
                step="Running the simulation" if q.status == "running" else "In line for the simulation",
                column="working" if q.status == "running" else "next",
                at=q.created_at,
            )
        )
    for o in await session.scalars(
        select(Objective)
        .where(Objective.business_id == business_id, Objective.status == "active")
        .order_by(Objective.due_date)
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"objective:{o.id}",
                agent="strategy.review",
                title=o.title,
                plain="A target",
                step="The number behind it is checked every day",
                waits=True,
                at=o.due_date,
                when="due",
                late=o.due_date < today,
            )
        )
    for d in await session.scalars(
        select(DemandCheck)
        .where(DemandCheck.business_id == business_id, DemandCheck.status == "running")
        .order_by(DemandCheck.deadline)
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"demand:{d.id}",
                agent="strategy.demand",
                title=d.idea,
                plain="A test of whether people want something",
                step="Counting who signs up",
                waits=True,
                at=d.deadline,
                when="due",
            )
        )
    for t in await session.scalars(
        select(PriceTest).where(PriceTest.business_id == business_id, PriceTest.status == "running").limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"price_test:{t.id}",
                agent="strategy.pricing",
                title=f"A new price for {t.line}",
                plain="A price test",
                step="Comparing it with the price now",
                at=t.created_at,
            )
        )
    for r in await session.scalars(
        select(RiskEntry)
        .where(RiskEntry.business_id == business_id, RiskEntry.status == "mitigating")
        .order_by((RiskEntry.likelihood * RiskEntry.impact).desc())
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"risk:{r.id}",
                agent="strategy.risks",
                title=r.title,
                plain="A risk",
                step=r.mitigation[:120] or "Being dealt with",
                private_step=True,
                at=r.first_seen,
                person_id=r.owner_user_id,
            )
        )
    return out
