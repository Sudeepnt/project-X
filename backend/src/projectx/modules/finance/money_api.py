"""What the "getting paid" screen reads beside the lists: the figures at the top, one invoice with everything on it,
the money received with who paid and for which invoice, the things charged by use, and a quote sent again or taken
back."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow, zone
from projectx.modules.finance import books, lookups, selling
from projectx.modules.finance import service as fin
from projectx.modules.finance.models import Invoice
from projectx.spine.bench.review import with_us
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.service import Actor
from projectx.spine.twin.models import Payment

router = APIRouter(prefix="/api/v1/b/{business_id}/finance", tags=["finance"])

OPEN = ("sent", "partially_paid", "overdue")
# The cards this area makes: a person says yes before anything reaches a customer or a credit is given.
CARDS = (fin.SEND_INVOICE.key, selling.SEND_QUOTE.key, selling.ISSUE_CREDIT.key)


def source_of(inv: Invoice) -> str:
    """Where an invoice came from, as one word: manual, deal, quote, usage, milestone …"""
    return inv.source_key.split(":", 1)[0]


async def invoice_rows(ctx: BusinessDep, rows: list[Invoice]) -> list[dict[str, Any]]:
    """Invoices as the screen shows them: with the customer's name, the card waiting for a yes, and how much of
    what is settled was credit rather than money."""
    names = await lookups.customer_names(ctx.session, [i.contact_id for i in rows])
    cards = await lookups.waiting_cards(ctx.session, "invoice", [i.id for i in rows], fin.SEND_INVOICE.key)
    credit = await lookups.credited(ctx.session, [i.id for i in rows])
    return [
        fin.invoice_view(i)
        | {
            "customer_name": names.get(i.contact_id) if i.contact_id else None,
            "decision_id": str(cards[i.id]) if i.id in cards else None,
            "credited_minor": credit.get(i.id, 0),
            "notes": i.notes,
            "source": source_of(i),
            "project_id": str(i.project_id) if i.project_id else None,
            "created_at": i.created_at.isoformat(),
            "paid_at": i.paid_at.isoformat() if i.paid_at else None,
        }
        for i in rows
    ]


async def credit_rows(ctx: BusinessDep, notes: list[selling.CreditNote]) -> list[dict[str, Any]]:
    invoices = await lookups.invoice_numbers(ctx.session, [n.invoice_id for n in notes])
    names = await lookups.customer_names(ctx.session, [i.contact_id for i in invoices.values()])
    bills = await lookups.waiting_cards(ctx.session, "bill", [n.refund_bill_id for n in notes if n.refund_bill_id])
    waiting = await lookups.waiting_cards(ctx.session, "credit_note", [n.id for n in notes])
    out = []
    for n in notes:
        inv = invoices.get(n.invoice_id)
        out.append(
            selling.credit_view(n)
            | {
                "reason": n.reason,
                "created_at": n.created_at.isoformat(),
                "currency": inv.currency if inv else ctx.business.currency,
                "invoice_number": inv.number if inv else None,
                "customer_name": names.get(inv.contact_id) if inv and inv.contact_id else None,
                # Only cards that still wait: a turned-down one is not "waiting for your yes".
                "decision_id": str(waiting[n.id]) if n.id in waiting else None,
                "refund_decision_id": str(bills[n.refund_bill_id]) if n.refund_bill_id in bills else None,
            }
        )
    return out


async def payment_rows(ctx: BusinessDep, rows: list[Payment]) -> list[dict[str, Any]]:
    from projectx.modules.gtm.crm.payments import payment_view

    names = await lookups.customer_names(ctx.session, [p.contact_id for p in rows])
    invoices = await lookups.invoice_numbers(ctx.session, [p.invoice_id for p in rows])
    return [
        payment_view(p)
        | {
            "customer_name": names.get(p.contact_id) if p.contact_id else None,
            "invoice_id": str(p.invoice_id) if p.invoice_id else None,
            "invoice_number": invoices[p.invoice_id].number if p.invoice_id in invoices else None,
        }
        for p in rows
    ]


# ---------------------------------------------------------------- the figures at the top


@router.get("/receivables")
async def receivables(ctx: BusinessDep) -> dict[str, Any]:
    """What customers owe, what is late, what came in this month and what waits for a yes; and whether an invoice
    sent today would say how to pay. One row of totals per currency, the business's own first."""
    settings = await books.setup(ctx.session, ctx.business)
    own = ctx.business.currency
    today = today_in(ctx.business.timezone)
    month_start = datetime.combine(today.replace(day=1), time.min, tzinfo=zone(ctx.business.timezone))
    totals: dict[str, dict[str, Any]] = {
        own: {"currency": own, "owed_minor": 0, "overdue_minor": 0, "received_month_minor": 0, "open_invoices": 0}
    }

    def row(currency: str) -> dict[str, Any]:
        return totals.setdefault(
            currency,
            {"currency": currency, "owed_minor": 0, "overdue_minor": 0, "received_month_minor": 0, "open_invoices": 0},
        )

    owed = await ctx.session.execute(
        select(Invoice.currency, Invoice.status, func.sum(Invoice.total_minor - Invoice.paid_minor), func.count())
        .where(Invoice.status.in_(OPEN))
        .group_by(Invoice.currency, Invoice.status)
    )
    for currency, status, minor, count in owed.all():
        r = row(currency)
        r["owed_minor"] += int(minor or 0)
        r["open_invoices"] += int(count)
        if status == "overdue":
            r["overdue_minor"] += int(minor or 0)
    received = await ctx.session.execute(
        select(Payment.currency, func.sum(Payment.amount_minor))
        .where(Payment.paid_at >= month_start)
        .group_by(Payment.currency)
    )
    for currency, minor in received.all():
        row(currency)["received_month_minor"] += int(minor or 0)
    waiting = await ctx.session.scalar(
        select(func.count())
        .select_from(Decision)
        .where(Decision.status == "pending", Decision.action_type.in_(CARDS), ~with_us())
    )
    drafts = await ctx.session.scalar(select(func.count()).select_from(Invoice).where(Invoice.status == "draft"))
    return {
        "currency": own,
        "totals": [totals[own], *[t for c, t in sorted(totals.items()) if c != own]],
        "waiting_for_yes": int(waiting or 0),
        "draft_invoices": int(drafts or 0),
        # An invoice sent today: does it say how to pay?
        "takes_online_payments": await fin._takes_cards(ctx.session),
        "says_how_to_pay": bool(settings.payment_details.strip()),
        "tax_name": settings.tax_name,
        "tax_rate_bp": settings.tax_rate_bp,
        "payment_terms_days": settings.payment_terms_days,
    }


