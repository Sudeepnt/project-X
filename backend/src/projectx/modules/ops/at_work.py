"""What support, delivery and customer care have going on now and next, for the live view."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.ops.delivery import PurchaseOrder, Vendor
from projectx.modules.ops.models import Project, Task, Ticket
from projectx.modules.ops.success import ArticleGap, CustomerHealth, CustomerOnboarding, Renewal
from projectx.spine.brain.words import count
from projectx.spine.modules import WorkItem
from projectx.spine.twin.models import Contact

EACH = 15
RENEWALS_AHEAD = timedelta(days=60)
KIND = {
    "question": "A customer's question",
    "problem": "A customer's problem",
    "feature": "A customer's wish",
    "bug": "A bug a customer found",
    "billing": "A customer's question about money",
}


def _who(name: str | None, company: str | None = None) -> str:
    return name or company or "A customer"


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    out: list[WorkItem] = []
    today = now.date()
    for t in await session.scalars(
        select(Ticket)
        .where(Ticket.business_id == business_id, Ticket.status == "open")
        .order_by(Ticket.sla_due_at.asc().nulls_last(), Ticket.created_at)
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"ticket:{t.id}",
                agent="ops.support",
                title=t.subject,
                plain=KIND.get(t.kind, "A customer's question"),
                step="Waits for an answer",
                column="needs_you",
                at=t.waiting_since or t.created_at,
                person_id=t.assignee_id,
                late=t.sla_due_at is not None and t.sla_due_at < now,
            )
        )
    for t in await session.scalars(
        select(Ticket)
        .where(Ticket.business_id == business_id, Ticket.status == "waiting")
        .order_by(Ticket.updated_at.desc())
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"ticket:{t.id}",
                agent="ops.support",
                title=t.subject,
                plain=KIND.get(t.kind, "A customer's question"),
                step="Answered, waiting for the customer",
                waits=True,
                at=t.last_message_at or t.updated_at,
                person_id=t.assignee_id,
            )
        )
    steps = await session.execute(
        select(Project, func.count(Task.id), func.count(Task.id).filter(Task.status == "done"))
        .outerjoin(Task, Task.project_id == Project.id)
        .where(Project.business_id == business_id, Project.status == "active")
        .group_by(Project.id)
        .order_by(Project.due_on.asc().nulls_last())
        .limit(EACH)
    )
    for p, of, done in steps.tuples():
        out.append(
            WorkItem(
                key=f"project:{p.id}",
                agent="ops.delivery",
                title=p.name,
                plain="Work for a client",
                step=f"{done} of {count(of, 'step', 'steps')} done" if of else "Started",
                at=p.due_on or p.started_on,
                when="due" if p.due_on else "since",
                done=done if of else None,
                of=of or None,
                late=p.due_on is not None and p.due_on < today,
            )
        )
    welcome = await session.execute(
        select(CustomerOnboarding, Contact.name, Contact.company)
        .outerjoin(Contact, Contact.id == CustomerOnboarding.contact_id)
        .where(CustomerOnboarding.business_id == business_id, CustomerOnboarding.status == "open")
        .order_by(CustomerOnboarding.started_on)
        .limit(EACH)
    )
    for o, name, company in welcome.tuples():
        done = sum(1 for s in o.steps if isinstance(s, dict) and s.get("done_at"))
        out.append(
            WorkItem(
                key=f"welcome:{o.id}",
                agent="success.onboarding",
                title=f"Welcoming {_who(name, company)}",
                plain="Welcoming a new customer",
                step=f"{done} of {count(len(o.steps), 'step', 'steps')} done" if o.steps else "Started",
                at=o.started_on,
                done=done if o.steps else None,
                of=len(o.steps) or None,
            )
        )
    leaving = await session.execute(
        select(CustomerHealth, Contact.name, Contact.company)
        .outerjoin(Contact, Contact.id == CustomerHealth.contact_id)
        .where(
            CustomerHealth.business_id == business_id, CustomerHealth.status == "active", CustomerHealth.band == "red"
        )
        .order_by(CustomerHealth.score)
        .limit(EACH)
    )
    for h, name, company in leaving.tuples():
        out.append(
            WorkItem(
                key=f"health:{h.id}",
                agent="success.health",
                title=f"{_who(name, company)} may leave",
                plain="A customer who may leave",
                step="Being watched",
                at=h.updated_at,
            )
        )
    renewals = await session.execute(
        select(Renewal, Contact.name, Contact.company)
        .outerjoin(Contact, Contact.id == Renewal.contact_id)
        .where(
            Renewal.business_id == business_id,
            Renewal.status == "open",
            Renewal.ends_on < today + RENEWALS_AHEAD,
        )
        .order_by(Renewal.ends_on)
        .limit(EACH)
    )
    for r, name, company in renewals.tuples():
        quoted = r.quote_id is not None
        out.append(
            WorkItem(
                key=f"renewal:{r.id}",
                agent="success.renewals",
                title=f"{_who(name, company)}'s contract ends",
                plain="A contract that ends soon",
                step="New quote sent, waiting for them" if quoted else "A new quote comes before it ends",
                waits=quoted,
                column="working" if quoted else "next",
                at=r.ends_on,
                when="due",
                late=r.ends_on < today,
            )
        )
    for g in await session.scalars(
        select(ArticleGap)
        .where(ArticleGap.business_id == business_id, ArticleGap.status == "open")
        .order_by(ArticleGap.tickets.desc())
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"article_gap:{g.id}",
                agent="success.knowledge",
                title=f"A help page about {g.topic}",
                plain="A help page that is missing",
                step=f"Asked {count(g.tickets, 'time', 'times')}, no page yet",
                column="next",
                at=g.created_at,
            )
        )
    orders = await session.execute(
        select(PurchaseOrder, Vendor.name)
        .outerjoin(Vendor, Vendor.id == PurchaseOrder.vendor_id)
        .where(PurchaseOrder.business_id == business_id, PurchaseOrder.status == "sent")
        .order_by(PurchaseOrder.due_on)
        .limit(EACH)
    )
    for order, vendor in orders.tuples():
        out.append(
            WorkItem(
                key=f"purchase_order:{order.id}",
                agent="ops.vendors",
                title=f"{order.number} from {vendor or 'a supplier'}",
                plain="An order with a supplier",
                step="Waiting for delivery",
                waits=True,
                at=order.due_on,
                when="due",
                late=order.due_on < today,
            )
        )
    return out
