"""Keeping the accountant's app (Zoho Books, QuickBooks or Xero) in step with the invoices made here.

Out: customers, invoices once they are sent, voids, credit notes and every payment, each exactly once. In: payments the
accountant records over there, so a customer who paid by bank isn't reminded. Our own books stay complete either way;
this only saves typing things twice.

It starts when the owner turns it on, from a date they choose. What can't be copied (a number that clashes, a tax with
no match) is listed with the app's own words and doesn't hold up the rest. Refund payouts are listed, not copied: which
bank account they left from is the accountant's to say.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from typing import Any

from sqlalchemy import Date, ForeignKey, Index, Integer, String, Text, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow
from projectx.modules.finance import accounting as acc
from projectx.modules.finance import books, gst
from projectx.modules.finance.models import Account, Invoice, JournalEntry, JournalLine
from projectx.modules.finance.selling import CreditNote
from projectx.services import Services
from projectx.spine.apps.catalog import APPS
from projectx.spine.apps.models import AppConnection
from projectx.spine.apps.service import AppClient, AppProblem
from projectx.spine.bus import BusContext, on
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, RetryLater, job, periodic
from projectx.spine.ledger.service import Actor
from projectx.spine.notifications.models import Notification
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact, Payment

OPEN_STATES = ("sent", "partially_paid", "overdue")
PER_RUN, LOOKS_PER_RUN = 100, 40
LEASE = timedelta(minutes=10)
MAX_TRIES = 6


class BookSync(TimestampMixin, Base):
    """Which accounting app and company this business's invoices are copied to, and what goes where in it."""

    __tablename__ = "fin_book_sync"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    connection_id: Mapped[uuid.UUID]
    app: Mapped[str] = mapped_column(String(40))
    company: Mapped[str] = mapped_column(String(80))  # the company's id in the app
    company_name: Mapped[str] = mapped_column(String(200), default="")
    chosen: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # sales, deposit, taxes{rate: id}
    active: Mapped[bool] = mapped_column(default=False)
    since: Mapped[date] = mapped_column(Date)
    running_until: Mapped[datetime | None]
    last_run_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)

    @property
    def book(self) -> str:
        return f"{self.app}:{self.company}"


class BookLink(IdMixin, TenantMixin, TimestampMixin, Base):
    """One record here and its twin in the accounting app, or why there isn't one yet."""

    __tablename__ = "fin_book_links"
    __table_args__ = (
        Index("uq_fin_book_links", "business_id", "book", "kind", "local_id", unique=True),
        Index("ix_fin_book_links_status", "business_id", "status"),
    )

    book: Mapped[str] = mapped_column(String(130))
    kind: Mapped[str] = mapped_column(String(10))  # customer | invoice | void | payment | credit
    local_id: Mapped[uuid.UUID]
    label: Mapped[str] = mapped_column(String(120), default="")
    external_id: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(10), default="done")  # done | problem
    error: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[datetime | None]  # empty on a problem: it stopped trying by itself
    looked_at: Mapped[datetime | None]


# ---------------------------------------------------------------- setting it up


async def connected(session: AsyncSession, connection_id: uuid.UUID) -> AppConnection:
    row = await session.get(AppConnection, connection_id)
    if row is None or row.app not in acc.APPS:
        raise NotFound("Connect Zoho Books, QuickBooks or Xero first")
    if row.status != "connected":
        raise ValidationFailed(f"{APPS[row.app].title} needs to be reconnected first")
    wanted = set(APPS[row.app].write_scopes)
    if not wanted <= set(row.scopes or []):
        raise ValidationFailed(
            f"{APPS[row.app].title} was connected for reading only. Connect it again with writing allowed.",
            code="app_needs_write",
        )
    return row


def _speaker(services: Services, business_id: uuid.UUID, row: AppConnection, sync: BookSync) -> acc.Accounting:
    return acc.APPS[row.app](AppClient(services, business_id, row), sync.company, dict(sync.chosen or {}))


def _pick(options: list[acc.Choice], *names: str) -> str | None:
    """The only option, or the one everybody has under its usual name. Otherwise the owner says."""
    if len(options) == 1:
        return options[0].id
    usual = [o for o in options if o.name.strip().lower() in names]
    return usual[0].id if len(usual) == 1 else None