@router.get("/receivables/{record_id}")
async def which_record(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """What a record of this area is, by its id alone: a link or a notification names a record, and the screen
    needs to know whether to open an invoice or a quote. A credit note and a payment open the invoice they are on."""
    if await ctx.session.get(Invoice, record_id) is not None:
        return {"kind": "invoice", "id": str(record_id), "invoice_id": str(record_id)}
    if await ctx.session.get(selling.Quote, record_id) is not None:
        return {"kind": "quote", "id": str(record_id), "invoice_id": None}
    note = await ctx.session.get(selling.CreditNote, record_id)
    if note is not None:
        return {"kind": "credit_note", "id": str(record_id), "invoice_id": str(note.invoice_id)}
    payment = await ctx.session.get(Payment, record_id)
    if payment is not None:
        return {
            "kind": "payment",
            "id": str(record_id),
            "invoice_id": str(payment.invoice_id) if payment.invoice_id else None,
        }
    raise NotFound("That record isn't here. It may have been removed, or the link is incomplete.")


# ---------------------------------------------------------------- one invoice, whole


@router.get("/invoices/{invoice_id}")
async def one_invoice(invoice_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    inv = await ctx.session.get(Invoice, invoice_id)
    if inv is None:
        raise NotFound("Invoice not found")
    notes = list(
        (
            await ctx.session.execute(
                select(selling.CreditNote)
                .where(selling.CreditNote.invoice_id == inv.id)
                .order_by(selling.CreditNote.created_at.desc())
            )
        ).scalars()
    )
    paid = list(
        (
            await ctx.session.execute(
                select(Payment).where(Payment.invoice_id == inv.id).order_by(Payment.paid_at.desc()).limit(100)
            )
        ).scalars()
    )
    quote = await ctx.session.scalar(select(selling.Quote).where(selling.Quote.invoice_id == inv.id))
    (view,) = await invoice_rows(ctx, [inv])
    return view | {
        "credit_notes": await credit_rows(ctx, notes),
        "payments": await payment_rows(ctx, paid),
        "quote": {"id": str(quote.id), "number": quote.number} if quote else None,
        # What a new credit may be at most (0 for a draft or a cancelled invoice, which take none).
        "can_credit_minor": await selling.credit_room(ctx.session, inv) if inv.status not in ("draft", "void") else 0,
    }


class InvoicePaymentIn(BaseModel):
    amount_minor: int = Field(gt=0)
    reference: str | None = Field(default=None, max_length=200)
    paid_on: date | None = None
    description: str | None = Field(default=None, max_length=300)


@router.post("/invoices/{invoice_id}/payments", status_code=201)
async def pay_invoice(invoice_id: uuid.UUID, body: InvoicePaymentIn, ctx: EditorDep) -> dict[str, Any]:
    """Money that arrived for this invoice (a transfer, cash, a cheque), typed in. It is set against this invoice
    first, not the customer's oldest one."""
    from projectx.modules.gtm.crm.payments import record_payment

    inv = await ctx.session.get(Invoice, invoice_id)
    if inv is None:
        raise NotFound("Invoice not found")
    if inv.status not in OPEN:
        raise Conflict(
            {
                "draft": "This invoice hasn't been sent yet, so nothing is owed on it.",
                "paid": "This invoice is already paid in full.",
                "void": "This invoice was cancelled, so nothing is owed on it.",
            }.get(inv.status, "Nothing is owed on this invoice.")
        )
    owed = inv.total_minor - inv.paid_minor
    if body.amount_minor > owed:
        raise ValidationFailed(
            f"Only {format_money(owed, inv.currency)} is still owed on {inv.number}. "
            "Record anything above that as its own payment."
        )
    today = today_in(ctx.business.timezone)
    if body.paid_on is not None and body.paid_on > today:
        raise ValidationFailed("The day the money arrived can't be in the future.")
    paid_at = (
        datetime.combine(body.paid_on, time(12), tzinfo=zone(ctx.business.timezone))
        if body.paid_on is not None and body.paid_on < today
        else None
    )
    payment, created = await record_payment(
        ctx.session,
        ctx.business,
        provider="manual",
        external_id=(body.reference or "").strip() or f"manual-{uuid.uuid4().hex[:12]}",
        amount_minor=body.amount_minor,
        currency=inv.currency,
        contact_id=inv.contact_id,
        paid_at=paid_at,
        description=body.description or f"Payment for {inv.number}",
        actor=Actor.user(ctx.user.id),
        meta={"invoice_id": str(inv.id)},
    )
    (view,) = await payment_rows(ctx, [payment])
    # The same reference twice is the same money: it is not counted again.
    return view | {"invoice_number": inv.number, "counted_before": not created}


@router.get("/payments")
async def received(
    ctx: BusinessDep,
    invoice_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Money received, newest first, with who paid and the invoice it settled."""
    stmt = select(Payment)
    if invoice_id:
        stmt = stmt.where(Payment.invoice_id == invoice_id)
    if contact_id:
        stmt = stmt.where(Payment.contact_id == contact_id)
    rows, more = await lookups.page(ctx.session, stmt, Payment, cursor, limit, by="paid_at")
    return {"items": await payment_rows(ctx, rows), "next_cursor": more}


# ---------------------------------------------------------------- quotes: again, or taken back


async def _quote(ctx: BusinessDep, quote_id: uuid.UUID) -> selling.Quote:
    q = await ctx.session.get(selling.Quote, quote_id, with_for_update=True)
    if q is None:
        raise NotFound("Quote not found")
    return q


async def quote_rows(ctx: BusinessDep, rows: list[selling.Quote]) -> list[dict[str, Any]]:
    names = await lookups.customer_names(ctx.session, [q.contact_id for q in rows])
    cards = await lookups.waiting_cards(ctx.session, "quote", [q.id for q in rows], selling.SEND_QUOTE.key)
    invoices = await lookups.invoice_numbers(ctx.session, [q.invoice_id for q in rows])
    return [
        selling.quote_view(q)
        | {
            "customer_name": names.get(q.contact_id) if q.contact_id else None,
            # Only a card that still waits: a turned-down one is not "waiting for your yes".
            "decision_id": str(cards[q.id]) if q.id in cards else None,
            "invoice_number": invoices[q.invoice_id].number if q.invoice_id in invoices else None,
            "deal_id": str(q.deal_id) if q.deal_id else None,
            "notes": q.notes,
            "created_at": q.created_at.isoformat(),
            "answered_at": q.answered_at.isoformat() if q.answered_at else None,
            "decline_reason": q.decline_reason,
            # The page the customer opens; to pass on by hand when no email went out. Not before it is sent.
            "customer_url": selling.quote_url(ctx.services, ctx.business_id, q.id) if q.status != "draft" else None,
        }
        for q in rows
    ]


@router.get("/quotes/{quote_id}")
async def one_quote(quote_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    q = await ctx.session.get(selling.Quote, quote_id)
    if q is None:
        raise NotFound("Quote not found")
    (view,) = await quote_rows(ctx, [q])
    return view


@router.post("/quotes/{quote_id}/send")
async def send_quote_again(quote_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """Ask again to send a quote whose card was turned down. A card that still waits is returned, not doubled."""
    q = await _quote(ctx, quote_id)
    if q.status != "draft":
        raise ValidationFailed("Only a quote that hasn't gone out can be sent")
    waiting = await lookups.waiting_cards(ctx.session, "quote", [q.id], selling.SEND_QUOTE.key)
    if q.id not in waiting:
        if q.valid_until < today_in(ctx.business.timezone):
            raise Conflict("This quote's date has passed. Write a new one.")
        await selling.propose_quote(ctx.session, ctx.business, q, why="You asked to send it.")
    (view,) = await quote_rows(ctx, [q])
    return view


@router.post("/quotes/{quote_id}/withdraw")
async def withdraw_quote(quote_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """Take a quote back: one that hasn't gone out is dropped, one that has can no longer be accepted."""
    q = await _quote(ctx, quote_id)
    if q.status not in ("draft", "sent"):
        raise Conflict(
            {
                "accepted": "The customer already accepted this quote. Cancel or credit its invoice instead.",
                "declined": "The customer already declined this quote.",
                "expired": "This quote has already expired.",
                "withdrawn": "This quote was already taken back.",
            }.get(q.status, "This quote can't be taken back any more.")
        )
    waiting = await lookups.waiting_cards(ctx.session, "quote", [q.id], selling.SEND_QUOTE.key)
    if q.id in waiting:
        await decisions.cancel(ctx.session, ctx.business_id, waiting[q.id], reason="The quote was taken back.")
    q.status, q.answered_at = "withdrawn", utcnow()
    await selling._quote_event(ctx.session, ctx.business_id, "finance.quote.withdrawn", q, Actor.user(ctx.user.id))
    (view,) = await quote_rows(ctx, [q])
    return view


# ---------------------------------------------------------------- charging by use


def meter_view(m: selling.UsageMeter, used: int = 0) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "key": m.key,
        "name": m.name,
        "unit": m.unit,
        "unit_price_minor": m.unit_price_minor,
        "included_units": m.included_units,
        "currency": m.currency,
        "status": m.status,
        "used_this_month": used,
    }


def _month(business_tz: str, month: str | None) -> tuple[date, date]:
    if month:
        try:
            start = date.fromisoformat(month + "-01")
        except ValueError as exc:
            raise ValidationFailed("Give the month as a year and a month, like 2027-01") from exc
    else:
        start = today_in(business_tz).replace(day=1)
    return start, (start + timedelta(days=32)).replace(day=1)


@router.get("/usage/meters")
async def meters(ctx: BusinessDep) -> dict[str, Any]:
    """The things charged by use, with how many were noted this month."""
    start, end = _month(ctx.business.timezone, None)
    rows = list((await ctx.session.execute(select(selling.UsageMeter).order_by(selling.UsageMeter.name))).scalars())
    counted = await ctx.session.execute(
        select(selling.UsageRecord.meter_id, func.sum(selling.UsageRecord.quantity))
        .where(selling.UsageRecord.occurred_on >= start, selling.UsageRecord.occurred_on < end)
        .group_by(selling.UsageRecord.meter_id)
    )
    used: dict[uuid.UUID, int] = {meter_id: int(qty) for meter_id, qty in counted.all()}
    return {"items": [meter_view(m, used.get(m.id, 0)) for m in rows]}


class MeterChange(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    unit: str | None = Field(default=None, min_length=1, max_length=30)
    unit_price_minor: int | None = Field(default=None, ge=0)
    included_units: int | None = Field(default=None, ge=0)
    status: str | None = Field(default=None, pattern="^(active|off)$")


@router.put("/usage/meters/{meter_id}")
async def change_meter(meter_id: uuid.UUID, body: MeterChange, ctx: EditorDep) -> dict[str, Any]:
    """Change what a thing is called, its price or how many are free, or stop charging for it. The price that
    counts is the one in place on the 1st, when last month's use is invoiced."""
    m = await ctx.session.get(selling.UsageMeter, meter_id, with_for_update=True)
    if m is None:
        raise NotFound("No such thing to charge for")
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(m, k, v)
    return meter_view(m)


@router.get("/usage")
async def usage_month(ctx: BusinessDep, month: str | None = None) -> dict[str, Any]:
    """One month's use per customer and thing, and what it would come to on the invoice (before tax)."""
    start, end = _month(ctx.business.timezone, month)
    limit = 500
    totals = (
        await ctx.session.execute(
            select(
                selling.UsageRecord.meter_id,
                selling.UsageRecord.contact_id,
                func.sum(selling.UsageRecord.quantity),
                func.max(selling.UsageRecord.occurred_on),
            )
            .where(selling.UsageRecord.occurred_on >= start, selling.UsageRecord.occurred_on < end)
            .group_by(selling.UsageRecord.meter_id, selling.UsageRecord.contact_id)
            .order_by(func.max(selling.UsageRecord.occurred_on).desc())
            .limit(limit + 1)
        )
    ).all()
    by_id = {m.id: m for m in (await ctx.session.execute(select(selling.UsageMeter))).scalars()}
    names = await lookups.customer_names(ctx.session, [cid for _, cid, _, _ in totals])
    items = []
    for meter_id, contact_id, qty, last in totals[:limit]:
        m = by_id.get(meter_id)
        if m is None:
            continue
        billable = max(0, int(qty) - m.included_units)
        items.append(
            {
                "meter_id": str(m.id),
                "meter": m.key,
                "meter_name": m.name,
                "unit": m.unit,
                "contact_id": str(contact_id),
                "customer_name": names.get(contact_id),
                "quantity": int(qty),
                "included_units": m.included_units,
                "billable_units": billable if m.status == "active" else 0,
                "amount_minor": billable * m.unit_price_minor if m.status == "active" else 0,
                "currency": m.currency,
                "last_on": last.isoformat(),
            }
        )
    return {
        "month": start.strftime("%Y-%m"),
        "previous_month": (start - timedelta(days=1)).strftime("%Y-%m"),
        "is_current": start == today_in(ctx.business.timezone).replace(day=1),
        "next_month": end.strftime("%Y-%m"),
        "starts_on": start.isoformat(),
        "invoiced_on": end.isoformat(),  # the 1st of the next month: the day this becomes invoices
        "items": items,
        "more": len(totals) > limit,
    }
