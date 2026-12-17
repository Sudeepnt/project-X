"""Collecting money through whichever provider the business connected (Stripe, Razorpay, PayPal).

- A pay link opens a checkout at the best provider for the currency. The same checkout is reused while it is still good,
  and every other open one is closed once the invoice is paid, so nobody pays twice by having two tabs open.
- What was paid is read from the provider: when the customer comes back, when the provider's event arrives, and by a
  regular check in case neither happens. All three record the same payment id, so it counts once.
- A refund on a credit note goes back through the provider the customer paid with, after the founder approved it.
  Refunds made in the provider's own dashboard are booked too.
- The provider's fee is booked as a cost, and its payouts are offered to bank matching.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import ExternalServiceError, NotConfigured
from projectx.kernel.money import format_money
from projectx.kernel.time import utcnow
from projectx.modules.finance.models import Bill, Invoice
from projectx.modules.finance.providers import (
    PROVIDERS,
    Payout,
    Provider,
    Received,
    Refund,
    State,
    provider_for,
    providers_for,
)
from projectx.modules.finance.providers import Order as CheckoutOrder
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job, periodic
from projectx.spine.ledger.service import Actor
from projectx.spine.notifications.models import Notification
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact, Payment

log = logging.getLogger(__name__)
OPEN_STATES = ("sent", "partially_paid", "overdue")
FIRST_CHECK, LONGEST_WAIT = timedelta(minutes=5), timedelta(hours=12)


class Checkout(IdMixin, TenantMixin, TimestampMixin, Base):
    """One payment page opened at a provider for an invoice."""

    __tablename__ = "fin_checkouts"
    __table_args__ = (
        Index("uq_fin_checkouts_external", "business_id", "provider", "external_id", unique=True),
        Index("ix_fin_checkouts_invoice", "business_id", "invoice_id"),
        Index("ix_fin_checkouts_due", "status", "next_check_at"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fin_invoices.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(Text)
    amount_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | paid | closed
    expires_at: Mapped[datetime | None]
    next_check_at: Mapped[datetime | None]


# ---------------------------------------------------------------- opening a checkout


async def open_checkout(
    services: Services,
    business_id: uuid.UUID,
    invoice_id: uuid.UUID,
    *,
    done_url: str,
    cancel_url: str,
    via: str | None,
) -> str | None:
    """The page to pay an invoice on, or None when no connected provider can take it."""
    async with services.db.tenant(business_id) as session:
        inv = await session.get(Invoice, invoice_id)
        business = await session.get(Business, business_id)
        assert inv is not None
        assert business is not None
        owed, currency, number = inv.total_minor - inv.paid_minor, inv.currency, inv.number
        contact = await session.get(Contact, inv.contact_id) if inv.contact_id else None
        person = contact if contact is not None and contact.erased_at is None else None
        email, name, seller = (person.email if person else None), (person.name if person else None), business.name
        kept = {
            c.provider: c.url
            for c in (
                await session.execute(
                    select(Checkout).where(
                        Checkout.invoice_id == invoice_id,
                        Checkout.status == "open",
                        Checkout.amount_minor == owed,
                        Checkout.currency == currency,
                        Checkout.expires_at > utcnow() + timedelta(minutes=10),
                    )
                )
            ).scalars()
        }
    choices = await providers_for(services, business_id, owed, currency)
    choices.sort(key=lambda p: p.key != via)  # the one asked for first, the rest in their usual order
    problems = []
    for provider in choices:
        if provider.key in kept:
            return kept[provider.key]
        checkout_id = uuid.uuid4()
        try:
            opened = await provider.open(
                CheckoutOrder(
                    key=checkout_id.hex,
                    amount_minor=owed,
                    currency=currency,
                    title=f"Invoice {number}",
                    business_name=seller,
                    invoice_id=str(invoice_id),
                    email=email,
                    name=name,
                    return_url=f"{done_url}?c={checkout_id.hex}",
                    cancel_url=cancel_url,
                )
            )
        except ExternalServiceError as exc:
            problems.append(exc.detail)
            continue
        async with services.db.tenant(business_id) as session:
            session.add(
                Checkout(
                    id=checkout_id,
                    business_id=business_id,
                    invoice_id=invoice_id,
                    provider=provider.key,
                    external_id=opened.external_id,
                    url=opened.url,
                    amount_minor=owed,
                    currency=currency,
                    expires_at=opened.expires_at,
                    next_check_at=utcnow() + FIRST_CHECK,
                )
            )
        return opened.url
    if problems:
        await _tell_broken(services, business_id, number, problems)
    return None


async def _tell_broken(services: Services, business_id: uuid.UUID, number: str, problems: list[str]) -> None:
    """A customer tried to pay and couldn't: the owner hears about it, at most once a day."""
    async with services.db.tenant(business_id) as session:
        told = await session.scalar(
            select(Notification.id).where(
                Notification.kind == "payments.broken", Notification.created_at > utcnow() - timedelta(days=1)
            )
        )
        if told is None:
            await notify(
                session,
                business_id,
                kind="payments.broken",
                level="warning",
                title=f"A customer couldn't pay invoice {number} online",
                body=" ".join(problems)[:1000],
            )


