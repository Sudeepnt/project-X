"""The compliance calendar (blueprint §6: "sales taxes, tax withheld at source, income tax, company filings, licences
and registrations, compliance calendar, audit support"; payroll "year-end forms"; graded by filings on time and
penalties, target zero).

Every day: the business's country calendar, its own rules and its licences become dated items. When one comes within
its lead time it becomes a task for a person (a filing is a one-way door: software never files alone), with a
reminder. Done means a reference is recorded; the item is then filed, with the proof kept. Past due and not filed
means missed: it goes into the incident register. Once a year, after the books close, an audit bundle collects the
records an auditor asks for.
"""

from __future__ import annotations

import csv
import io
import uuid
import zipfile
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, Text, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow, zone
from projectx.modules.compliance.calendars import CALENDARS, STARTER_NOTE, Rule, occurrences
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.policy.actions import ActionType, Ask, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("compliance")
HORIZON_DAYS = 60
DEFAULT_LEAD_DAYS = 14

FILE = register_action(
    ActionType(
        key="compliance.file",
        module="compliance",
        pack="compliance.calendar",
        title="File or pay a compliance item",
        description="A person (or a professional on the desk) files the return, pays the dues or renews the licence, "
        "and records the reference.",
        default_level=Level.DRAFT,
        max_level=Level.DRAFT,
        reversible=False,
        asks=(
            Ask("reference", "Reference or receipt number"),
            Ask("new_expiry", "New expiry date", "date", when="renews"),
        ),
    )
)


class ComplianceRule(IdMixin, TenantMixin, TimestampMixin, Base):
    """A business's own rule: a local filing the starter calendar doesn't know."""

    __tablename__ = "compliance_rules"

    key: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(200))
    authority: Mapped[str] = mapped_column(String(200), default="")
    area: Mapped[str] = mapped_column(String(20), default="tax")
    kind: Mapped[str] = mapped_column(String(20), default="filing")
    monthly_day: Mapped[int | None] = mapped_column(Integer)
    quarterly_offset_days: Mapped[int | None] = mapped_column(Integer)
    yearly: Mapped[list[Any]] = mapped_column(default=list)  # [[month, day], ...]
    lead_days: Mapped[int] = mapped_column(Integer, default=DEFAULT_LEAD_DAYS)


class Licence(IdMixin, TenantMixin, TimestampMixin, Base):
    """A licence or registration the business holds, with its renewal date."""

    __tablename__ = "compliance_licences"

    name: Mapped[str] = mapped_column(String(200))
    number: Mapped[str] = mapped_column(String(100), default="")
    authority: Mapped[str] = mapped_column(String(200), default="")
    expires_on: Mapped[date] = mapped_column(Date)
    lead_days: Mapped[int] = mapped_column(Integer, default=30)
    status: Mapped[str] = mapped_column(String(10), default="active")


class ComplianceItem(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "compliance_items"
    __table_args__ = (
        Index("uq_compliance_item", "business_id", "rule_key", "period", unique=True),
        Index("ix_compliance_due", "business_id", "status", "due_date"),
    )

    rule_key: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(300))
    authority: Mapped[str] = mapped_column(String(200), default="")
    area: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))
    period: Mapped[str] = mapped_column(String(20))
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="upcoming")  # upcoming | due | filed | missed | waived
    handshake: Mapped[str | None] = mapped_column(String(20))
    decision_id: Mapped[uuid.UUID | None]
    reference: Mapped[str | None] = mapped_column(String(200))
    filed_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(Text)


