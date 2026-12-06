"""Import a business's history at onboarding (blueprint §14 stage 3: "onboarding that connects apps, imports history
and sets rules in under an hour").

Three kinds of file, as CSV (one header row): ``contacts``, ``invoices`` and ``bills`` (money going out). Each import
is two steps. ``preview`` reads and checks every row without writing anything and says exactly what would happen: how
many rows, which are wrong and why, the totals and the date range. ``commit`` (the owner, after the preview) runs it in
the background in small batches, so a large file never blocks anything.

What an import does and never does:
- Books and ledger. Invoices and bills are booked on their own past dates (receivable and revenue on the issue date,
  cash on the paid date; the same entries as live work), and recorded in the ledger at those dates, so revenue
  history, forecasts and the prediction model see them. Dates on or before a closed month are rejected row by row.
- No reactions. Events from an import are recorded without being delivered, so no thank-you, reminder, nurture or
  proposal comes from old records.
- Customers are never contacted. Imported contacts have no consent (they are not newsletter subscribers), and open
  invoices are not chased unless the owner chose ``chase_open`` in the preview step.
- Repeatable. Every row has a stable key, so uploading the same file again changes nothing.
- Private. The file's text is kept only until the import finishes, then deleted; row errors keep a row number and a
  reason, never the row.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.modules.finance import books
from projectx.modules.finance.bank import _date, _minor
from projectx.modules.finance.models import Bill, FinanceSettings, Invoice
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact

log = structlog.get_logger("history_import")
KINDS = ("contacts", "invoices", "bills")
MAX_ROWS = 5000
MAX_BYTES = 2_000_000
BATCH = 100
MAX_ERRORS_KEPT = 50
OLDEST_YEARS = 25
SYSTEM = Actor.system("history_import")
TRUE = {"yes", "y", "true", "1", "paid", "x"}


class HistoryImport(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "history_imports"

    kind: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(10), default="previewed")  # previewed | running | done | failed
    options: Mapped[dict[str, Any]] = mapped_column(default=dict)
    source: Mapped[str | None] = mapped_column(Text)  # the file's text; deleted when the import ends
    file_hash: Mapped[str] = mapped_column(String(64))
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    ok_rows: Mapped[int] = mapped_column(Integer, default=0)
    done_rows: Mapped[int] = mapped_column(Integer, default=0)  # rows handled so far (written or already there)
    created_rows: Mapped[int] = mapped_column(Integer, default=0)
    skipped_rows: Mapped[int] = mapped_column(Integer, default=0)  # already there: same file again
    errors: Mapped[list[Any]] = mapped_column(default=list)  # [{row, reason}] (first few)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[dict[str, Any]] = mapped_column(default=dict)
    finished_at: Mapped[datetime | None]


class ImportEvent(EventData):
    import_id: str
    kind: str
    status: str
    rows: int


register_event("spine.history.imported", "A history import finished (counts only)", ImportEvent)


# ---------------------------------------------------------------- reading the file


@dataclass
class Row:
    n: int  # the row number in the file (header is row 1)
    key: str
    values: dict[str, Any]


ALIASES: dict[str, tuple[str, ...]] = {
    "email": ("email", "e-mail", "email_address", "customer_email"),
    "name": ("name", "customer", "customer_name", "contact", "full_name"),
    "company": ("company", "organisation", "organization"),
    "phone": ("phone", "mobile", "telephone"),
    "type": ("type", "stage", "status"),
    "tags": ("tags", "labels"),
    "number": ("number", "invoice_number", "invoice_no", "invoice", "no"),
    "date": ("date", "issue_date", "invoice_date", "bill_date"),
    "due": ("due", "due_date"),
    "total": ("total", "amount", "gross", "value"),
    "paid_on": ("paid_on", "paid_date", "date_paid", "paid"),
    "currency": ("currency", "ccy"),
    "description": ("description", "memo", "details", "item"),
    "supplier": ("supplier", "vendor", "payee", "name"),
    "category": ("category", "type"),
}
REQUIRED = {
    "contacts": (),
    "invoices": ("date", "total"),
    "bills": ("supplier", "date", "total"),
}


def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", h.strip().lower()).strip("_")


def read(kind: str, text: str) -> tuple[list[dict[str, str]], dict[str, str]]:
    """Rows as dicts keyed by our column names, plus which of the file's columns were used."""
    if kind not in KINDS:
        raise ValidationFailed(f"Import one of: {', '.join(KINDS)}")
    if len(text.encode()) > MAX_BYTES:
        raise ValidationFailed("The file is over 2 MB; split it")
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not reader.fieldnames:
        raise ValidationFailed("The file has no header row")
    by_norm = {_norm(h): h for h in reader.fieldnames if h}
    used: dict[str, str] = {}
    for ours, names in ALIASES.items():
        found = next((by_norm[n] for n in names if n in by_norm), None)
        if found is not None:
            used[ours] = found
    missing = [c for c in REQUIRED[kind] if c not in used]
    if missing:
        raise ValidationFailed(f"The file needs a column for: {', '.join(missing)}")
    rows: list[dict[str, str]] = []
    for raw in reader:
        rows.append({ours: (raw.get(col) or "").strip() for ours, col in used.items()})
        if len(rows) > MAX_ROWS:
            raise ValidationFailed(f"At most {MAX_ROWS} rows per file; split it")
    if not rows:
        raise ValidationFailed("The file has no rows")
    return rows, used