# ---------------------------------------------------------------- what came in


async def receive(
    session: AsyncSession,
    business: Business,
    provider: str,
    got: Received,
    *,
    invoice_id: uuid.UUID | None = None,
    checkout_id: str | None = None,
    kind: str = "one_time",
    description: str = "Card payment",
    contact_id: uuid.UUID | None = None,
    meta: dict[str, Any] | None = None,
) -> tuple[Payment, bool]:
    """Record money a provider says it took. The same payment can arrive any number of times and counts once."""
    from projectx.modules.gtm.crm.payments import record_payment

    inv = await session.get(Invoice, invoice_id) if invoice_id else None
    notes = {
        "invoice_id": str(inv.id) if inv else None,
        "checkout": checkout_id,
        "fee_minor": got.fee_minor,
        **(meta or {}),
    }
    return await record_payment(
        session,
        business,
        provider=provider,
        external_id=got.external_id,
        amount_minor=got.amount_minor,
        currency=got.currency,
        email=got.email,
        name=got.name,
        contact_id=(inv.contact_id if inv else None) or contact_id,
        kind=kind,
        paid_at=got.paid_at,
        description="Invoice payment" if inv else description,
        actor=Actor.integration(provider),
        meta={k: v for k, v in notes.items() if v is not None},
    )


async def checkout_paid(
    session: AsyncSession, business: Business, provider: str, external_id: str, got: Received, invoice_id: str | None
) -> tuple[Payment, bool]:
    """A provider's own event said this checkout is paid."""
    row = await session.scalar(
        select(Checkout).where(Checkout.provider == provider, Checkout.external_id == external_id).with_for_update()
    )
    target = row.invoice_id if row else _uuid(invoice_id)
    payment, created = await receive(session, business, provider, got, invoice_id=target, checkout_id=external_id)
    if row is not None:
        row.status, row.next_check_at = "paid", None
    return payment, created


async def settle(services: Services, business_id: uuid.UUID, checkout_id: uuid.UUID) -> str:
    """Ask the provider about one checkout and record what came in. Returns its status."""
    async with services.db.tenant(business_id) as session:
        row = await session.get(Checkout, checkout_id)
        if row is None:
            return "closed"
        inv = await session.get(Invoice, row.invoice_id)
        wanted = inv is not None and inv.status in OPEN_STATES and inv.total_minor - inv.paid_minor >= row.amount_minor
        key, external_id, status = row.provider, row.external_id, row.status
    if status == "paid":
        return status
    try:
        state = await (await provider_for(services, business_id, key)).look(external_id, may_take=wanted)
    except NotConfigured:  # disconnected meanwhile: nothing more to learn
        state = State("closed")
    except ExternalServiceError as exc:
        if exc.extra.get("status") != 404:
            raise
        state = State("closed")  # forgotten by the provider: it ended unpaid
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        row = await session.get(Checkout, checkout_id, with_for_update=True)
        assert business is not None
        assert row is not None
        for got in state.received:
            await receive(session, business, key, got, invoice_id=row.invoice_id, checkout_id=external_id)
        ended = row.expires_at is not None and row.expires_at < utcnow()
        if row.status != "paid":
            row.status = "closed" if state.status == "open" and ended else state.status
        wait = min(max((utcnow() - row.created_at) / 3, FIRST_CHECK), LONGEST_WAIT)
        row.next_check_at = utcnow() + wait if row.status == "open" else None
        return row.status