def tax_key(inv: Invoice) -> str:
    """Which of the app's taxes an invoice needs: one per rate, and in India one per rate between states (IGST)."""
    igst = bool(inv.tax_lines) and inv.tax_lines[0].get("name") == "IGST"
    return f"{inv.tax_rate_bp}:igst" if igst else str(inv.tax_rate_bp)


def tax_label(key: str, india: bool = False) -> str:
    rate, _, kind = key.partition(":")
    words = f"{int(rate) / 100:g}%"
    if kind == "igst":
        return f"{words} between states (IGST)"
    return f"{words} within your state (CGST + SGST)" if india else words


def prefill(choices: acc.Choices, chosen: dict[str, Any], rates: set[str]) -> tuple[dict[str, Any], list[str]]:
    """(what goes where, what only the owner can answer)."""
    out = {k: v for k, v in chosen.items() if v}
    missing = []
    for key, options, names in (
        ("sales", choices.sales, ("sales", "services")),
        ("deposit", choices.deposit, ()),
    ):
        if out.get(key) not in {o.id for o in options} and options:
            out.pop(key, None)
            if picked := _pick(options, *names):
                out[key] = picked
        if key in choices.needs and not out.get(key):
            missing.append(key)
    taxes = dict(out.get("taxes") or {})
    known = {t.id for t in choices.taxes}
    india = any(k.endswith(":igst") for k in rates)
    for key in sorted(rates):
        if taxes.get(key) in known:
            continue
        taxes.pop(key, None)
        if picked := _same_tax(choices.taxes, key):
            taxes[key] = picked
        else:
            missing.append(f"tax {tax_label(key, india)}")
    out["taxes"] = taxes
    return out, missing


def _same_tax(taxes: list[acc.TaxChoice], key: str) -> str | None:
    """The app's one tax at this rate. Between states it must be an IGST tax; where there are several (a GST group
    and an IGST tax), the name decides."""
    rate, _, kind = key.partition(":")
    same = [t for t in taxes if t.rate_bp == int(rate)]
    if kind == "igst" or len(same) > 1:
        same = [t for t in same if ("IGST" in t.name.upper()) == (kind == "igst")]
    return same[0].id if len(same) == 1 else None


async def rates_used(session: AsyncSession, business: Business, since: date) -> set[str]:
    """The taxes the books will need, as `tax_key` names them. In India both kinds of the usual rate are asked for."""
    settings = await books.setup(session, business)
    sent = (
        await session.execute(select(Invoice).where(Invoice.issue_date >= since, Invoice.status != "draft"))
    ).scalars()
    used = {tax_key(inv) for inv in sent if inv.tax_rate_bp > 0}
    if settings.tax_rate_bp > 0:
        used.add(str(settings.tax_rate_bp))
        if (business.country or "").upper() == "IN":
            used.add(f"{settings.tax_rate_bp}:igst")
    return used


@dataclass(frozen=True)
class Setup:
    connection_id: uuid.UUID
    company: str | None = None
    since: date | None = None
    sales: str | None = None
    deposit: str | None = None
    taxes: dict[str, str] | None = None
    active: bool = True