def _day(text: str, today: date, what: str) -> date:
    d = _date(text)
    if d > today:
        raise ValidationFailed(f"{what} is in the future")
    if d < today - timedelta(days=366 * OLDEST_YEARS):
        raise ValidationFailed(f"{what} is more than {OLDEST_YEARS} years ago")
    return d


def _email(text: str) -> str | None:
    t = text.strip().lower()
    if not t:
        return None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", t):
        raise ValidationFailed("Not an email address")
    return t


def _currency(text: str, default: str) -> str:
    c = (text or default).strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", c):
        raise ValidationFailed("Currency is a 3-letter code")
    return c


def _paid_on(text: str, issue: date, today: date) -> date | None:
    t = text.strip()
    if not t or t.lower() in {"no", "n", "false", "0", "open", "unpaid"}:
        return None
    if t.lower() in TRUE:
        return issue
    d = _day(t, today, "Paid date")
    if d < issue:
        raise ValidationFailed("Paid before it was issued")
    return d


def _key(kind: str, values: dict[str, str], seen: dict[str, int]) -> str:
    base = hashlib.sha256((kind + "|" + "|".join(f"{k}={values[k]}" for k in sorted(values))).encode()).hexdigest()
    seen[base] = seen.get(base, 0) + 1  # two identical rows in a file are two real records
    return f"import:{base[:32]}:{seen[base]}"


def check(kind: str, raw: dict[str, str], *, today: date, default_currency: str) -> dict[str, Any]:
    """Validate one row into typed values; raises ValidationFailed with a reason a person can act on."""
    if kind == "contacts":
        email, phone = _email(raw.get("email", "")), raw.get("phone", "")[:32] or None
        if not (email or phone):
            raise ValidationFailed("Needs an email or a phone number")
        kind_word = raw.get("type", "").lower()
        stage = "customer" if kind_word in {"customer", "client", "customers"} else "lead"
        tags = [t.strip()[:50] for t in re.split(r"[;|]", raw.get("tags", "")) if t.strip()][:20]
        return {
            "email": email,
            "phone": phone,
            "name": raw.get("name", "")[:200] or None,
            "company": raw.get("company", "")[:200] or None,
            "stage": stage,
            "tags": tags,
        }
    issue = _day(raw["date"], today, "Date")
    total = _minor(raw["total"])
    if total <= 0:
        raise ValidationFailed("The amount must be more than zero")
    due = _day(raw["due"], today + timedelta(days=366), "Due date") if raw.get("due") else None
    paid = _paid_on(raw.get("paid_on", ""), issue, today)
    cur = _currency(raw.get("currency", ""), default_currency)
    if kind == "invoices":
        return {
            "issue": issue,
            "due": due or issue + timedelta(days=14),
            "total": total,
            "paid": paid,
            "currency": cur,
            "email": _email(raw.get("email", "")),
            "name": raw.get("name", "")[:200],
            "number": raw.get("number", "")[:30],
            "description": (raw.get("description") or "Imported invoice")[:300],
        }
    return {
        "issue": issue,
        "due": due or issue,
        "total": total,
        "paid": paid,
        "currency": cur,
        "supplier": raw["supplier"][:200] or "Unknown supplier",
        "category": (raw.get("category", "").lower() or "other")[:30],
    }