@periodic("finance.check_checkouts", every=timedelta(minutes=5))
async def check_checkouts(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        ids = (await session.execute(select(Business.id).where(Business.status == "active"))).scalars().all()
    for business_id in ids:
        async with services.db.tenant(business_id) as session:
            due = (
                await session.execute(
                    select(Checkout)
                    .where(Checkout.status == "open", Checkout.next_check_at <= now)
                    .order_by(Checkout.next_check_at)
                    .limit(50)
                )
            ).scalars()
            for row in due:
                await enqueue(
                    session,
                    "finance.settle_checkout",
                    {"checkout_id": str(row.id)},
                    business_id=business_id,
                    idempotency_key=f"settle:{row.id}:{row.next_check_at:%Y%m%d%H%M}",
                )


@job("finance.settle_checkout", max_attempts=4, timeout_s=90)
async def settle_checkout(ctx: JobContext) -> None:
    assert ctx.business_id is not None
    await settle(ctx.services, ctx.business_id, uuid.UUID(ctx.payload["checkout_id"]))


async def settle_open(services: Services, business_id: uuid.UUID, provider: str, amount_minor: int) -> None:
    """Something was paid at the provider without saying which link it was for: ask about the open ones it could be."""
    async with services.db.tenant(business_id) as session:
        ids = (
            await session.execute(
                select(Checkout.id)
                .where(Checkout.provider == provider, Checkout.status == "open", Checkout.amount_minor == amount_minor)
                .order_by(Checkout.created_at.desc())
                .limit(10)
            )
        ).scalars()
        rows = list(ids)
    for checkout_id in rows:
        await settle(services, business_id, checkout_id)


async def _close(ctx: BusContext) -> dict[str, Any] | None:
    """Paid or withdrawn: the payment pages still open for this invoice stop working."""
    async with ctx.services.db.tenant(ctx.business_id) as session:
        rows = (
            await session.execute(
                select(Checkout.id, Checkout.provider, Checkout.external_id).where(
                    Checkout.invoice_id == uuid.UUID(ctx.data["invoice_id"]), Checkout.status == "open"
                )
            )
        ).all()
    closed = 0
    for checkout_id, key, external_id in rows:
        if await settle(ctx.services, ctx.business_id, checkout_id) != "open":
            continue
        try:
            await (await provider_for(ctx.services, ctx.business_id, key)).close(external_id)
        except (ExternalServiceError, NotConfigured) as exc:
            log.info("checkout not closed at %s: %s", key, exc)
        async with ctx.services.db.tenant(ctx.business_id) as session:
            row = await session.get(Checkout, checkout_id, with_for_update=True)
            if row is not None and row.status == "open":
                # The provider may have taken money a moment ago, so it is looked at once more before it is forgotten.
                row.expires_at, row.next_check_at = utcnow(), utcnow() + FIRST_CHECK
                closed += 1
    return {"closed": closed} if rows else None


on("finance.invoice.paid", "finance.close_paid_checkouts")(_close)
on("finance.invoice.voided", "finance.close_void_checkouts")(_close)


# ---------------------------------------------------------------- fees


@on(
    "gtm.payment.recorded",
    "finance.provider_fee",
    when=lambda d: int(d.get("amount_minor") or 0) > 0,
)
async def provider_fee(ctx: BusContext) -> dict[str, Any] | None:
    """Stripe's fee isn't in its event, so it is looked up. The others say it with the payment."""
    from projectx.modules.finance.service import book_fee

    async with ctx.services.db.tenant(ctx.business_id) as session:
        payment = await session.get(Payment, uuid.UUID(ctx.data["payment_id"]))
        if payment is None or payment.provider != "stripe" or (payment.meta or {}).get("fee_minor") is not None:
            return None
        external_id = payment.external_id
    try:
        fee = await (await provider_for(ctx.services, ctx.business_id, "stripe")).fee(external_id)
    except NotConfigured:
        return None
    except ExternalServiceError as exc:
        return {"skipped": exc.detail[:200]}  # the payment itself is booked; only its cost is unknown
    if fee is None:
        return None
    async with ctx.services.db.tenant(ctx.business_id) as session:
        payment = await session.get(Payment, uuid.UUID(ctx.data["payment_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        assert payment is not None
        assert business is not None
        payment.meta = {**(payment.meta or {}), "fee_minor": fee}
        await book_fee(session, business, payment)
    return {"fee_minor": fee}


# ---------------------------------------------------------------- refunds


async def sync_refunds(services: Services, business_id: uuid.UUID, provider_key: str, payment_external_id: str) -> int:
    """Record every refund the provider has for one payment, whoever made it and wherever."""
    async with services.db.tenant(business_id) as session:
        original = await _payment(session, provider_key, payment_external_id)
        checkout = (original.meta or {}).get("checkout") if original else None
    if original is None:
        return 0
    provider = await provider_for(services, business_id, provider_key)
    found = await provider.refunds(payment_external_id, checkout)
    async with services.db.tenant(business_id) as session:
        original = await session.get(Payment, original.id)
        business = await session.get(Business, business_id)
        assert original is not None
        assert business is not None
        return sum([await _record_refund(session, business, original, r) for r in found])


async def _payment(session: AsyncSession, provider: str, external_id: str) -> Payment | None:
    row: Payment | None = await session.scalar(
        select(Payment).where(Payment.provider == provider, Payment.external_id == external_id)
    )
    return row


async def _record_refund(
    session: AsyncSession, business: Business, original: Payment, refund: Refund, *, bill_id: uuid.UUID | None = None
) -> bool:
    from projectx.modules.gtm.crm.payments import record_payment

    meta = {"refund_of": str(original.id), "invoice_id": (original.meta or {}).get("invoice_id")}
    if bill_id:
        meta["bill_id"] = str(bill_id)
    _, created = await record_payment(
        session,
        business,
        provider=original.provider,
        external_id=refund.external_id,
        amount_minor=-refund.amount_minor,
        currency=refund.currency,
        contact_id=original.contact_id,
        kind="refund",
        description="Refund",
        actor=Actor.integration(original.provider),
        meta={k: v for k, v in meta.items() if v},
    )
    return created


async def refundable(session: AsyncSession, invoice_id: uuid.UUID) -> list[tuple[Payment, int]]:
    """The invoice's payments through a provider, with how much of each can still go back."""
    rows = list(
        (
            await session.execute(
                select(Payment)
                .where(Payment.meta["invoice_id"].astext == str(invoice_id), Payment.provider.in_(list(PROVIDERS)))
                .order_by(Payment.paid_at.desc())
            )
        ).scalars()
    )
    back: dict[str, int] = {}
    for p in rows:
        if p.kind == "refund":
            of = str((p.meta or {}).get("refund_of"))
            back[of] = back.get(of, 0) - p.amount_minor
    left = [(p, p.amount_minor - back.get(str(p.id), 0)) for p in rows if p.kind != "refund"]
    return [(p, amount) for p, amount in left if amount > 0]


async def refund_way(session: AsyncSession, invoice_id: uuid.UUID, amount_minor: int) -> str | None:
    """The name of the provider a refund would go back through by itself, or None when a person has to pay it."""
    parts = await refundable(session, invoice_id)
    if sum(left for _, left in parts) < amount_minor:
        return None
    return PROVIDERS[parts[0][0].provider].title


async def send_refund(services: Services, business_id: uuid.UUID, bill_id: uuid.UUID) -> int:
    """Give an approved refund back through the provider it was paid with. Returns what was sent (0: pay it by hand).
    Safe to repeat: each part carries the bill's id, so the provider never pays it twice."""
    from projectx.modules.finance.selling import CreditNote

    async with services.db.tenant(business_id) as session:
        bill = await session.get(Bill, bill_id)
        note = await session.scalar(select(CreditNote).where(CreditNote.refund_bill_id == bill_id))
        if bill is None or bill.status == "paid" or note is None:
            return 0
        done = await session.scalar(
            select(func.coalesce(func.sum(-Payment.amount_minor), 0)).where(
                Payment.meta["bill_id"].astext == str(bill_id)
            )
        )
        need = bill.amount_minor - int(done or 0)
        parts: list[tuple[uuid.UUID, str, str, str, int]] = []
        for p, left in await refundable(session, note.invoice_id):
            take = min(need - sum(x[4] for x in parts), left)
            if take > 0:
                parts.append((p.id, p.provider, p.external_id, p.currency, take))
        if sum(x[4] for x in parts) < need:
            return 0  # part of it was paid some other way: a person sends the whole refund
    for payment_id, key, external_id, currency, amount in parts:
        provider: Provider = await provider_for(services, business_id, key)
        refund = await provider.refund(external_id, amount, currency, key=f"refund-{bill_id.hex}-{payment_id.hex[:8]}")
        async with services.db.tenant(business_id) as session:
            original = await session.get(Payment, payment_id)
            business = await session.get(Business, business_id)
            assert original is not None
            assert business is not None
            await _record_refund(session, business, original, refund, bill_id=bill_id)
    return need


# ---------------------------------------------------------------- payouts to the bank, and disputes


async def payouts(services: Services, business_id: uuid.UUID, since: date) -> list[Payout]:
    """What the providers sent to the bank, so a payout on the statement is recognised as money already booked."""
    found: list[Payout] = []
    for key in PROVIDERS:
        try:
            found += await (await provider_for(services, business_id, key)).payouts(since)
        except NotConfigured:
            continue
        except ExternalServiceError as exc:
            log.info("payouts not read from %s: %s", key, exc)
    return found


async def tell_dispute(
    session: AsyncSession,
    business_id: uuid.UUID,
    provider: str,
    dispute_id: str,
    amount_minor: int,
    currency: str,
    answer_by: datetime | None,
) -> None:
    """A customer asked their bank for the money back. Not answering in time loses it, so the owner is told at once."""
    link = f"dispute:{dispute_id}"
    if await session.scalar(select(Notification.id).where(Notification.link == link)):
        return
    title = PROVIDERS[provider].title
    by = f" Answer by {answer_by:%d %b %Y}, or the money goes back automatically." if answer_by else ""
    await notify(
        session,
        business_id,
        kind="payments.dispute",
        level="critical",
        title=f"A customer disputes a payment of {format_money(amount_minor, currency)}",
        body=f"Their bank opened a dispute at {title}.{by} Answer it in {title} with the invoice, what was delivered "
        "and your messages with them.",
        link=link,
    )


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None
