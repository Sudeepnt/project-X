"""Billing beyond the invoice (blueprint §6 finance: "quotes to invoices, credit notes and refunds, usage billing").

- Quotes. A quote is sent (a person approves, like an invoice) with a link the customer opens to accept or decline.
  Accepting drafts the invoice from the same lines and proposes sending it. Unanswered quotes expire.
- Credit notes. A credit against an open invoice settles that much of it. A credit on money already received becomes
  a refund: a bill to the customer paid through payables, so the money out still asks first.
- Usage billing. Metered usage is recorded as it happens (idempotent per key); on the 1st each customer's usage for
  last month, minus any included units, becomes an invoice proposed for sending.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, Text, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel import keys, words
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow
from projectx.modules.finance import books
from projectx.modules.finance.models import Invoice
from projectx.modules.finance.service import (
    create_invoice,
    propose_send,
    tax_of,
)
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact

AGENT = Actor.agent("finance")

SEND_QUOTE = register_action(
    ActionType(
        key="finance.send_quote",
        module="finance",
        pack="finance.quotes",
        title="Send a quote",
        yes="Approve and send",
        description="Email a quote with a link to accept or decline.",
        default_level=Level.ASK_FIRST,
        max_level=Level.RUN,
        reversible=True,
        undo="Withdraw the quote; the link stops working.",
    )
)
ISSUE_CREDIT = register_action(
    ActionType(
        key="finance.issue_credit_note",
        module="finance",
        pack="finance.credits",
        title="Issue a credit note",
        yes="Approve and issue",
        description="Credit part or all of an invoice; money already received is refunded through payables.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
    )
)


class Quote(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_quotes"
    __table_args__ = (Index("uq_fin_quote_number", "business_id", "number", unique=True),)

    number: Mapped[str] = mapped_column(String(30))
    contact_id: Mapped[uuid.UUID | None]
    deal_id: Mapped[uuid.UUID | None]
    currency: Mapped[str] = mapped_column(String(3))
    lines: Mapped[list[Any]] = mapped_column(default=list)
    subtotal_minor: Mapped[int] = mapped_column(default=0)
    tax_minor: Mapped[int] = mapped_column(default=0)
    total_minor: Mapped[int] = mapped_column(default=0)
    valid_until: Mapped[date] = mapped_column(Date)
    # draft | sent | accepted | declined | expired | withdrawn
    status: Mapped[str] = mapped_column(String(10), default="draft")
    notes: Mapped[str] = mapped_column(Text, default="")
    decision_id: Mapped[uuid.UUID | None]
    invoice_id: Mapped[uuid.UUID | None]
    answered_at: Mapped[datetime | None]
    decline_reason: Mapped[str | None] = mapped_column(String(500))


class CreditNote(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_credit_notes"
    __table_args__ = (Index("uq_fin_credit_number", "business_id", "number", unique=True),)

    number: Mapped[str] = mapped_column(String(30))
    invoice_id: Mapped[uuid.UUID]
    amount_minor: Mapped[int]  # tax included
    tax_minor: Mapped[int] = mapped_column(default=0)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | issued
    credited_minor: Mapped[int] = mapped_column(default=0)  # against the open balance
    refund_minor: Mapped[int] = mapped_column(default=0)  # paid back to the customer
    refund_bill_id: Mapped[uuid.UUID | None]
    decision_id: Mapped[uuid.UUID | None]


class UsageMeter(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_usage_meters"
    __table_args__ = (Index("uq_fin_meter_key", "business_id", "key", unique=True),)

    key: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(30), default="unit")
    unit_price_minor: Mapped[int]
    included_units: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(10), default="active")


class UsageRecord(IdMixin, TenantMixin, Base):
    __tablename__ = "fin_usage_records"
    __table_args__ = (
        Index("uq_fin_usage_key", "business_id", "meter_id", "idempotency_key", unique=True),
        Index("ix_fin_usage_period", "business_id", "meter_id", "contact_id", "occurred_on"),
    )

    meter_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID]
    quantity: Mapped[int]
    occurred_on: Mapped[date] = mapped_column(Date)
    idempotency_key: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class QuoteEvent(EventData):
    quote_id: str
    status: str
    total_minor: int
    currency: str


class CreditEvent(EventData):
    credit_note_id: str
    invoice_id: str
    credited_minor: int
    refund_minor: int
    currency: str


class UsageEvent(EventData):
    meter_id: str
    period: str
    invoices: int


for _k, _d in (
    ("finance.quote.sent", "A quote was sent to a customer"),
    ("finance.quote.accepted", "A customer accepted a quote; its invoice was drafted"),
    ("finance.quote.declined", "A customer declined a quote"),
    ("finance.quote.expired", "A quote passed its date unanswered"),
    ("finance.quote.withdrawn", "A quote was taken back before the customer answered"),
):
    register_event(_k, _d, QuoteEvent)
register_event("finance.credit_note.issued", "A credit note was issued against an invoice", CreditEvent)
register_event("finance.usage.billed", "Last month's metered usage was invoiced", UsageEvent)


async def _number(session: AsyncSession, model: Any, prefix: str) -> str:
    n = int(await session.scalar(select(func.count()).select_from(model)) or 0) + 1
    while await session.scalar(select(model.id).where(model.number == f"{prefix}{n:05d}")):
        n += 1
    return f"{prefix}{n:05d}"


async def _quote_event(session: AsyncSession, business_id: uuid.UUID, type_: str, q: Quote, actor: Actor) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=actor,
        subject=("quote", q.id),
        data={"quote_id": str(q.id), "status": q.status, "total_minor": q.total_minor, "currency": q.currency},
    )


# ---------------------------------------------------------------- quotes


async def create_quote(
    session: AsyncSession,
    business: Business,
    *,
    lines: list[dict[str, Any]],
    contact_id: uuid.UUID | None,
    deal_id: uuid.UUID | None = None,
    valid_days: int = 30,
    notes: str = "",
    currency: str | None = None,
) -> Quote:
    settings = await books.setup(session, business)
    clean: list[dict[str, Any]] = []
    for line in lines:
        qty, unit = int(line.get("quantity", 1)), int(line["unit_minor"])
        if qty <= 0 or unit < 0:
            raise ValidationFailed("Quantities are positive and prices are not negative")
        clean.append(
            {
                "description": str(line["description"])[:300],
                "quantity": qty,
                "unit_minor": unit,
                "amount_minor": qty * unit,
            }
        )
    subtotal = sum(int(x["amount_minor"]) for x in clean)
    if subtotal <= 0:
        raise ValidationFailed("A quote needs a positive amount")
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"quote-no:{business.id}"))))
    tax = tax_of(subtotal, settings.tax_rate_bp)
    q = Quote(
        business_id=business.id,
        number=await _number(session, Quote, "Q-"),
        contact_id=contact_id,
        deal_id=deal_id,
        currency=currency or business.currency,
        lines=clean,
        subtotal_minor=subtotal,
        tax_minor=tax,
        total_minor=subtotal + tax,
        valid_until=today_in(business.timezone) + timedelta(days=valid_days),
        notes=notes,
    )
    session.add(q)
    await session.flush()
    await propose_quote(session, business, q, why="A quote was asked for.")
    return q


async def propose_quote(session: AsyncSession, business: Business, q: Quote, *, why: str) -> uuid.UUID | None:
    """Ask for a yes to send this quote (the card). Also how a quote whose card was turned down is asked again."""
    out = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=SEND_QUOTE.key,
            title=f"Send quote {q.number} for {format_money(q.total_minor, q.currency)}",
            payload={"quote_id": str(q.id)},
            value_minor=q.total_minor,
            currency=q.currency,
            preview={"quote": quote_view(q)},
            why_now=why,
            if_no="The quote stays a draft.",
            subject=("quote", q.id),
            requested_by="pack:finance.quotes",
            priority=30,
        ),
    )
    q.decision_id = out.decision_id or q.decision_id
    return out.decision_id


def quote_url(services: Services, business_id: uuid.UUID, quote_id: uuid.UUID) -> str:
    from projectx.modules.finance.payments import _sign

    token = _sign(keys.signing(services.settings, "link"), "quote", business_id, quote_id)
    # A page of the web app, like the pages a customer lands on after paying: not an address of the API.
    return f"{services.settings.web_url}/quote/{token}"


def quote_ids(services: Services, token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    from projectx.modules.finance.payments import _unsign

    return _unsign(keys.checking(services.settings, "link"), "quote", token)


@executor(SEND_QUOTE.key)
async def _send_quote(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        q = await session.get(Quote, uuid.UUID(ctx.payload["quote_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if q is None or business is None:
            raise NotFound("Quote not found")
        if q.status != "draft":
            return ExecutionResult(data={"quote_id": str(q.id), "already": q.status})
        q.status = "sent"
        contact = await session.get(Contact, q.contact_id) if q.contact_id else None
        if contact and contact.email and not contact.erased_at:
            link = quote_url(ctx.services, ctx.business_id, q.id)
            lines = "\n".join(
                f"- {x['description']} x{x['quantity']}: {format_money(x['amount_minor'], q.currency)}" for x in q.lines
            )
            text = (
                f"Hello {contact.name or ''},\n\nHere is quote {q.number} from {business.name}:\n{lines}\n"
                f"Total: {format_money(q.total_minor, q.currency)} (valid until {q.valid_until:%d %b %Y}).\n\n"
                f"Accept or decline: {link}\n"
            )
            await queue_email(
                session,
                to=contact.email,
                subject=f"Quote {q.number} from {business.name}",
                html=text.replace("\n", "<br>"),
                text=text,
                business_id=business.id,
            )
        await _quote_event(session, business.id, "finance.quote.sent", q, AGENT)
        return ExecutionResult(data={"quote_id": str(q.id)}, summary=f"Sent {q.number}.")


async def answer_quote(
    services: Services, business_id: uuid.UUID, quote_id: uuid.UUID, *, accept: bool, reason: str | None = None
) -> Quote:
    async with services.db.tenant(business_id) as session:
        q = await session.get(Quote, quote_id, with_for_update=True)
        business = await session.get(Business, business_id)
        if q is None or business is None:
            raise NotFound("Quote not found")
        if q.status != "sent":
            raise Conflict(f"This quote is {q.status}")
        if q.valid_until < today_in(business.timezone):
            raise Conflict("This quote has expired")
        q.answered_at = utcnow()
        customer = Actor.system("customer")
        if not accept:
            q.status, q.decline_reason = "declined", (reason or "")[:500] or None
            await _quote_event(session, business_id, "finance.quote.declined", q, customer)
            return q
        q.status = "accepted"
        inv, _ = await create_invoice(
            session,
            business,
            source_key=f"quote:{q.id}",
            lines=[
                {"description": x["description"], "quantity": x["quantity"], "unit_minor": x["unit_minor"]}
                for x in q.lines
            ],
            currency=q.currency,
            contact_id=q.contact_id,
            deal_id=q.deal_id,
            notes=f"From quote {q.number}",
        )
        q.invoice_id = inv.id
        await propose_send(session, business, inv, why=f"The customer accepted quote {q.number}.")
        await _quote_event(session, business_id, "finance.quote.accepted", q, customer)
        return q


async def expire_quotes(session: AsyncSession, business: Business, today: date) -> int:
    rows = list(
        (
            await session.execute(
                select(Quote).where(Quote.status == "sent", Quote.valid_until < today).with_for_update()
            )
        ).scalars()
    )
    for q in rows:
        q.status = "expired"
        await _quote_event(session, business.id, "finance.quote.expired", q, AGENT)
    return len(rows)


# ---------------------------------------------------------------- credit notes and refunds


async def credit_room(session: AsyncSession, inv: Invoice) -> int:
    """How much of an invoice can still be credited: its total, less the credits given and those waiting for a yes.
    A credit that was turned down takes up no room."""
    from projectx.modules.finance import lookups

    notes = list((await session.execute(select(CreditNote).where(CreditNote.invoice_id == inv.id))).scalars())
    waiting = await lookups.waiting_cards(session, "credit_note", [n.id for n in notes])
    taken = sum(n.amount_minor for n in notes if n.status == "issued" or n.id in waiting)
    return max(0, inv.total_minor - taken)


async def propose_credit(
    session: AsyncSession, business: Business, invoice_id: uuid.UUID, *, amount_minor: int, reason: str
) -> CreditNote:
    inv = await session.get(Invoice, invoice_id)
    if inv is None or inv.status in ("draft", "void"):
        raise NotFound("Only a sent invoice can be credited")
    room = await credit_room(session, inv)
    if amount_minor <= 0 or amount_minor > room:
        raise ValidationFailed(f"Credit between 1 and {format_money(room, inv.currency)} (what's not credited yet)")
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"credit-no:{business.id}"))))
    note = CreditNote(
        business_id=business.id,
        number=await _number(session, CreditNote, "CN-"),
        invoice_id=inv.id,
        amount_minor=amount_minor,
        tax_minor=amount_minor * inv.tax_minor // inv.total_minor if inv.total_minor else 0,
        reason=reason[:500],
    )
    session.add(note)
    await session.flush()
    out = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=ISSUE_CREDIT.key,
            title=f"Credit {format_money(amount_minor, inv.currency)} on {inv.number}",
            summary=reason[:300],
            payload={"credit_note_id": str(note.id)},
            amount_minor=amount_minor,
            currency=inv.currency,
            why_now="A credit was asked for.",
            if_no="The invoice stays as it is.",
            subject=("credit_note", note.id),
            requested_by="pack:finance.credits",
            priority=25,
        ),
    )
    note.decision_id = out.decision_id
    return note


@executor(ISSUE_CREDIT.key)
async def _issue_credit(ctx: ExecutionContext) -> ExecutionResult:
    from projectx.modules.finance.collect import refund_way
    from projectx.modules.finance.service import book_bill, propose_payment

    async with ctx.services.db.tenant(ctx.business_id) as session:
        note = await session.get(CreditNote, uuid.UUID(ctx.payload["credit_note_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if note is None or business is None:
            raise NotFound("Credit note not found")
        if note.status == "issued":
            return ExecutionResult(data={"credit_note_id": str(note.id), "already": True})
        inv = await session.get(Invoice, note.invoice_id, with_for_update=True)
        assert inv is not None
        day = await books.open_day(session, business, today_in(business.timezone))
        open_balance = max(0, inv.total_minor - inv.paid_minor)
        credit = min(note.amount_minor, open_balance)
        refund = note.amount_minor - credit
        tax_credit = note.tax_minor * credit // note.amount_minor
        if credit:
            await books.post(
                session,
                business.id,
                entry_date=day,
                memo=f"Credit note {note.number} on {inv.number}",
                source=("credit_note", note.id, "credit"),
                currency=inv.currency,
                lines=[(books.REVENUE, credit - tax_credit, 0), (books.TAX, tax_credit, 0), (books.AR, 0, credit)],
            )
            inv.paid_minor += credit  # settled by credit
            if inv.paid_minor >= inv.total_minor:
                inv.status, inv.paid_at = "paid", utcnow()
            else:
                inv.status = "partially_paid"
        if refund:
            contact = await session.get(Contact, inv.contact_id) if inv.contact_id else None
            bill, _ = await book_bill(
                session,
                business,
                source_key=f"refund:{note.id}",
                supplier=f"Refund to {(contact.name or contact.company) if contact else 'customer'}",
                category="refund",
                expense_account=books.REVENUE,
                amount_minor=refund,
                currency=inv.currency,
                due_date=day + timedelta(days=7),
            )
            tax_refund = note.tax_minor - tax_credit
            if tax_refund:  # the tax part comes off tax payable, not revenue
                await books.post(
                    session,
                    business.id,
                    entry_date=day,
                    memo=f"Tax on refund {note.number}",
                    source=("credit_note", note.id, "tax"),
                    currency=inv.currency,
                    lines=[(books.TAX, tax_refund, 0), (books.REVENUE, 0, tax_refund)],
                )
            note.refund_bill_id = bill.id
            way = await refund_way(session, inv.id, refund)
            sent = f"It goes back by itself through {way}, the way they paid." if way else "Send it from your bank."
            await propose_payment(session, business, bill, why=f"Refund on credit note {note.number}. {sent}")
        note.status, note.credited_minor, note.refund_minor = "issued", credit, refund
        await append(
            session,
            business_id=business.id,
            type="finance.credit_note.issued",
            actor=AGENT,
            subject=("credit_note", note.id),
            data={
                "credit_note_id": str(note.id),
                "invoice_id": str(inv.id),
                "credited_minor": credit,
                "refund_minor": refund,
                "currency": inv.currency,
            },
        )
        return ExecutionResult(
            data={"credit_note_id": str(note.id), "credited_minor": credit, "refund_minor": refund},
            summary=f"Issued {note.number}.",
        )


# ---------------------------------------------------------------- usage billing


async def record_usage(
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    meter_key: str,
    contact_id: uuid.UUID,
    quantity: int,
    occurred_on: date,
    idempotency_key: str,
) -> bool:
    meter = await session.scalar(select(UsageMeter).where(UsageMeter.key == meter_key, UsageMeter.status == "active"))
    if meter is None:
        raise NotFound("No such meter")
    if quantity <= 0:
        raise ValidationFailed("Quantity must be more than zero")
    res = await session.execute(
        insert(UsageRecord)
        .values(
            id=uuid.uuid4(),
            business_id=business_id,
            meter_id=meter.id,
            contact_id=contact_id,
            quantity=quantity,
            occurred_on=occurred_on,
            idempotency_key=idempotency_key[:120],
            created_at=utcnow(),
        )
        .on_conflict_do_nothing()
        .returning(UsageRecord.id)
    )
    return res.scalar_one_or_none() is not None


async def bill_usage(session: AsyncSession, business: Business, month_start: date) -> int:
    """Invoice each customer's usage for the month that starts on month_start (once per meter and customer)."""
    end = (month_start + timedelta(days=32)).replace(day=1)
    period = month_start.strftime("%Y-%m")
    made = 0
    for meter in (await session.execute(select(UsageMeter).where(UsageMeter.status == "active"))).scalars():
        totals = (
            await session.execute(
                select(UsageRecord.contact_id, func.sum(UsageRecord.quantity))
                .where(
                    UsageRecord.meter_id == meter.id,
                    UsageRecord.occurred_on >= month_start,
                    UsageRecord.occurred_on < end,
                )
                .group_by(UsageRecord.contact_id)
            )
        ).all()
        count = 0
        for contact_id, qty in totals:
            billable = int(qty) - meter.included_units
            if billable <= 0:
                continue
            inv, created = await create_invoice(
                session,
                business,
                source_key=f"usage:{meter.id}:{contact_id}:{period}",
                lines=[
                    {
                        "description": f"{meter.name}, {period}: {words.count(billable, meter.unit)}"
                        + (f" beyond {meter.included_units} included" if meter.included_units else ""),
                        "quantity": billable,
                        "unit_minor": meter.unit_price_minor,
                    }
                ],
                currency=meter.currency,
                contact_id=contact_id,
            )
            if created:
                await propose_send(session, business, inv, why=f"Usage for {period}.")
                count += 1
        if count:
            await append(
                session,
                business_id=business.id,
                type="finance.usage.billed",
                actor=AGENT,
                subject=("usage_meter", meter.id),
                data={"meter_id": str(meter.id), "period": period, "invoices": count},
            )
        made += count
    return made


async def daily(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        await expire_quotes(session, business, today)
        if today.day == 1:
            last = (today - timedelta(days=1)).replace(day=1)
            await bill_usage(session, business, last)


def quote_view(q: Quote) -> dict[str, Any]:
    return {
        "id": str(q.id),
        "number": q.number,
        "contact_id": str(q.contact_id) if q.contact_id else None,
        "currency": q.currency,
        "lines": q.lines,
        "subtotal_minor": q.subtotal_minor,
        "tax_minor": q.tax_minor,
        "total_minor": q.total_minor,
        "valid_until": q.valid_until.isoformat(),
        "status": q.status,
        "invoice_id": str(q.invoice_id) if q.invoice_id else None,
        "decision_id": str(q.decision_id) if q.decision_id else None,
    }


def credit_view(n: CreditNote) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "number": n.number,
        "invoice_id": str(n.invoice_id),
        "amount_minor": n.amount_minor,
        "status": n.status,
        "credited_minor": n.credited_minor,
        "refund_minor": n.refund_minor,
        "refund_bill_id": str(n.refund_bill_id) if n.refund_bill_id else None,
        "decision_id": str(n.decision_id) if n.decision_id else None,
    }
