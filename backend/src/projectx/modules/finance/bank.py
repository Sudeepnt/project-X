"""Bank feeds, bank matching and the month-end close (blueprint §6 finance packs, §9 banking, §13 "record to report").

Bank feeds are read-only. The free default is the bank's own statement export (CSV or OFX), which every bank
offers; a licensed data provider can feed the same lines automatically once a founder connects one (a `Feed`
registered under the provider's name). Payments are never made from here: they're prepared as bills and approved by
a person, as everywhere else.

Matching is code, not a model. Money in: an invoice whose number is in the description, or the only open invoice
for exactly that amount, or a payment already recorded (a card payout) for that amount. Money out: a bill for exactly
that amount. One certain candidate is matched at once; anything less certain is left as a suggestion for a person.
Unmatched lines can be put to an expense account by hand.

The close: when every bank line in the month is matched or set aside and the books agree with the bank's own
balance, the month can be closed. Closing is a decision (undo reopens it); a closed month takes no more entries.
"Days to close the month" and "unmatched items" are the pack's grades.
"""

from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import itertools
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import BigInteger, Date, Float, Index, String, Text, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow
from projectx.modules.finance import books
from projectx.modules.finance.models import Bill, FinanceSettings, Invoice
from projectx.modules.finance.providers import Payout
from projectx.services import Services
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor, undoer
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("finance.bank")
EXPENSE_ACCOUNTS = {
    "cost": books.COST,
    "salaries": books.SALARIES,
    "software": books.SOFTWARE,
    "payment_fees": books.FEES,
    "other": books.OTHER,
}
INCOME_ACCOUNTS = {"revenue": books.REVENUE, "equity": books.EQUITY}

CLOSE = register_action(
    ActionType(
        key="finance.close_month",
        module="finance",
        pack="finance.books",
        title="Close the month",
        yes="Close the month",
        description="Lock a month's books once every bank line is matched and the books agree with the bank.",
        default_level=Level.ASK_FIRST,
        max_level=Level.RUN_AND_TELL,
        reversible=True,
        undo="Reopening the month lets entries be posted to it again.",
    )
)


class BankAccount(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_bank_accounts"

    name: Mapped[str] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(3))
    provider: Mapped[str] = mapped_column(String(30), default="statement")  # statement | a registered feed
    external_id: Mapped[str | None] = mapped_column(String(200))
    secret_id: Mapped[uuid.UUID | None]  # the feed's access, in the vault
    last_synced_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(10), default="active")


