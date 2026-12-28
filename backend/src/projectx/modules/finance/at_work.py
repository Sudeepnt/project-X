"""What the money side has going on now and next, for the live view."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.finance.bank import BankTransaction
from projectx.modules.finance.models import Bill, Invoice, TaxFiling
from projectx.modules.finance.selling import Quote
from projectx.spine.brain.words import count
from projectx.spine.modules import WorkItem
from projectx.spine.twin.models import Contact

EACH = 12
BILLS_AHEAD = timedelta(days=21)


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    out: list[WorkItem] = []
    today = now.date()
    late = await session.execute(
        select(Invoice, Contact.name, Contact.company)
        .outerjoin(Contact, Contact.id == Invoice.contact_id)
        .where(
            Invoice.business_id == business_id,
            Invoice.status.in_(("sent", "partially_paid", "overdue")),
            Invoice.due_date < today,
        )
        .order_by(Invoice.due_date)
        .limit(EACH)
    )
    for i, name, company in late.tuples():
        reminded = len(i.reminders_sent)
        out.append(
            WorkItem(
                key=f"invoice:{i.id}",
                agent="finance.collections",
                title=f"{i.number}, {company or name or 'a customer'}",
                plain="A late invoice",
                step="Handed to the legal side"
                if i.escalated_at
                else f"Reminded {count(reminded, 'time', 'times')}"
                if reminded
                else "Late, the first reminder comes next",
                at=i.due_date,
                when="due",
                late=True,
            )
        )
    waiting, soonest = (
        await session.execute(
            select(func.count(), func.min(Invoice.due_date)).where(
                Invoice.business_id == business_id,
                Invoice.status.in_(("sent", "partially_paid")),
                Invoice.due_date >= today,
            )
        )
    ).one()
    if waiting:
        out.append(
            WorkItem(
                key="invoices:open",
                agent="finance.collections",
                title=f"{count(waiting, 'invoice', 'invoices')} not due yet",
                plain="Invoices that are not due yet",
                step="Watched until they are paid",
                column="next",
                at=soonest,
                when="due",
            )
        )
    quotes = await session.execute(
        select(Quote, Contact.name, Contact.company)
        .outerjoin(Contact, Contact.id == Quote.contact_id)
        .where(Quote.business_id == business_id, Quote.status == "sent")
        .order_by(Quote.valid_until)
        .limit(EACH)
    )
    for q, name, company in quotes.tuples():
        out.append(
            WorkItem(
                key=f"quote:{q.id}",
                agent="finance.quotes",
                title=f"{q.number}, {company or name or 'a customer'}",
                plain="A quote",
                step="Sent, waiting for their answer",
                waits=True,
                at=q.valid_until,
                when="due",
                late=q.valid_until < today,
            )
        )
    for b in await session.scalars(
        select(Bill)
        .where(
            Bill.business_id == business_id,
            Bill.status.in_(("open", "approved")),
            Bill.due_date < today + BILLS_AHEAD,
            *(() if private else (Bill.category != "payroll",)),
        )
        .order_by(Bill.due_date)
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"bill:{b.id}",
                agent="finance.payables",
                title=f"Bill from {b.supplier}",
                plain="A bill to pay",
                step="Approved, to be paid" if b.status == "approved" else "To be paid",
                column="working" if b.status == "approved" else "next",
                at=b.due_date,
                when="due",
                late=b.due_date < today,
            )
        )
    for f in await session.scalars(
        select(TaxFiling)
        .where(TaxFiling.business_id == business_id, TaxFiling.status == "ready")
        .order_by(TaxFiling.due_date)
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"tax_filing:{f.id}",
                agent="finance.tax",
                title=f"{f.tax_name} return",
                plain="A tax return",
                step="Worked out, ready to be filed",
                column="needs_you",
                at=f.due_date,
                when="due",
                late=f.due_date < today,
            )
        )
    lines, oldest = (
        await session.execute(
            select(func.count(), func.min(BankTransaction.posted_on)).where(
                BankTransaction.business_id == business_id, BankTransaction.status == "unmatched"
            )
        )
    ).one()
    if lines:
        out.append(
            WorkItem(
                key="bank:unmatched",
                agent="finance.books",
                title=f"{count(lines, 'bank line', 'bank lines')} to match",
                plain="Bank lines to match",
                step="Looking for what each one paid",
                at=oldest,
            )
        )
    return out