def examine(
    kind: str, text: str, *, today: date, default_currency: str
) -> tuple[list[Row], list[dict[str, Any]], dict[str, Any]]:
    rows, used = read(kind, text)
    good: list[Row] = []
    errors: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for i, raw in enumerate(rows, start=2):
        try:
            values = check(kind, raw, today=today, default_currency=default_currency)
        except ValidationFailed as exc:
            errors.append({"row": i, "reason": exc.detail[:200]})
            continue
        good.append(Row(i, _key(kind, raw, seen), values))
    return good, errors, _summary(kind, good, used)


def _summary(kind: str, good: list[Row], used: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {"columns_used": used}
    if kind == "contacts":
        out["customers"] = sum(1 for r in good if r.values["stage"] == "customer")
        out["without_email"] = sum(1 for r in good if not r.values["email"])
        return out
    dates = [r.values["issue"] for r in good]
    out["from"], out["to"] = (min(dates).isoformat(), max(dates).isoformat()) if dates else (None, None)
    out["paid_minor"] = sum(r.values["total"] for r in good if r.values["paid"])
    out["open_minor"] = sum(r.values["total"] for r in good if not r.values["paid"])
    out["open_rows"] = sum(1 for r in good if not r.values["paid"])
    out["currencies"] = sorted({r.values["currency"] for r in good})
    return out


# ---------------------------------------------------------------- the two steps


async def preview(
    session: AsyncSession, business: Business, kind: str, text: str, *, chase_open: bool = False
) -> HistoryImport:
    good, errors, summary = examine(kind, text, today=today_in(business.timezone), default_currency=business.currency)
    total = len(good) + len(errors)
    imp = HistoryImport(
        business_id=business.id,
        kind=kind,
        options={"chase_open": bool(chase_open)},
        source=text,
        file_hash=hashlib.sha256(text.encode()).hexdigest(),
        total_rows=total,
        ok_rows=len(good),
        errors=errors[:MAX_ERRORS_KEPT],
        error_count=len(errors),
        summary=summary,
    )
    session.add(imp)
    await session.flush()
    return imp


async def commit(session: AsyncSession, business: Business, import_id: uuid.UUID) -> HistoryImport:
    imp = await session.get(HistoryImport, import_id, with_for_update=True)
    if imp is None:
        raise NotFound("Import not found")
    if imp.status != "previewed":
        raise Conflict(f"This import is already {imp.status}")
    if imp.ok_rows == 0:
        raise ValidationFailed("There is nothing valid to import; fix the file and preview again")
    imp.status = "running"
    await enqueue(
        session,
        "spine.history.run",
        {"import_id": str(imp.id)},
        business_id=business.id,
        idempotency_key=f"history-import:{imp.id}",
    )
    return imp


# ---------------------------------------------------------------- writing


def _at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 12, tzinfo=UTC)


async def _contact(session: AsyncSession, business: Business, values: dict[str, Any], key: str) -> tuple[Contact, bool]:
    found = None
    if values["email"]:
        found = await session.scalar(select(Contact).where(Contact.email == values["email"]))
    if found is None and values["phone"]:
        found = await session.scalar(select(Contact).where(Contact.phone == values["phone"]))
    if found is not None:
        return found, False
    c = Contact(
        business_id=business.id,
        email=values["email"],
        phone=values["phone"],
        name=values["name"],
        company=values.get("company"),
        handles={},
        stage=values["stage"],
        status="won" if values["stage"] == "customer" else "new",
        source="import",
        attributes={},
        tags=values["tags"],
        referral_code=uuid.uuid4().hex[:8].upper(),
        email_status="unknown",  # no consent: an import never makes anyone a subscriber
        last_activity_at=utcnow(),
    )
    session.add(c)
    await session.flush()
    await append(
        session,
        business_id=business.id,
        type="gtm.contact.created",
        actor=SYSTEM,
        subject=("contact", c.id),
        data={"contact_id": str(c.id), "source": "import", "stage": c.stage, "campaign_id": None},
        idempotency_key=f"{key}:contact",
        dispatch=False,
    )
    return c, True


def _split_tax(total: int, rate_bp: int) -> tuple[int, int]:
    net = total * 10000 // (10000 + rate_bp)
    return net, total - net