class BankTransaction(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_bank_transactions"
    __table_args__ = (
        Index("uq_fin_bank_tx", "business_id", "bank_account_id", "external_id", unique=True),
        Index("ix_fin_bank_tx_status", "business_id", "status", "posted_on"),
    )

    bank_account_id: Mapped[uuid.UUID]
    external_id: Mapped[str] = mapped_column(String(200))
    posted_on: Mapped[date] = mapped_column(Date)
    amount_minor: Mapped[int] = mapped_column(BigInteger)  # money in is positive, money out negative
    currency: Mapped[str] = mapped_column(String(3))
    description: Mapped[str] = mapped_column(Text, default="")
    balance_minor: Mapped[int | None] = mapped_column(BigInteger)  # the bank's running balance, if given
    status: Mapped[str] = mapped_column(String(10), default="unmatched")  # unmatched | matched | ignored
    matched_type: Mapped[str | None] = mapped_column(String(20))  # invoice | bill | payment | payout | account
    matched_id: Mapped[str | None] = mapped_column(String(100))
    confidence: Mapped[float | None] = mapped_column(Float)
    suggestions: Mapped[list[Any]] = mapped_column(default=list)


class MonthClose(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_month_closes"
    __table_args__ = (Index("uq_fin_month_close", "business_id", "period", unique=True),)

    period: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    status: Mapped[str] = mapped_column(String(10), default="proposed")  # proposed | closed | reopened
    checks: Mapped[dict[str, Any]] = mapped_column(default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(default=dict)
    decision_id: Mapped[uuid.UUID | None]
    closed_at: Mapped[datetime | None]
    days_to_close: Mapped[int | None]


class BankEvent(EventData):
    transaction_id: str
    status: str
    matched_type: str | None = None


class MonthEvent(EventData):
    period: str
    status: str
    unmatched: int = 0
    days_to_close: int | None = None


register_event("finance.bank.matched", "A bank line was matched to the books", BankEvent)
register_event("finance.month.closed", "A month's books were closed", MonthEvent)
register_event("finance.month.reopened", "A closed month was reopened", MonthEvent)


# ---------------------------------------------------------------- feeds


@dataclass(frozen=True)
class Line:
    external_id: str
    posted_on: date
    amount_minor: int
    description: str
    balance_minor: int | None = None


Feed = Callable[[Services, BankAccount, date], Awaitable[list[Line]]]
FEEDS: dict[str, Feed] = {}  # licensed data providers register here; "statement" needs no feed


def register_feed(provider: str, feed: Feed) -> None:
    FEEDS[provider] = feed


def _minor(text: str) -> int:
    """'1,234.50' or '-12.3' or '(45.00)' -> minor units, without floats."""
    t = text.strip().replace(",", "").replace(" ", "")
    negative = t.startswith("-") or (t.startswith("(") and t.endswith(")"))
    t = t.strip("-()+")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", t):
        raise ValidationFailed(f"Not an amount: {text!r}")
    whole, _, frac = t.partition(".")
    value = int(whole) * 100 + int((frac + "00")[:2])
    return -value if negative else value


def _date(text: str) -> date:
    t = text.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%d %b %Y", "%Y%m%d"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise ValidationFailed(f"Not a date: {text!r}")


def _id(*parts: Any) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:32]


def parse_csv(text: str) -> list[Line]:
    """A bank's CSV export: a date column, a description, and either one amount column or money in/out columns."""
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        raise ValidationFailed("The file has no rows")
    keys = {k.lower().strip(): k for k in rows[0] if k}

    def col(*names: str) -> str | None:
        return next((keys[n] for n in names if n in keys), None)

    c_date = col("date", "posted", "transaction date", "value date", "booking date")
    c_desc = col("description", "narration", "details", "memo", "particulars", "reference")
    c_amount = col("amount", "value")
    c_in, c_out = col("credit", "money in", "deposit", "paid in"), col("debit", "money out", "withdrawal", "paid out")
    c_bal = col("balance", "running balance", "closing balance")
    c_ref = col("id", "transaction id", "reference number", "ref no")
    if not c_date or not (c_amount or c_in or c_out):
        raise ValidationFailed("Need a date column and an amount (or money in / money out) column")
    lines = []
    for i, row in enumerate(rows):
        if c_amount and (row.get(c_amount) or "").strip():
            amount = _minor(row[c_amount])
        else:
            amount = (_minor(row[c_in]) if c_in and (row.get(c_in) or "").strip() else 0) - (
                abs(_minor(row[c_out])) if c_out and (row.get(c_out) or "").strip() else 0
            )
        posted = _date(row[c_date])
        desc = (row.get(c_desc) or "").strip()[:1000] if c_desc else ""
        bal = _minor(row[c_bal]) if c_bal and (row.get(c_bal) or "").strip() else None
        ref = (row.get(c_ref) or "").strip() if c_ref else ""
        lines.append(Line(ref or _id(posted, amount, desc, bal, i), posted, amount, desc, bal))
    return lines


def parse_ofx(text: str) -> list[Line]:
    """OFX/QFX statements (SGML or XML): one STMTTRN per line."""
    lines = []
    for block in re.findall(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|</BANKTRANLIST>)", text, re.S | re.I):

        def tag(name: str, block: str = block) -> str | None:
            m = re.search(rf"<{name}>([^<\r\n]+)", block, re.I)
            return m.group(1).strip() if m else None

        posted, amount = tag("DTPOSTED"), tag("TRNAMT")
        if not posted or not amount:
            continue
        day = date(int(posted[:4]), int(posted[4:6]), int(posted[6:8]))
        desc = " ".join(x for x in (tag("NAME"), tag("MEMO")) if x)[:1000]
        value = _minor(amount)
        lines.append(Line(tag("FITID") or _id(day, value, desc), day, value, desc))
    if not lines:
        raise ValidationFailed("No transactions found in that OFX file")
    return lines


def _oldest_first(lines: list[Line]) -> list[Line]:
    """Banks print statements either way up; the dates, or else the running balance, say which."""
    pairs = list(itertools.pairwise(lines))
    for a, b in pairs:
        if a.posted_on != b.posted_on:
            return lines if a.posted_on < b.posted_on else lines[::-1]
    for a, b in pairs:
        if a.balance_minor is not None and b.balance_minor is not None:
            if b.balance_minor == a.balance_minor + b.amount_minor:
                return lines
            if a.balance_minor == b.balance_minor + a.amount_minor:
                return lines[::-1]
    return lines


async def add_lines(session: AsyncSession, business_id: uuid.UUID, account: BankAccount, lines: list[Line]) -> int:
    added = 0
    # Lines of one day keep the order the bank gave them, so "the last balance of the month" is the true last one.
    first = utcnow()
    for i, line in enumerate(_oldest_first(lines)):
        res = await session.execute(
            insert(BankTransaction)
            .values(
                id=uuid.uuid4(),
                created_at=first + timedelta(microseconds=i),
                business_id=business_id,
                bank_account_id=account.id,
                external_id=line.external_id[:200],
                posted_on=line.posted_on,
                amount_minor=line.amount_minor,
                currency=account.currency,
                description=line.description,
                balance_minor=line.balance_minor,
                status="unmatched",
                suggestions=[],
            )
            .on_conflict_do_nothing(index_elements=["business_id", "bank_account_id", "external_id"])
            .returning(BankTransaction.id)
        )
        added += res.scalar() is not None
    account.last_synced_at = utcnow()
    return added


async def sync(services: Services, business_id: uuid.UUID, account_id: uuid.UUID) -> int:
    async with services.db.tenant(business_id) as session:
        account = await session.get(BankAccount, account_id)
        if account is None:
            raise NotFound("Bank account not found")
        feed = FEEDS.get(account.provider)
        if feed is None:
            return 0  # statement accounts are filled by uploads
        since = (account.last_synced_at or utcnow() - timedelta(days=90)).date() - timedelta(days=3)
        lines = await feed(services, account, since)
        added = await add_lines(session, business_id, account, lines)
    await match_all(services, business_id)
    return added


# ---------------------------------------------------------------- matching


def _candidates_in(tx: BankTransaction, invoices: list[Invoice]) -> list[tuple[Invoice, float]]:
    out = []
    text = tx.description.upper()
    for inv in invoices:
        due = inv.total_minor - inv.paid_minor
        if inv.currency != tx.currency or due <= 0:
            continue
        named = inv.number.upper() in text
        if named and tx.amount_minor <= due:
            out.append((inv, 1.0))
        elif tx.amount_minor == due:
            out.append((inv, 0.9))
    return sorted(out, key=lambda c: -c[1])


async def _match_one(
    session: AsyncSession, business: Business, tx: BankTransaction, payouts: list[Payout] | None = None
) -> bool:
    from projectx.spine.twin.models import Payment

    if tx.amount_minor > 0:
        near = [
            p
            for p in payouts or []
            if (p.amount_minor, p.currency) == (tx.amount_minor, tx.currency)
            and abs((tx.posted_on - p.arrives_on).days) <= 5
        ]
        if near:  # a payment provider sent this: its payments are booked already, one by one
            seen = set(
                (
                    await session.execute(
                        select(BankTransaction.matched_id).where(BankTransaction.matched_type == "payout")
                    )
                ).scalars()
            )
            fresh = sorted(
                (p for p in near if p.external_id not in seen), key=lambda p: abs((tx.posted_on - p.arrives_on).days)
            )
            if fresh:
                await _mark(session, business, tx, "payout", fresh[0].external_id, 1.0)
                return True
        invoices = list(
            (
                await session.execute(select(Invoice).where(Invoice.status.in_(("sent", "overdue", "partially_paid"))))
            ).scalars()
        )
        cands = _candidates_in(tx, invoices)
        sure = [c for c in cands if c[1] == 1.0] or (cands if len(cands) == 1 else [])
        if len(sure) == 1:
            await _settle_invoice(session, business, tx, sure[0][0], sure[0][1])
            return True
        recorded = list(
            (
                await session.execute(
                    select(Payment).where(
                        Payment.amount_minor == tx.amount_minor,
                        Payment.currency == tx.currency,
                        Payment.status == "succeeded",
                        Payment.provider != "bank",
                        Payment.paid_at >= datetime.combine(tx.posted_on - timedelta(days=10), time.min, tzinfo=UTC),
                    )
                )
            ).scalars()
        )
        taken = set(
            (
                await session.execute(
                    select(BankTransaction.matched_id).where(BankTransaction.matched_type == "payment")
                )
            ).scalars()
        )
        free = [p for p in recorded if str(p.id) not in taken]
        if len(free) == 1:  # a card payment already in the books: the bank line is its payout
            await _mark(session, business, tx, "payment", str(free[0].id), 0.85)
            return True
        tx.suggestions = [
            {"type": "invoice", "id": str(i.id), "label": i.number, "confidence": c} for i, c in cands[:5]
        ] + [{"type": "payment", "id": str(p.id), "label": p.provider, "confidence": 0.6} for p in free[:3]]
        return False
    bills = list(
        (
            await session.execute(
                select(Bill).where(
                    Bill.amount_minor == -tx.amount_minor,
                    Bill.currency == tx.currency,
                    Bill.status.in_(("open", "approved", "paid")),
                )
            )
        ).scalars()
    )
    taken = set(
        (
            await session.execute(select(BankTransaction.matched_id).where(BankTransaction.matched_type == "bill"))
        ).scalars()
    )
    open_bills = [b for b in bills if str(b.id) not in taken]
    named = [b for b in open_bills if b.supplier.upper() in tx.description.upper()]
    pick = named if len(named) == 1 else (open_bills if len(open_bills) == 1 else [])
    if pick:
        await _settle_bill(session, business, tx, pick[0], 1.0 if named else 0.9)
        return True
    tx.suggestions = [{"type": "bill", "id": str(b.id), "label": b.supplier, "confidence": 0.6} for b in open_bills[:5]]
    return False


async def _open_day(session: AsyncSession, business: Business, day: date) -> date:
    return await books.open_day(session, business, day)


async def _settle_invoice(
    session: AsyncSession, business: Business, tx: BankTransaction, inv: Invoice, confidence: float
) -> None:
    """Money in for an invoice nobody recorded: record it as a bank payment, which books it the usual way."""
    from projectx.modules.gtm.crm.payments import record_payment

    await record_payment(
        session,
        business,
        provider="bank",
        external_id=f"bank:{tx.id}",
        amount_minor=tx.amount_minor,
        currency=tx.currency,
        contact_id=inv.contact_id,
        description=f"Bank: {inv.number}",
        paid_at=datetime.combine(tx.posted_on, time(12), tzinfo=UTC),
        actor=AGENT,
        meta={"invoice_id": str(inv.id), "bank_transaction_id": str(tx.id)},
    )
    await _mark(session, business, tx, "invoice", str(inv.id), confidence)


async def _settle_bill(
    session: AsyncSession, business: Business, tx: BankTransaction, bill: Bill, confidence: float
) -> None:
    if bill.status != "paid":  # paid outside the platform: book it now
        credit_side = {"payroll": books.PAYROLL_LIAB, "tax": books.TAX}.get(bill.category, books.AP)
        await books.post(
            session,
            business.id,
            entry_date=await _open_day(session, business, tx.posted_on),
            memo=f"Paid {bill.supplier} (bank)",
            source=("bill", bill.id, "pay"),
            currency=bill.currency,
            lines=[(credit_side, bill.amount_minor, 0), (books.CASH, 0, bill.amount_minor)],
        )
        bill.status, bill.paid_at = "paid", utcnow()
        if bill.decision_id is not None:  # nobody should be asked to pay what the bank shows as paid
            from projectx.spine.decisions import service as decisions

            with contextlib.suppress(NotFound):
                await decisions.cancel(
                    session, business.id, bill.decision_id, reason="Already paid: seen on the bank statement."
                )
    await _mark(session, business, tx, "bill", str(bill.id), confidence)


async def _mark(
    session: AsyncSession, business: Business, tx: BankTransaction, kind: str, ref: str, confidence: float
) -> None:
    tx.status, tx.matched_type, tx.matched_id, tx.confidence, tx.suggestions = "matched", kind, ref, confidence, []
    await append(
        session,
        business_id=business.id,
        type="finance.bank.matched",
        actor=AGENT,
        subject=("bank_transaction", tx.id),
        data={"transaction_id": str(tx.id), "status": "matched", "matched_type": kind},
    )


async def match_all(services: Services, business_id: uuid.UUID) -> dict[str, int]:
    from projectx.modules.finance.collect import payouts

    matched = left = 0
    async with services.db.tenant(business_id) as session:
        since = await session.scalar(
            select(func.min(BankTransaction.posted_on)).where(
                BankTransaction.status == "unmatched", BankTransaction.amount_minor > 0
            )
        )
    sent = await payouts(services, business_id, since - timedelta(days=7)) if since else []
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        assert business is not None
        rows = list(
            (
                await session.execute(
                    select(BankTransaction)
                    .where(BankTransaction.status == "unmatched")
                    .order_by(BankTransaction.posted_on)
                    .with_for_update()
                )
            ).scalars()
        )
        for tx in rows:
            if await _match_one(session, business, tx, sent):
                matched += 1
            else:
                left += 1
    return {"matched": matched, "unmatched": left}


def _ref_id(ref: str) -> uuid.UUID:
    try:
        return uuid.UUID(ref)
    except ValueError:
        raise ValidationFailed("Pick the invoice, bill or payment from the list") from None


async def confirm(
    session: AsyncSession, business: Business, tx_id: uuid.UUID, *, kind: str, ref: str | None, account: str | None
) -> BankTransaction:
    """A person matches a line: to a suggested invoice, bill or payment, to an account, or sets it aside."""
    from projectx.spine.twin.models import Payment

    tx = await session.get(BankTransaction, tx_id, with_for_update=True)
    if tx is None:
        raise NotFound("Bank line not found")
    if tx.status != "unmatched":
        raise Conflict(f"This line is already {tx.status}")
    if kind == "ignore":
        tx.status = "ignored"
        return tx
    if kind == "invoice" and ref:
        inv = await session.get(Invoice, _ref_id(ref))
        if inv is None or inv.currency != tx.currency or tx.amount_minor <= 0:
            raise ValidationFailed("That invoice doesn't fit this line")
        await _settle_invoice(session, business, tx, inv, 1.0)
    elif kind == "bill" and ref:
        bill = await session.get(Bill, _ref_id(ref))
        if bill is None or bill.amount_minor != -tx.amount_minor or bill.currency != tx.currency:
            raise ValidationFailed("That bill doesn't fit this line")
        if await session.scalar(
            select(BankTransaction.id).where(
                BankTransaction.matched_type == "bill", BankTransaction.matched_id == str(bill.id)
            )
        ):
            raise ValidationFailed("That bill is already matched to another bank line")
        await _settle_bill(session, business, tx, bill, 1.0)
    elif kind == "payment" and ref:
        p = await session.get(Payment, _ref_id(ref))
        if p is None or p.amount_minor != tx.amount_minor:
            raise ValidationFailed("That payment doesn't fit this line")
        await _mark(session, business, tx, "payment", ref, 1.0)
    elif kind == "account" and account:
        code = (INCOME_ACCOUNTS if tx.amount_minor > 0 else EXPENSE_ACCOUNTS).get(account)
        if code is None:
            raise ValidationFailed(
                f"Choose one of: {', '.join(INCOME_ACCOUNTS if tx.amount_minor > 0 else EXPENSE_ACCOUNTS)}"
            )
        amount = abs(tx.amount_minor)
        lines = (
            [(books.CASH, amount, 0), (code, 0, amount)]
            if tx.amount_minor > 0
            else [
                (code, amount, 0),
                (books.CASH, 0, amount),
            ]
        )
        await books.post(
            session,
            business.id,
            entry_date=await _open_day(session, business, tx.posted_on),
            memo=tx.description[:300] or "Bank line",
            source=("bank", tx.id, "categorise"),
            currency=tx.currency,
            lines=lines,
        )
        await _mark(session, business, tx, "account", account, 1.0)
    else:
        raise ValidationFailed("Say what this line is: invoice, bill, payment, account or ignore")
    return tx


# ---------------------------------------------------------------- the month-end close


def period_of(d: date) -> str:
    return d.strftime("%Y-%m")


def bounds(period: str) -> tuple[date, date]:
    start = date.fromisoformat(f"{period}-01")
    end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return start, end


# What each check is called when a person has to be told it failed.
CHECK_WORDS = {
    "a_bank_account_is_connected": "add a bank account",
    "every_bank_line_matched_or_set_aside": "some bank lines in that month are not sorted yet",
    "books_agree_with_the_bank": "the bank and the books do not show the same cash",
    "no_draft_invoices_left_in_the_month": "an invoice written in that month was never sent",
}


def _not_ready(check: dict[str, Any]) -> str:
    return "; ".join(CHECK_WORDS.get(k, k.replace("_", " ")) for k, ok in check["checks"].items() if not ok)


async def checklist(session: AsyncSession, business: Business, period: str) -> dict[str, Any]:
    start, end = bounds(period)
    unmatched = int(
        await session.scalar(
            select(func.count())
            .select_from(BankTransaction)
            .where(
                BankTransaction.status == "unmatched",
                BankTransaction.posted_on >= start,
                BankTransaction.posted_on <= end,
            )
        )
        or 0
    )
    accounts = list((await session.execute(select(BankAccount).where(BankAccount.status == "active"))).scalars())
    bank_balance = 0
    known = True
    for acc in accounts:
        last = await session.scalar(
            select(BankTransaction.balance_minor)
            .where(
                BankTransaction.bank_account_id == acc.id,
                BankTransaction.posted_on <= end,
                BankTransaction.balance_minor.is_not(None),
            )
            .order_by(BankTransaction.posted_on.desc(), BankTransaction.created_at.desc())
            .limit(1)
        )
        if last is not None:
            bank_balance += int(last)
        elif await session.scalar(
            select(func.count())
            .select_from(BankTransaction)
            .where(BankTransaction.bank_account_id == acc.id, BankTransaction.posted_on <= end)
        ):
            known = False  # it has lines by then, but the bank never said what was left
        # an account with no lines yet by the end of the month held nothing the books could know of
    after = end + timedelta(days=1)  # the books are read up to, not including, a day
    book_cash = (await books.balances(session, end=after)).get(books.CASH, 0)
    # A draft has no issue date yet, so it belongs to the month it was written in.
    draft_invoices = int(
        await session.scalar(
            select(func.count())
            .select_from(Invoice)
            .where(
                Invoice.status == "draft",
                Invoice.created_at >= datetime.combine(start, time.min, tzinfo=UTC),
                Invoice.created_at < datetime.combine(after, time.min, tzinfo=UTC),
            )
        )
        or 0
    )
    checks = {
        "a_bank_account_is_connected": bool(accounts),
        "every_bank_line_matched_or_set_aside": unmatched == 0,
        "books_agree_with_the_bank": known and bank_balance == book_cash,
        "no_draft_invoices_left_in_the_month": draft_invoices == 0,
    }
    return {
        "period": period,
        "ready": all(checks.values()),
        "checks": checks,
        "unmatched": unmatched,
        "bank_balance_minor": bank_balance if known else None,
        "book_cash_minor": book_cash,
        "difference_minor": (bank_balance - book_cash) if known else None,
        "draft_invoices": draft_invoices,
    }


async def propose_close(services: Services, business_id: uuid.UUID, period: str) -> MonthClose:
    from projectx.spine.decisions.service import Proposal, propose

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        assert business is not None
        settings = await books.setup(session, business)
        start, end = bounds(period)
        if end >= today_in(business.timezone):
            raise ValidationFailed("A month can be closed once it has ended")
        if settings.locked_through and end <= settings.locked_through:
            raise Conflict("That month is already closed")
        check = await checklist(session, business, period)
        if not check["ready"]:
            raise Conflict("Not ready to close: " + _not_ready(check))
        row = await session.scalar(select(MonthClose).where(MonthClose.period == period).with_for_update())
        if row is not None and row.status == "proposed" and row.decision_id is not None:
            from projectx.spine.decisions.models import Decision

            waiting = await session.get(Decision, row.decision_id)
            if waiting is not None and waiting.status == "pending":  # one card is enough
                raise Conflict("Closing that month is already waiting for a yes")
        if row is None:
            row = MonthClose(business_id=business_id, period=period)
            session.add(row)
        row.checks = check
        row.report = {
            "profit_and_loss": await books.profit_and_loss(session, start, end + timedelta(days=1)),
            "balance_sheet": await books.balance_sheet(session),
        }
        row.status = "proposed"
        await session.flush()
        out = await propose(
            session,
            business_id,
            Proposal(
                action_type=CLOSE.key,
                title=f"Close {period}",
                summary=f"Every bank line is matched and the books agree with the bank. Net "
                f"{format_money(row.report['profit_and_loss']['net_minor'], business.currency)}.",
                payload={"period": period, "close_id": str(row.id)},
                subject=("month_close", row.id),
                requested_by="pack:finance.books",
            ),
        )
        row.decision_id = out.decision_id
        await session.flush()
        session.expunge(row)
    return row


@executor(CLOSE.key)
async def _close(ctx: ExecutionContext) -> ExecutionResult:
    period = ctx.payload["period"]
    async with ctx.services.db.tenant(ctx.business_id) as session:
        business = await session.get(Business, ctx.business_id)
        row = await session.get(MonthClose, uuid.UUID(ctx.payload["close_id"]), with_for_update=True)
        assert business is not None
        assert row is not None
        settings = await session.get(FinanceSettings, ctx.business_id, with_for_update=True)
        assert settings is not None
        _start, end = bounds(period)
        check = await checklist(session, business, period)
        if not check["ready"]:  # something arrived since the card was made
            from projectx.spine.jobs.registry import PermanentFailure

            raise PermanentFailure("Not ready any more: " + _not_ready(check))
        previous = settings.locked_through
        settings.locked_through = max(end, previous) if previous else end
        today = today_in(business.timezone)
        row.status, row.closed_at, row.days_to_close = "closed", utcnow(), (today - end).days
        await append(
            session,
            business_id=ctx.business_id,
            type="finance.month.closed",
            actor=AGENT,
            subject=("month_close", row.id),
            data={"period": period, "status": "closed", "unmatched": 0, "days_to_close": row.days_to_close},
        )
    return ExecutionResult(
        data={"period": period, "days_to_close": row.days_to_close},
        undo_payload={
            "period": period,
            "close_id": str(row.id),
            "previous": previous.isoformat() if previous else None,
        },
        summary=f"Closed {period}.",
    )


@undoer(CLOSE.key)
async def _reopen(ctx: ExecutionContext) -> dict[str, Any]:
    u = ctx.undo_payload or {}
    async with ctx.services.db.tenant(ctx.business_id) as session:
        settings = await session.get(FinanceSettings, ctx.business_id, with_for_update=True)
        row = await session.get(MonthClose, uuid.UUID(u["close_id"]), with_for_update=True)
        assert settings is not None
        assert row is not None
        settings.locked_through = date.fromisoformat(u["previous"]) if u.get("previous") else None
        row.status = "reopened"
        await append(
            session,
            business_id=ctx.business_id,
            type="finance.month.reopened",
            actor=AGENT,
            subject=("month_close", row.id),
            data={"period": u["period"], "status": "reopened"},
        )
    return {"reopened": u["period"]}


async def daily(services: Services, business_id: uuid.UUID) -> None:
    """Pull feeds, match what's certain, and once last month is ready, put its close on the founder's queue."""
    async with services.db.tenant(business_id) as session:
        accounts = [a.id for a in (await session.execute(select(BankAccount))).scalars() if a.provider in FEEDS]
        business = await session.get(Business, business_id)
        assert business is not None
        today = today_in(business.timezone)
        last = period_of(today.replace(day=1) - timedelta(days=1))
        has_bank = bool(await session.scalar(select(func.count()).select_from(BankAccount)))
        existing = await session.scalar(select(MonthClose).where(MonthClose.period == last))
        ready = has_bank and existing is None and (await checklist(session, business, last))["ready"]
    for account_id in accounts:
        await sync(services, business_id, account_id)
    await match_all(services, business_id)
    if ready:
        await propose_close(services, business_id, last)


def tx_view(t: BankTransaction) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "bank_account_id": str(t.bank_account_id),
        "posted_on": t.posted_on.isoformat(),
        "amount_minor": t.amount_minor,
        "currency": t.currency,
        "description": t.description,
        "balance_minor": t.balance_minor,
        "status": t.status,
        "matched": {"type": t.matched_type, "id": t.matched_id, "confidence": t.confidence}
        if t.status == "matched"
        else None,
        "suggestions": t.suggestions,
    }


def close_view(c: MonthClose) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "period": c.period,
        "status": c.status,
        "checks": c.checks,
        "report": c.report,
        "decision_id": str(c.decision_id) if c.decision_id else None,
        "days_to_close": c.days_to_close,
    }