class AuditBundle(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "compliance_audit_bundles"

    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    blob_key: Mapped[str] = mapped_column(String(300))
    contents: Mapped[dict[str, Any]] = mapped_column(default=dict)


class ItemEvent(EventData):
    item_id: str
    rule_key: str
    status: str
    area: str


class BundleEvent(EventData):
    bundle_id: str
    period_start: str
    period_end: str


register_event("compliance.item.due", "A compliance item became a task for a person", ItemEvent)
register_event("compliance.item.filed", "A compliance item was filed with its reference", ItemEvent)
register_event("compliance.item.missed", "A compliance item passed its due date unfiled", ItemEvent)
register_event("compliance.audit_bundle.built", "An audit bundle of the period's records was built", BundleEvent)


def _rules(business: Business, custom: list[ComplianceRule], disabled: set[str]) -> list[tuple[Rule, int]]:
    rules = [(r, DEFAULT_LEAD_DAYS) for r in CALENDARS.get(business.country or "", ()) if r.key not in disabled]
    for c in custom:
        rules.append(
            (
                Rule(
                    key=f"custom:{c.key}",
                    title=c.title,
                    authority=c.authority,
                    module=c.area,
                    kind=c.kind,
                    monthly_day=c.monthly_day,
                    quarterly_offset_days=c.quarterly_offset_days,
                    yearly=tuple((int(m), int(d)) for m, d in c.yearly),
                ),
                c.lead_days,
            )
        )
    return rules


async def plan(session: AsyncSession, business: Business, today: date) -> list[ComplianceItem]:
    """Write the dated items for the next two months (idempotent)."""
    settings = (business.settings or {}).get("compliance") or {}
    disabled = set(settings.get("disabled_rules") or [])
    custom = list((await session.execute(select(ComplianceRule))).scalars())
    existing = {(i.rule_key, i.period): i for i in (await session.execute(select(ComplianceItem))).scalars()}
    created: list[ComplianceItem] = []
    for rule, _lead in _rules(business, custom, disabled):
        for period, due in occurrences(rule, today, today + timedelta(days=HORIZON_DAYS)):
            if (rule.key, period) in existing:
                continue
            item = ComplianceItem(
                business_id=business.id,
                rule_key=rule.key,
                title=rule.title,
                authority=rule.authority,
                area=rule.module,
                kind=rule.kind,
                period=period,
                due_date=due,
                handshake=rule.handshake,
            )
            session.add(item)
            existing[(rule.key, period)] = item
            created.append(item)
    for lic in (await session.execute(select(Licence).where(Licence.status == "active"))).scalars():
        key, period = f"licence:{lic.id}", lic.expires_on.isoformat()
        if (key, period) not in existing and lic.expires_on <= today + timedelta(days=max(lic.lead_days, HORIZON_DAYS)):
            item = ComplianceItem(
                business_id=business.id,
                rule_key=key,
                title=f"Renew {lic.name}",
                authority=lic.authority,
                area="legal",
                kind="registration",
                period=period,
                due_date=lic.expires_on,
                handshake="legal",
            )
            session.add(item)
            existing[(key, period)] = item
            created.append(item)
    await session.flush()
    return created


async def drop_licence_items(session: AsyncSession, business_id: uuid.UUID, licence_id: uuid.UUID, reason: str) -> None:
    """Renewals of a licence that are still open go with it (or with its old date). Finished ones are history."""
    rows = await session.scalars(
        select(ComplianceItem)
        .where(ComplianceItem.rule_key == f"licence:{licence_id}", ComplianceItem.status != "filed")
        .with_for_update()
    )
    for item in list(rows):
        if item.decision_id:
            await decisions.cancel(session, business_id, item.decision_id, reason=reason)
        await session.delete(item)


def _summary(item: ComplianceItem) -> str:
    starter = not item.rule_key.startswith(("custom:", "licence:"))
    return f"{item.authority}. {STARTER_NOTE if starter else ''}".strip()


def _lead_for(item: ComplianceItem, custom: dict[str, int], licences: dict[str, int]) -> int:
    if item.rule_key.startswith("custom:"):
        return custom.get(item.rule_key, DEFAULT_LEAD_DAYS)
    if item.rule_key.startswith("licence:"):
        return licences.get(item.rule_key, 30)
    return DEFAULT_LEAD_DAYS


async def daily(services: Services, business_id: uuid.UUID) -> None:
    from projectx.spine.calendar.service import add_reminder

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        await plan(session, business, today)
        custom = {f"custom:{c.key}": c.lead_days for c in (await session.execute(select(ComplianceRule))).scalars()}
        licences = {f"licence:{lic.id}": lic.lead_days for lic in (await session.execute(select(Licence))).scalars()}
        items = list(
            (
                await session.execute(
                    select(ComplianceItem).where(ComplianceItem.status.in_(("upcoming", "due"))).with_for_update()
                )
            ).scalars()
        )
        for item in items:
            if item.due_date < today:
                item.status = "missed"
                await _event(session, business_id, "compliance.item.missed", item)
                continue
            if item.status == "upcoming" and item.due_date <= today + timedelta(days=_lead_for(item, custom, licences)):
                item.status = "due"
                out = await decisions.propose(
                    session,
                    business_id,
                    decisions.Proposal(
                        action_type=FILE.key,
                        title=f"{item.title} ({item.period}) by {item.due_date:%d %b}",
                        summary=_summary(item),
                        payload={"item_id": str(item.id), "renews": item.rule_key.startswith("licence:")},
                        why_now=f"Due {item.due_date:%d %b %Y}.",
                        if_no="Late filings and lapsed licences usually mean penalties.",
                        subject=("compliance_item", item.id),
                        requested_by="pack:compliance.calendar",
                        priority=15,
                    ),
                )
                item.decision_id = out.decision_id
                await add_reminder(
                    session,
                    business,
                    title=f"{item.title} is due",
                    due_at=datetime.combine(item.due_date, time(9), tzinfo=zone(business.timezone)),
                    kind="deadline",
                    importance="high",
                    all_day=True,
                    notify_before_minutes=[7 * 1440, 2 * 1440, 0],
                    source="agent",
                    dedupe_key=f"compliance:{item.id}",
                    actor=AGENT,
                )
                await _event(session, business_id, "compliance.item.due", item)
        if today.month >= 2:  # last year's audit bundle, once its books are closed
            await _maybe_yearly_bundle(services, session, business, today)


async def _maybe_yearly_bundle(services: Services, session: AsyncSession, business: Business, today: date) -> None:
    """Once the year's books are closed, put the audit bundle together (once)."""
    from projectx.modules.finance.models import FinanceSettings

    year = today.year - 1
    start, end = date(year, 1, 1), date(year, 12, 31)
    fs = await session.get(FinanceSettings, business.id)
    if fs is None or fs.locked_through is None or fs.locked_through < end:
        return
    if await session.scalar(select(AuditBundle.id).where(AuditBundle.period_start == start)):
        return
    await build_bundle(services, session, business, start, end)


async def _event(session: AsyncSession, business_id: uuid.UUID, type_: str, item: ComplianceItem) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=AGENT,
        subject=("compliance_item", item.id),
        data={"item_id": str(item.id), "rule_key": item.rule_key, "status": item.status, "area": item.area},
    )