async def _invoice(
    session: AsyncSession, business: Business, settings: FinanceSettings, row: Row, *, chase_open: bool
) -> bool:
    v = row.values
    if await session.scalar(select(Invoice.id).where(Invoice.source_key == row.key)):
        return False
    contact_id = None
    if v["email"]:
        contact, _ = await _contact(
            session,
            business,
            {
                "email": v["email"],
                "phone": None,
                "name": v["name"] or None,
                "company": None,
                "stage": "customer",
                "tags": [],
            },
            row.key,
        )
        contact_id = contact.id
    net, tax = _split_tax(v["total"], settings.tax_rate_bp)
    number = v["number"] or f"IMP-{row.key.split(':')[1][:8].upper()}-{row.key.rsplit(':', 1)[1]}"
    if await session.scalar(select(Invoice.id).where(Invoice.number == number)):
        raise ValidationFailed(f"Invoice number {number} already exists")
    paid = v["paid"]
    inv = Invoice(
        business_id=business.id,
        number=number,
        contact_id=contact_id,
        source_key=row.key,
        currency=v["currency"],
        lines=[{"description": v["description"], "quantity": 1, "unit_minor": net, "amount_minor": net}],
        subtotal_minor=net,
        tax_rate_bp=settings.tax_rate_bp,
        tax_minor=tax,
        total_minor=v["total"],
        paid_minor=v["total"] if paid else 0,
        issue_date=v["issue"],
        due_date=v["due"],
        status="paid" if paid else "sent",
        paid_at=_at(paid) if paid else None,
        reminders_sent=[] if (paid or chase_open) else list(settings.dunning_days),
        escalated_at=None if (paid or chase_open) else _at(v["issue"]),  # imported open invoices aren't chased
        notes="Imported" + (f" (customer: {v['name']})" if v["name"] and not v["email"] else ""),
    )
    session.add(inv)
    await session.flush()
    await books.post(
        session,
        business.id,
        entry_date=v["issue"],
        memo=f"Invoice {number} (imported)",
        source=("invoice", inv.id, "issue"),
        currency=inv.currency,
        lines=[(books.AR, inv.total_minor, 0), (books.REVENUE, 0, net), (books.TAX, 0, tax)],
    )
    data = {
        "invoice_id": str(inv.id),
        "status": "",
        "total_minor": inv.total_minor,
        "currency": inv.currency,
        "contact_id": str(contact_id) if contact_id else None,
        "deal_id": None,
    }
    for kind, status, day in (("created", "draft", v["issue"]), ("sent", "sent", v["issue"])):
        await append(
            session,
            business_id=business.id,
            type=f"finance.invoice.{kind}",
            actor=SYSTEM,
            subject=("invoice", inv.id),
            occurred_at=_at(day),
            data={**data, "status": status},
            idempotency_key=f"{row.key}:{kind}",
            dispatch=False,
        )
    if paid:
        await books.post(
            session,
            business.id,
            entry_date=paid,
            memo=f"Payment for {number} (imported)",
            source=("payment", inv.id, "import"),
            currency=inv.currency,
            lines=[(books.CASH, inv.total_minor, 0), (books.AR, 0, inv.total_minor)],
        )
        await append(
            session,
            business_id=business.id,
            type="finance.invoice.paid",
            actor=SYSTEM,
            subject=("invoice", inv.id),
            occurred_at=_at(paid),
            data={**data, "status": "paid"},
            idempotency_key=f"{row.key}:paid",
            dispatch=False,
        )
    return True


EXPENSE = {"software": books.SOFTWARE, "cost": books.COST, "payroll": books.SALARIES}


async def _bill(session: AsyncSession, business: Business, row: Row) -> bool:
    v = row.values
    if await session.scalar(select(Bill.id).where(Bill.source_key == row.key)):
        return False
    paid = v["paid"]
    bill = Bill(
        business_id=business.id,
        supplier=v["supplier"],
        category=v["category"],
        source_key=row.key,
        currency=v["currency"],
        amount_minor=v["total"],
        due_date=v["due"],
        status="paid" if paid else "open",
        paid_at=_at(paid) if paid else None,
        notes="Imported",
    )
    session.add(bill)
    await session.flush()
    await books.post(
        session,
        business.id,
        entry_date=v["issue"],
        memo=f"Bill: {v['supplier']} (imported)",
        source=("bill", bill.id, "book"),
        currency=bill.currency,
        lines=[(EXPENSE.get(v["category"], books.OTHER), v["total"], 0), (books.AP, 0, v["total"])],
    )
    data = {
        "bill_id": str(bill.id),
        "status": "open",
        "amount_minor": v["total"],
        "currency": bill.currency,
        "category": bill.category,
    }
    await append(
        session,
        business_id=business.id,
        type="finance.bill.created",
        actor=SYSTEM,
        subject=("bill", bill.id),
        occurred_at=_at(v["issue"]),
        data=data,
        idempotency_key=f"{row.key}:created",
        dispatch=False,
    )
    if paid:
        await books.post(
            session,
            business.id,
            entry_date=paid,
            memo=f"Paid {v['supplier']} (imported)",
            source=("bill", bill.id, "import_payment"),
            currency=bill.currency,
            lines=[(books.AP, v["total"], 0), (books.CASH, 0, v["total"])],
        )
        await append(
            session,
            business_id=business.id,
            type="finance.bill.paid",
            actor=SYSTEM,
            subject=("bill", bill.id),
            occurred_at=_at(paid),
            data={**data, "status": "paid"},
            idempotency_key=f"{row.key}:paid",
            dispatch=False,
        )
    return True