async def set_up(services: Services, business_id: uuid.UUID, want: Setup) -> dict[str, Any]:
    async with services.db.tenant(business_id) as session:
        row = await connected(session, want.connection_id)
        business = await session.get(Business, business_id)
        assert business is not None
        sync = await session.get(BookSync, business_id)
        companies = row.settings.get("companies") or []
        company = want.company or (sync.company if sync and sync.connection_id == row.id else None)
        found = next((c for c in companies if company in (None, c["id"])), None)
        if found is None:
            raise ValidationFailed(f"{APPS[row.app].title} didn't say which company this is; connect it again")
        same = sync is not None and sync.book == f"{row.app}:{found['id']}"
        since = want.since or (sync.since if sync and same else today_in(business.timezone))
        draft = BookSync(app=row.app, company=found["id"], chosen=dict(sync.chosen) if sync and same else {})
        rates = await rates_used(session, business, since)
        speaker = _speaker(services, business_id, row, draft)
    for key, value in (("sales", want.sales), ("deposit", want.deposit)):
        if value:
            draft.chosen[key] = value
    draft.chosen["taxes"] = {**(draft.chosen.get("taxes") or {}), **(want.taxes or {})}
    try:
        choices = await speaker.choices()
    except (AppProblem, acc.Refused, acc.SlowDown) as exc:
        raise ValidationFailed(f"{speaker.title}: {exc}") from exc
    chosen, missing = prefill(choices, draft.chosen, rates)
    async with services.db.tenant(business_id) as session:
        sync = await session.get(BookSync, business_id, with_for_update=True)
        if sync is None:
            sync = BookSync(
                business_id=business_id, connection_id=row.id, app=row.app, company=found["id"], since=since
            )
            session.add(sync)
        sync.connection_id, sync.app, sync.since = row.id, row.app, since
        sync.company, sync.company_name, sync.chosen = found["id"], found["name"][:200], chosen
        sync.active, sync.last_error = want.active and not missing, None
        link = await session.get(AppConnection, row.id, with_for_update=True)
        if link is not None and link.settings.get("company") != sync.company:
            link.settings = {**link.settings, "company": sync.company}  # the AI reads the same company from now on
        await session.flush()
        if sync.active:
            await _ask_for_run(session, business_id, "setup")
        return await view(session, business_id) | {
            "missing": missing,
            "options": {
                "companies": companies,
                "sales": [{"id": c.id, "name": c.name} for c in choices.sales],
                "deposit": [{"id": c.id, "name": c.name} for c in choices.deposit],
                "taxes": [{"id": t.id, "name": t.name, "percent": t.rate_bp / 100} for t in choices.taxes],
            },
        }