async def filed(services: Services, business_id: uuid.UUID, decision: Any) -> None:
    """A person finished the task: record the reference; a renewed licence gets its new expiry."""
    if decision.action_type != FILE.key:
        return
    async with services.db.tenant(business_id) as session:
        item = await session.get(ComplianceItem, uuid.UUID(decision.payload["item_id"]), with_for_update=True)
        if item is None or item.status == "filed":
            return
        result = decision.result or {}
        item.status, item.filed_at = "filed", utcnow()
        item.reference = str(result.get("reference") or "")[:200] or None
        if item.rule_key.startswith("licence:") and result.get("new_expiry"):
            lic = await session.get(Licence, uuid.UUID(item.rule_key.split(":", 1)[1]), with_for_update=True)
            if lic is not None:
                lic.expires_on = date.fromisoformat(str(result["new_expiry"]))
        await _event(session, business_id, "compliance.item.filed", item)


async def build_bundle(
    services: Services, session: AsyncSession, business: Business, start: date, end: date
) -> AuditBundle:
    """What an auditor asks for, from the records: journal, invoices, bills, bank lines, filings, decisions."""
    from projectx.modules.finance.bank import BankTransaction
    from projectx.modules.finance.models import Bill, Invoice, JournalEntry, JournalLine, TaxFiling
    from projectx.spine.decisions.models import Decision

    if end < start:
        raise ValidationFailed("The period ends before it starts")
    buf = io.BytesIO()
    counts: dict[str, int] = {}

    def sheet(name: str, header: list[str], rows: list[list[Any]]) -> str:
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(header)
        w.writerows(rows)
        counts[name] = len(rows)
        return out.getvalue()

    since = datetime.combine(start, time.min, tzinfo=zone(business.timezone))
    until = datetime.combine(end + timedelta(days=1), time.min, tzinfo=zone(business.timezone))
    journal = (
        await session.execute(
            select(
                JournalEntry.entry_date,
                JournalEntry.memo,
                JournalEntry.source_type,
                JournalLine.account_id,
                JournalLine.debit_minor,
                JournalLine.credit_minor,
            )
            .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
            .where(JournalEntry.entry_date >= start, JournalEntry.entry_date <= end)
            .order_by(JournalEntry.entry_date)
        )
    ).all()
    invoices = (
        await session.execute(select(Invoice).where(Invoice.issue_date >= start, Invoice.issue_date <= end))
    ).scalars()
    bills = (await session.execute(select(Bill).where(Bill.due_date >= start, Bill.due_date <= end))).scalars()
    bank = (
        await session.execute(
            select(BankTransaction).where(BankTransaction.posted_on >= start, BankTransaction.posted_on <= end)
        )
    ).scalars()
    filings = (
        await session.execute(
            select(ComplianceItem).where(ComplianceItem.due_date >= start, ComplianceItem.due_date <= end)
        )
    ).scalars()
    tax = (
        await session.execute(select(TaxFiling).where(TaxFiling.period_start >= start, TaxFiling.period_start <= end))
    ).scalars()
    approvals = (
        await session.execute(
            select(Decision)
            .where(Decision.decided_at >= since, Decision.decided_at < until)
            .order_by(Decision.decided_at)
        )
    ).scalars()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "journal.csv",
            sheet(
                "journal",
                ["date", "memo", "source", "account", "debit", "credit"],
                [[str(a), b, c, str(d), e, f] for a, b, c, d, e, f in journal],
            ),
        )
        z.writestr(
            "invoices.csv",
            sheet(
                "invoices",
                ["number", "issued", "total", "paid", "currency", "status"],
                [[i.number, str(i.issue_date), i.total_minor, i.paid_minor, i.currency, i.status] for i in invoices],
            ),
        )
        z.writestr(
            "bills.csv",
            sheet(
                "bills",
                ["supplier", "due", "amount", "currency", "status"],
                [[x.supplier, str(x.due_date), x.amount_minor, x.currency, x.status] for x in bills],
            ),
        )
        z.writestr(
            "bank.csv",
            sheet(
                "bank",
                ["date", "amount", "currency", "description", "status", "matched_to"],
                [
                    [str(t.posted_on), t.amount_minor, t.currency, t.description, t.status, t.matched_type or ""]
                    for t in bank
                ],
            ),
        )
        z.writestr(
            "filings.csv",
            sheet(
                "filings",
                ["item", "period", "due", "status", "reference"],
                [[f.title, f.period, str(f.due_date), f.status, f.reference or ""] for f in filings]
                + [
                    [f"{t.tax_name} return", str(t.period_start), str(t.due_date), t.status, t.reference or ""]
                    for t in tax
                ],
            ),
        )
        z.writestr(
            "approvals.csv",
            sheet(
                "approvals",
                ["decided_at", "action", "title", "status", "edited"],
                [
                    [d.decided_at.isoformat() if d.decided_at else "", d.action_type, d.title, d.status, d.edited]
                    for d in approvals
                ],
            ),
        )
    bundle_id = uuid.uuid4()
    key = f"audit/{business.id}/{bundle_id}.zip"
    await services.blobs.put(key, buf.getvalue(), "application/zip")
    row = AuditBundle(
        id=bundle_id, business_id=business.id, period_start=start, period_end=end, blob_key=key, contents=counts
    )
    session.add(row)
    await append(
        session,
        business_id=business.id,
        type="compliance.audit_bundle.built",
        actor=AGENT,
        subject=("audit_bundle", bundle_id),
        data={"bundle_id": str(bundle_id), "period_start": start.isoformat(), "period_end": end.isoformat()},
    )
    await session.flush()
    return row