async def _write(session: AsyncSession, business: Business, kind: str, row: Row, *, chase_open: bool) -> bool:
    if kind == "contacts":
        _, created = await _contact(session, business, row.values, row.key)
        return created
    if kind == "invoices":
        settings = await books.setup(session, business)
        return await _invoice(session, business, settings, row, chase_open=chase_open)
    await books.setup(session, business)
    return await _bill(session, business, row)


@job("spine.history.run", max_attempts=3, timeout_s=900, priority=20)
async def run(ctx: JobContext) -> dict[str, Any] | None:
    business_id = ctx.require_business()
    import_id = uuid.UUID(ctx.payload["import_id"])
    async with ctx.services.db.tenant(business_id) as session:
        imp = await session.get(HistoryImport, import_id)
        business = await session.get(Business, business_id)
        if imp is None or business is None or imp.status != "running" or imp.source is None:
            return None
        kind, text, chase = imp.kind, imp.source, bool(imp.options.get("chase_open"))
        start = imp.done_rows
        currency, tz = business.currency, business.timezone
    good, _errors, _ = examine(kind, text, today=today_in(tz), default_currency=currency)
    failed: list[dict[str, Any]] = []
    for lo in range(start, len(good), BATCH):
        chunk = good[lo : lo + BATCH]
        created = skipped = 0
        async with ctx.services.db.tenant(business_id) as session:
            business = await session.get(Business, business_id)
            imp = await session.get(HistoryImport, import_id, with_for_update=True)
            if business is None or imp is None:
                raise NotFound("Import not found")
            for row in chunk:
                try:
                    async with session.begin_nested():
                        if await _write(session, business, kind, row, chase_open=chase):
                            created += 1
                        else:
                            skipped += 1
                except ValidationFailed as exc:
                    failed.append({"row": row.n, "reason": exc.detail[:200]})
            imp.done_rows = lo + len(chunk)
            imp.created_rows += created
            imp.skipped_rows += skipped
    async with ctx.services.db.tenant(business_id) as session:
        imp = await session.get(HistoryImport, import_id, with_for_update=True)
        assert imp is not None
        imp.errors = [*imp.errors, *failed][:MAX_ERRORS_KEPT]
        imp.error_count += len(failed)
        imp.status, imp.source, imp.finished_at = "done", None, utcnow()  # the file's text is not kept
        imp.summary = {**imp.summary, "created": imp.created_rows, "already_there": imp.skipped_rows}
        await append(
            session,
            business_id=business_id,
            type="spine.history.imported",
            actor=SYSTEM,
            subject=("history_import", imp.id),
            data={"import_id": str(imp.id), "kind": kind, "status": "done", "rows": imp.created_rows},
        )
        await notify(
            session,
            business_id,
            kind="onboarding.import_done",
            title=f"Your {kind} import finished: {imp.created_rows} added",
            body=f"{imp.skipped_rows} were already there, {imp.error_count} had problems.",
            link="/onboarding/import",
        )
    return {"created": imp.created_rows, "skipped": imp.skipped_rows, "errors": imp.error_count}


def view(imp: HistoryImport) -> dict[str, Any]:
    return {
        "id": str(imp.id),
        "kind": imp.kind,
        "status": imp.status,
        "options": imp.options,
        "rows": imp.total_rows,
        "valid_rows": imp.ok_rows,
        "done_rows": imp.done_rows,
        "created": imp.created_rows,
        "already_there": imp.skipped_rows,
        "problems": imp.errors,
        "problem_count": imp.error_count,
        "summary": imp.summary,
        "finished_at": imp.finished_at.isoformat() if imp.finished_at else None,
    }


async def total_rows(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.coalesce(func.sum(HistoryImport.created_rows), 0))) or 0)