async def view(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    sync = await session.get(BookSync, business_id)
    if sync is None:
        return {"app": None, "active": False}
    counts = dict(
        (
            await session.execute(
                select(BookLink.kind, func.count())
                .where(BookLink.book == sync.book, BookLink.status == "done")
                .group_by(BookLink.kind)
            )
        )
        .tuples()
        .all()
    )
    problems = (
        await session.execute(
            select(BookLink)
            .where(BookLink.book == sync.book, BookLink.status == "problem")
            .order_by(BookLink.updated_at.desc())
            .limit(100)
        )
    ).scalars()
    refunds = (
        await session.execute(
            select(CreditNote.number, CreditNote.refund_minor, Invoice.currency)
            .join(Invoice, Invoice.id == CreditNote.invoice_id)
            .where(CreditNote.refund_minor > 0, CreditNote.status == "issued", Invoice.issue_date >= sync.since)
            .order_by(CreditNote.created_at.desc())
            .limit(50)
        )
    ).all()
    return {
        "app": sync.app,
        "title": APPS[sync.app].title,
        "company": sync.company_name,
        "active": sync.active,
        "since": sync.since.isoformat(),
        "chosen": sync.chosen,
        "last_run_at": sync.last_run_at.isoformat() if sync.last_run_at else None,
        "last_error": sync.last_error,
        "copied": counts,
        "problems": [
            {"id": str(p.id), "kind": p.kind, "what": p.label, "why": p.error, "in_the_app": p.external_id is not None}
            for p in problems
        ],
        "by_hand": [f"Refund of {format_money(amount, cur)} on {number}" for number, amount, cur in refunds],
    }


async def turn_off(session: AsyncSession, business_id: uuid.UUID) -> None:
    """Stop copying. What is in the accounting app stays there, and turning it on again carries on from there."""
    sync = await session.get(BookSync, business_id, with_for_update=True)
    if sync is not None:
        sync.active = False


async def try_again(session: AsyncSession, business_id: uuid.UUID, link_id: uuid.UUID) -> None:
    link = await session.get(BookLink, link_id, with_for_update=True)
    if link is None or link.status != "problem":
        raise NotFound("That isn't waiting for anything")
    if link.external_id is not None:  # it is there, only different; the owner has looked at it
        link.status, link.error = "done", None
    else:
        link.next_try_at = utcnow()  # the count goes on: it's part of the key the app knows this request by
    await _ask_for_run(session, business_id, f"retry:{link_id}:{utcnow():%H%M%S}")


# ---------------------------------------------------------------- when it runs


async def _ask_for_run(session: AsyncSession, business_id: uuid.UUID, why: str) -> None:
    sync = await session.get(BookSync, business_id)
    if sync is None or not sync.active:
        return
    soon = utcnow() + timedelta(minutes=1)  # a payment and what it settles arrive together: one run for both
    await enqueue(
        session,
        "finance.books_run",
        business_id=business_id,
        run_at=soon,
        idempotency_key=f"books:{business_id}:{why}:{soon:%Y%m%d%H%M}",
    )


async def _changed(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        await _ask_for_run(session, ctx.business_id, "change")
    return None


for _event in ("finance.invoice.sent", "finance.invoice.voided", "finance.credit_note.issued", "gtm.payment.recorded"):
    on(_event, "finance.copy_to_accountant")(_changed)


@periodic("finance.books_hourly", every=timedelta(hours=1))
async def hourly(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        ids = (await session.execute(select(Business.id).where(Business.status == "active"))).scalars().all()
    for business_id in ids:
        async with services.db.tenant(business_id) as session:
            await _ask_for_run(session, business_id, "hourly")


@job("finance.books_run", max_attempts=5, timeout_s=540)
async def books_run(ctx: JobContext) -> None:
    assert ctx.business_id is not None
    services, business_id = ctx.services, ctx.business_id
    async with services.db.tenant(business_id) as session:
        sync = await session.get(BookSync, business_id, with_for_update=True)
        if sync is None or not sync.active:
            return
        if sync.running_until and sync.running_until > utcnow():
            raise RetryLater(60, "another run is still going")
        sync.running_until = utcnow() + LEASE
    problem: str | None = None
    try:
        await Run(services, business_id).go()
    except acc.SlowDown as exc:
        raise RetryLater(exc.seconds, "the accounting app asked to slow down") from exc
    except AppProblem as exc:
        problem = str(exc)
    finally:
        async with services.db.tenant(business_id) as session:
            sync = await session.get(BookSync, business_id, with_for_update=True)
            if sync is not None:
                sync.running_until, sync.last_run_at, sync.last_error = None, utcnow(), problem
            await _tell(session, business_id, problem)


async def _tell(session: AsyncSession, business_id: uuid.UUID, problem: str | None) -> None:
    """The owner hears about what didn't arrive, at most once a day."""
    sync = await session.get(BookSync, business_id)
    if sync is None:
        return
    stuck = list(
        (
            await session.execute(
                select(BookLink.label)
                .where(BookLink.book == sync.book, BookLink.status == "problem", BookLink.tries >= 2)
                .limit(6)
            )
        ).scalars()
    )
    if not stuck and not problem:
        return
    told = await session.scalar(
        select(Notification.id).where(
            Notification.kind == "books.stuck", Notification.created_at > utcnow() - timedelta(days=1)
        )
    )
    if told is None:
        await notify(
            session,
            business_id,
            kind="books.stuck",
            level="warning",
            title=f"Some things didn't reach {APPS[sync.app].title}",
            body=problem or f"Waiting: {', '.join(stuck)}.",
        )


# ---------------------------------------------------------------- one run


class Run:
    def __init__(self, services: Services, business_id: uuid.UUID) -> None:
        self.services, self.business_id = services, business_id
        self.looked_up: set[str] = set()

    async def go(self) -> None:
        async with self.services.db.tenant(self.business_id) as session:
            sync = await session.get(BookSync, self.business_id)
            assert sync is not None
            row = await session.get(AppConnection, sync.connection_id)
            if row is None or row.status != "connected":
                raise AppProblem(f"{APPS[sync.app].title} is no longer connected; connect it again")
            self.book, self.since, self.app = sync.book, sync.since, sync.app
            self.taxes = {str(k): str(v) for k, v in (sync.chosen.get("taxes") or {}).items()}
            self.there = _speaker(self.services, self.business_id, row, sync)
        await self.invoices()
        await self.credits()
        await self.payments()
        await self.voids()
        await self.look()

    async def _links(self, session: AsyncSession, kind: str) -> dict[uuid.UUID, BookLink]:
        rows = await session.execute(select(BookLink).where(BookLink.book == self.book, BookLink.kind == kind))
        return {link.local_id: link for link in rows.scalars()}

    @staticmethod
    def _due(link: BookLink | None) -> bool:
        if link is None:
            return True
        if link.status != "problem" or link.external_id is not None:
            return False
        return link.next_try_at is not None and link.next_try_at <= utcnow()

    async def _once(
        self,
        kind: str,
        local_id: uuid.UUID,
        label: str,
        make: Callable[[], Awaitable[tuple[str, str | None]]],
        before: BookLink | None = None,
    ) -> str | None:
        """Make one record there and remember it. `make` returns its id and, when it isn't quite right, why."""
        external_id: str | None = None
        error: str | None = None
        self.there.attempt = before.tries if before else 0
        try:
            external_id, error = await make()
        except acc.Refused as exc:
            error = str(exc)
        async with self.services.db.tenant(self.business_id) as session:
            link = await session.scalar(
                select(BookLink)
                .where(BookLink.book == self.book, BookLink.kind == kind, BookLink.local_id == local_id)
                .with_for_update()
            )
            if link is None:
                link = BookLink(business_id=self.business_id, book=self.book, kind=kind, local_id=local_id, tries=0)
                session.add(link)
            link.label, link.external_id, link.error = label[:120], external_id, error[:1000] if error else None
            link.status = "problem" if error else "done"
            link.tries = link.tries + 1 if error else 0
            again = error is not None and external_id is None and link.tries < MAX_TRIES
            link.next_try_at = utcnow() + timedelta(minutes=10 * 4**link.tries) if again else None
        return external_id

    async def _customer(self, contact_id: uuid.UUID | None, currency: str) -> str:
        """The customer's id there. An invoice without a person goes to one shared customer."""
        local_id = contact_id or self.business_id
        async with self.services.db.tenant(self.business_id) as session:
            links = await session.scalar(
                select(BookLink.external_id).where(
                    BookLink.book == self.book, BookLink.kind == "customer", BookLink.local_id == local_id
                )
            )
            if links:
                return links
            person = await session.get(Contact, contact_id) if contact_id else None
            known = person if person is not None and person.erased_at is None else None
            email = known.email if known else None
            name = (known.company or known.name or known.email if known else None) or "Other customers"
        made = await self.there.customer(local_id, name, email, currency)

        async def found() -> tuple[str, str | None]:
            return made, None

        await self._once("customer", local_id, "Customer", found)
        return made

    async def _tax(self, key: str) -> str | None:
        chosen = self.taxes.get(key)
        if int(key.partition(":")[0]) <= 0 or chosen:
            return chosen  # some countries want a "0%" or "exempt" named too; the owner can give one under "0"
        if key not in self.looked_up:  # a rate that wasn't in use when this was set up
            self.looked_up.add(key)
            if picked := _same_tax((await self.there.choices()).taxes, key):
                self.taxes[key] = picked
                async with self.services.db.tenant(self.business_id) as session:
                    sync = await session.get(BookSync, self.business_id, with_for_update=True)
                    if sync is not None and sync.book == self.book:
                        sync.chosen = {**sync.chosen, "taxes": dict(self.taxes)}
                return picked
        raise acc.Refused(f"Say which tax in {self.there.title} is your {tax_label(key)}, then try again.")

    def _compared(self, made: acc.Made, total_minor: int, currency: str) -> tuple[str, str | None]:
        if made.total_minor == total_minor:
            return made.id, None
        theirs, ours = format_money(made.total_minor, currency), format_money(total_minor, currency)
        return made.id, f"{self.there.title} makes the total {theirs}, ours is {ours}. Check its tax there."

    # ---- out

    async def invoices(self) -> None:
        async with self.services.db.tenant(self.business_id) as session:
            links = await self._links(session, "invoice")
            rows = list(
                (
                    await session.execute(
                        select(Invoice)
                        .where(Invoice.issue_date >= self.since, Invoice.status.not_in(("draft", "void")))
                        .order_by(Invoice.issue_date, Invoice.number)
                    )
                ).scalars()
            )
            session.expunge_all()
        for inv in [i for i in rows if self._due(links.get(i.id))][:PER_RUN]:
            before = links.get(inv.id)
            await self._once("invoice", inv.id, f"Invoice {inv.number}", partial(self._invoice, inv), before)

    async def _invoice(self, inv: Invoice) -> tuple[str, str | None]:
        tax = await self._tax(tax_key(inv))
        issued = inv.issue_date or utcnow().date()
        doc = acc.DocOut(
            local_id=inv.id,
            number=inv.number,
            customer=await self._customer(inv.contact_id, inv.currency),
            currency=inv.currency,
            issued=issued,
            due=inv.due_date or issued,
            lines=[acc.LineOut(x["description"], int(x["quantity"]), int(x["unit_minor"])) for x in inv.lines],
            total_minor=inv.total_minor,
            tax=tax,
            notes=inv.notes,
            **_gst_of(inv),
        )
        return self._compared(await self.there.invoice(doc), inv.total_minor, inv.currency)

    async def credits(self) -> None:
        async with self.services.db.tenant(self.business_id) as session:
            links, invoices = await self._links(session, "credit"), await self._links(session, "invoice")
            rows = (
                await session.execute(
                    select(CreditNote, Invoice)
                    .join(Invoice, Invoice.id == CreditNote.invoice_id)
                    .where(CreditNote.status == "issued", CreditNote.credited_minor > 0)
                    .order_by(CreditNote.created_at)
                )
            ).all()
            session.expunge_all()
        for note, inv in rows:
            to = invoices.get(inv.id)
            if to is None or to.external_id is None or not self._due(links.get(note.id)):
                continue
            make = partial(self._credit, note, inv, to.external_id)
            await self._once("credit", note.id, f"Credit note {note.number}", make, links.get(note.id))

    async def _credit(self, note: CreditNote, inv: Invoice, to: str) -> tuple[str, str | None]:
        tax_part = note.tax_minor * note.credited_minor // note.amount_minor
        day = note.created_at.date()
        doc = acc.DocOut(
            local_id=note.id,
            number=note.number,
            customer=await self._customer(inv.contact_id, inv.currency),
            currency=inv.currency,
            issued=day,
            due=day,
            lines=[acc.LineOut(f"Credit on {inv.number}: {note.reason}"[:300], 1, note.credited_minor - tax_part)],
            total_minor=note.credited_minor,
            tax=await self._tax(tax_key(inv)) if tax_part else None,
            **_gst_of(inv),
        )
        made = await self.there.credit(doc, to, note.credited_minor)
        return self._compared(made, note.credited_minor, inv.currency)

    async def payments(self) -> None:
        """Every payment as our books applied it: one entry per invoice it settled."""
        async with self.services.db.tenant(self.business_id) as session:
            links, invoices = await self._links(session, "payment"), await self._links(session, "invoice")
            rows = (
                await session.execute(
                    select(
                        JournalEntry.id, JournalEntry.entry_date, Invoice, Payment.provider, JournalLine.credit_minor
                    )
                    .join(Invoice, JournalEntry.purpose == func.concat("inv:", Invoice.number))
                    .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
                    .join(Account, Account.id == JournalLine.account_id)
                    .join(Payment, Payment.id == JournalEntry.source_id, isouter=True)
                    .where(
                        JournalEntry.source_type == "payment",
                        Account.code == books.AR,
                        JournalLine.credit_minor > 0,
                        Invoice.issue_date >= self.since,
                        or_(Payment.provider.is_(None), Payment.provider != self.app),  # theirs came from there
                    )
                    .order_by(JournalEntry.entry_date)
                )
            ).all()
            session.expunge_all()
        for entry_id, day, inv, provider, amount in rows:
            to = invoices.get(inv.id)
            if to is None or to.external_id is None or not self._due(links.get(entry_id)):
                continue
            make = partial(self._payment, entry_id, to.external_id, inv, amount, day, provider or "manual")
            await self._once("payment", entry_id, f"Payment for {inv.number}", make, links.get(entry_id))

    async def _payment(
        self, entry_id: uuid.UUID, to: str, inv: Invoice, amount: int, day: date, how: str
    ) -> tuple[str, str | None]:
        customer = await self._customer(inv.contact_id, inv.currency)
        return await self.there.payment(entry_id, to, customer, amount, inv.currency, day, how), None

    async def voids(self) -> None:
        async with self.services.db.tenant(self.business_id) as session:
            links, invoices = await self._links(session, "void"), await self._links(session, "invoice")
            rows = (await session.execute(select(Invoice.id, Invoice.number).where(Invoice.status == "void"))).all()
        for invoice_id, number in rows:
            to = invoices.get(invoice_id)
            if to is None or to.external_id is None or not self._due(links.get(invoice_id)):
                continue
            make = partial(self._void, to.external_id)
            await self._once("void", invoice_id, f"Voiding {number}", make, links.get(invoice_id))

    async def _void(self, external_id: str) -> tuple[str, str | None]:
        await self.there.void(external_id)
        return external_id, None

    # ---- in

    async def look(self) -> None:
        """What the accountant recorded there on invoices still open here."""
        async with self.services.db.tenant(self.business_id) as session:
            rows = (
                await session.execute(
                    select(BookLink.id, BookLink.external_id, Invoice)
                    .join(Invoice, Invoice.id == BookLink.local_id)
                    .where(
                        BookLink.book == self.book,
                        BookLink.kind == "invoice",
                        BookLink.external_id.is_not(None),
                        Invoice.status.in_(OPEN_STATES),
                    )
                    .order_by(BookLink.looked_at.asc().nulls_first())
                    .limit(LOOKS_PER_RUN)
                )
            ).all()
            session.expunge_all()
        for link_id, external_id, inv in rows:
            seen: acc.Seen | None = None
            why = ""
            try:
                seen = await self.there.look(external_id, inv.currency)
            except acc.Refused as exc:
                why = str(exc)
            if seen is not None and seen.gone:
                why = f"{inv.number} was cancelled in {self.there.title} but is still open here."
            async with self.services.db.tenant(self.business_id) as session:
                link = await session.get(BookLink, link_id, with_for_update=True)
                assert link is not None
                link.looked_at = utcnow()
                if why:
                    link.status, link.error = "problem", why
                if seen is not None and not seen.gone:
                    await self._take(session, inv, seen)

    async def _take(self, session: AsyncSession, inv: Invoice, seen: acc.Seen) -> None:
        from projectx.modules.gtm.crm.payments import record_payment

        ours = set(
            (
                await session.execute(
                    select(BookLink.external_id).where(BookLink.book == self.book, BookLink.kind == "payment")
                )
            ).scalars()
        )
        business = await session.get(Business, self.business_id)
        assert business is not None
        for p in seen.payments:
            if p.id in ours or p.amount_minor <= 0:
                continue
            await record_payment(
                session,
                business,
                provider=self.app,
                external_id=f"{p.id}:{inv.id}",  # one payment there can settle several invoices
                amount_minor=p.amount_minor,
                currency=inv.currency,
                contact_id=inv.contact_id,
                description=f"Recorded in {self.there.title}",
                paid_at=datetime.combine(p.day, time(12), tzinfo=UTC) if p.day else None,
                actor=Actor.integration(self.app),
                meta={"invoice_id": str(inv.id)},
            )


def _gst_of(inv: Invoice) -> dict[str, Any]:
    """India: the place of supply and the customer's GSTIN, as the invoice was issued with them."""
    if not inv.tax_lines and not inv.place_of_supply:
        return {}
    buyer = (inv.parties or {}).get("buyer") or {}
    abroad = bool(buyer.get("country")) and buyer.get("country") != "IN"
    return {
        "place_of_supply": gst.STATES[inv.place_of_supply][1] if inv.place_of_supply in gst.STATES else None,
        "gst_treatment": "overseas" if abroad else ("business_gst" if buyer.get("tax_number") else "consumer"),
        "buyer_tax_number": buyer.get("tax_number"),
    }