async def numbers(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    rows = list(
        (await session.execute(select(ComplianceItem.status, ComplianceItem.filed_at, ComplianceItem.due_date))).all()
    )
    done = [r for r in rows if r[0] in ("filed", "missed")]
    on_time = [r for r in done if r[0] == "filed" and r[1] is not None and r[1].date() <= r[2]]
    return {
        "compliance": {
            "due_now": sum(r[0] == "due" for r in rows),
            "missed": sum(r[0] == "missed" for r in rows),
            "on_time_rate": round(len(on_time) / len(done), 3) if done else None,
        }
    }


async def item(session: AsyncSession, item_id: uuid.UUID) -> ComplianceItem:
    row = await session.get(ComplianceItem, item_id)
    if row is None:
        raise NotFound("Item not found")
    return row


def item_view(i: ComplianceItem) -> dict[str, Any]:
    return {
        "id": str(i.id),
        "rule_key": i.rule_key,
        "title": i.title,
        "authority": i.authority,
        "area": i.area,
        "kind": i.kind,
        "period": i.period,
        "due_date": i.due_date.isoformat(),
        "status": i.status,
        "professional": i.handshake,
        "decision_id": str(i.decision_id) if i.decision_id else None,
        "reference": i.reference,
        "filed_at": i.filed_at.isoformat() if i.filed_at else None,
    }
