"""Admin, IT and security packs (blueprint §6: "software subscriptions; access and devices; procurement; travel;
document filing; backups and security basics"; graded by spend on unused tools and access removed on the last day).

Access and devices (set up and removed with people) and subscription renewals already live in `service.py`. This adds:
- Unused licences. Before a subscription renews, its paid seats are compared with the people who actually have an
  account on it. Spare seats (or a tool nobody uses) become a task to cut them, with the saving; the person records
  the new seat count and the saving is kept.
- Procurement. Anyone can ask to buy something. Above the business's threshold it needs two quotes; the cheapest is
  picked and a person approves the spend (it commits money). Approved purchases become bills through payables, and
  software or devices go on the asset register.
- Travel. A trip is asked for with a budget; a person approves. The trip goes on the calendar; after it ends the
  travel claims for those dates are added up against the budget and the trip is closed.
- Document filing. Uploaded documents are filed into folders by their words, kept once (a fingerprint finds
  duplicates), searchable, and flagged for review when their retention runs out.
- Backups. Every week a full copy of the business's data is written to storage, read back and checked (the archive
  opens and every file is intact). The last eight are kept.
"""

from __future__ import annotations

import hashlib
import io
import re
import uuid
import zipfile
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow, zone
from projectx.kernel.words import count
from projectx.modules.legal.models import Access, Asset
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.policy.actions import ActionType, Ask, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("admin")
SEAT_REVIEW_DAYS = 30
BACKUPS_KEPT = 8
DEFAULT_QUOTE_THRESHOLD_MINOR = 50_000

CUT_SEATS = register_action(
    ActionType(
        key="admin.cut_seats",
        module="admin",
        pack="admin.subscriptions",
        title="Cut unused seats or cancel an unused tool",
        description="A person lowers the seat count (or cancels) before it renews and records the new count.",
        default_level=Level.DRAFT,
        max_level=Level.DRAFT,
        reversible=True,
        undo="Add the seats back.",
        asks=(Ask("new_seats", "Seats you kept (0 if you cancelled it)", "number"),),
    )
)
APPROVE_PURCHASE = register_action(
    ActionType(
        key="admin.approve_purchase",
        module="admin",
        pack="admin.procurement",
        title="Approve a purchase",
        yes="Approve the purchase",
        description="Commit to buying something; the bill then goes through payables.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        moves_money=True,
    )
)
APPROVE_TRAVEL = register_action(
    ActionType(
        key="admin.approve_travel",
        module="admin",
        pack="admin.travel",
        title="Approve a trip",
        yes="Approve the trip",
        description="Approve a work trip and its budget.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        moves_money=True,
    )
)

FOLDERS = (
    ("finance", ("invoice", "receipt", "bill", "statement", "bank", "expense"), 8),
    ("tax", ("tax", "gst", "vat", "return", "tds", "hmrc", "irs"), 8),
    ("contracts", ("agreement", "contract", "nda", "terms", "signed"), 10),
    ("people", ("payslip", "offer letter", "employment", "resume", "passport", "appraisal"), 7),
    ("company", ("certificate", "incorporation", "licence", "license", "board", "minutes", "registration"), 0),
)


class SeatReview(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "admin_seat_reviews"
    __table_args__ = (Index("uq_admin_seat_review", "business_id", "asset_id", "renews_on", unique=True),)

    asset_id: Mapped[uuid.UUID]
    renews_on: Mapped[date] = mapped_column(Date)
    seats_paid: Mapped[int] = mapped_column(Integer)
    seats_used: Mapped[int] = mapped_column(Integer)
    saving_minor: Mapped[int]
    decision_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | done
    new_seats: Mapped[int | None] = mapped_column(Integer)
    saved_minor: Mapped[int | None]


class PurchaseRequest(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "admin_purchase_requests"

    requested_by: Mapped[uuid.UUID | None]
    item: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(String(1000))
    kind: Mapped[str] = mapped_column(String(12), default="other")  # software | device | service | other
    quotes: Mapped[list[Any]] = mapped_column(default=list)  # [{vendor, amount_minor, note}]
    chosen: Mapped[dict[str, Any] | None]
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(12), default="quoting")  # quoting | asked | approved | rejected
    decision_id: Mapped[uuid.UUID | None]
    bill_id: Mapped[uuid.UUID | None]
    asset_id: Mapped[uuid.UUID | None]


class Trip(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "admin_trips"

    employee_id: Mapped[uuid.UUID]
    destination: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(String(500))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    budget_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(10), default="asked")  # asked | approved | closed
    decision_id: Mapped[uuid.UUID | None]
    spent_minor: Mapped[int | None]


class Document(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "admin_documents"
    __table_args__ = (
        Index("uq_admin_document_hash", "business_id", "sha256", unique=True),
        Index("ix_admin_documents_folder", "business_id", "folder"),
    )

    title: Mapped[str] = mapped_column(String(300))
    folder: Mapped[str] = mapped_column(String(20))
    blob_key: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(100))
    document_date: Mapped[date] = mapped_column(Date)
    keep_until: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="filed")  # filed | review


class Backup(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "admin_backups"

    blob_key: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    files: Mapped[int] = mapped_column(Integer)
    verified_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(10), default="made")  # made | verified | failed | deleted


class AdminEvent(EventData):
    ref_id: str
    status: str
    amount_minor: int | None = None


for _k, _d in (
    ("admin.seats.review", "Unused seats were found before a renewal"),
    ("admin.seats.cut", "Unused seats were cut; the saving was recorded"),
    ("admin.purchase.approved", "A purchase was approved and its bill booked"),
    ("admin.travel.approved", "A trip was approved"),
    ("admin.travel.closed", "A trip ended and its spending was added up"),
    ("admin.document.filed", "A document was filed"),
    ("admin.backup.made", "A full copy of the business's data was written"),
    ("admin.backup.verified", "A backup was read back and checked"),
):
    register_event(_k, _d, AdminEvent)


async def _emit(
    session: AsyncSession,
    business_id: uuid.UUID,
    type_: str,
    kind: str,
    ref: uuid.UUID,
    status: str,
    amount: int | None = None,
) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=AGENT,
        subject=(kind, ref),
        data={"ref_id": str(ref), "status": status, "amount_minor": amount},
    )


def _admin_settings(business: Business) -> dict[str, Any]:
    return dict((business.settings or {}).get("admin") or {})


# ---------------------------------------------------------------- unused licences


async def seats_in_use(session: AsyncSession, asset: Asset) -> int:
    from projectx.modules.people.models import Employee

    return int(
        await session.scalar(
            select(func.count())
            .select_from(Access)
            .join(Employee, Employee.id == Access.employee_id)
            .where(
                func.lower(Access.system) == asset.name.lower(),
                Access.status == "granted",
                Employee.status.in_(("active", "onboarding", "leaving")),
            )
        )
        or 0
    )


async def review_seats(session: AsyncSession, business: Business, today: date) -> int:
    made = 0
    assets = (
        await session.execute(
            select(Asset).where(
                Asset.kind == "software",
                Asset.status == "active",
                Asset.renews_on.is_not(None),
                Asset.renews_on <= today + timedelta(days=SEAT_REVIEW_DAYS),
                Asset.renews_on >= today,
            )
        )
    ).scalars()
    for a in assets:
        assert a.renews_on is not None
        if await session.scalar(
            select(SeatReview.id).where(SeatReview.asset_id == a.id, SeatReview.renews_on == a.renews_on)
        ):
            continue
        used = await seats_in_use(session, a)
        paid = a.seats or 1
        spare = paid - used
        if spare <= 0:
            continue
        per_seat = a.cost_minor // paid if paid else a.cost_minor
        saving = per_seat * spare
        review = SeatReview(
            business_id=business.id,
            asset_id=a.id,
            renews_on=a.renews_on,
            seats_paid=paid,
            seats_used=used,
            saving_minor=saving,
        )
        session.add(review)
        await session.flush()
        what = f"Cancel {a.name}: nobody uses it" if used == 0 else f"Cut {count(spare, f'unused {a.name} seat')}"
        res = await decisions.propose(
            session,
            business.id,
            decisions.Proposal(
                action_type=CUT_SEATS.key,
                title=f"{what} before {a.renews_on:%d %b}",
                summary=f"{used} of {paid} seats have someone using them. Saves {format_money(saving, a.currency)} a "
                f"{'month' if a.billing == 'monthly' else 'year'}.",
                payload={"review_id": str(review.id)},
                why_now=f"It renews on {a.renews_on:%d %b %Y}.",
                if_no="You keep paying for seats nobody uses.",
                subject=("asset", a.id),
                requested_by="pack:admin.subscriptions",
                priority=40,
            ),
        )
        review.decision_id = res.decision_id
        await _emit(session, business.id, "admin.seats.review", "asset", a.id, "open", saving)
        made += 1
    return made


async def seats_cut(services: Services, business_id: uuid.UUID, decision: Any) -> None:
    async with services.db.tenant(business_id) as session:
        review = await session.get(SeatReview, uuid.UUID(decision.payload["review_id"]), with_for_update=True)
        if review is None or review.status == "done":
            return
        a = await session.get(Asset, review.asset_id, with_for_update=True)
        assert a is not None
        new = int((decision.result or {}).get("new_seats", review.seats_used))
        old_cost = a.cost_minor
        if new <= 0:
            a.status, a.seats = "cancelled", 0
            saved = old_cost
        else:
            per_seat = old_cost // review.seats_paid if review.seats_paid else old_cost
            a.seats, a.cost_minor = new, per_seat * new
            saved = old_cost - a.cost_minor
        review.status, review.new_seats, review.saved_minor = "done", max(new, 0), saved
        await _emit(session, business_id, "admin.seats.cut", "asset", a.id, "done", saved)


# ---------------------------------------------------------------- procurement


async def ask_to_buy(
    session: AsyncSession,
    business: Business,
    *,
    user_id: uuid.UUID,
    item: str,
    reason: str,
    kind: str,
    quotes: list[dict[str, Any]],
) -> PurchaseRequest:
    req = PurchaseRequest(
        business_id=business.id,
        requested_by=user_id,
        item=item[:200],
        reason=reason[:1000],
        kind=kind,
        quotes=[],
        currency=business.currency,
    )
    session.add(req)
    await session.flush()
    for q in quotes:
        await add_quote(session, business, req, q)
    return req


async def add_quote(
    session: AsyncSession, business: Business, req: PurchaseRequest, quote: dict[str, Any]
) -> PurchaseRequest:
    if req.status not in ("quoting",):
        raise Conflict(f"This request is {req.status}")
    amount = int(quote["amount_minor"])
    if amount <= 0:
        raise ValidationFailed("A quote needs an amount")
    req.quotes = [
        *req.quotes,
        {"vendor": str(quote["vendor"])[:200], "amount_minor": amount, "note": str(quote.get("note", ""))[:300]},
    ]
    threshold = int(_admin_settings(business).get("two_quotes_above_minor", DEFAULT_QUOTE_THRESHOLD_MINOR))
    cheapest = min(req.quotes, key=lambda x: x["amount_minor"])
    if len(req.quotes) >= 2 or cheapest["amount_minor"] <= threshold:
        req.chosen, req.status = cheapest, "asked"
        res = await decisions.propose(
            session,
            business.id,
            decisions.Proposal(
                action_type=APPROVE_PURCHASE.key,
                title=f"Buy {req.item} from {cheapest['vendor']}: "
                f"{format_money(cheapest['amount_minor'], req.currency)}",
                summary=f"{req.reason[:200]} ({count(len(req.quotes), 'quote')}; the cheapest was picked)",
                payload={"request_id": str(req.id)},
                preview={"quotes": req.quotes},
                amount_minor=cheapest["amount_minor"],
                currency=req.currency,
                why_now="Someone asked to buy it.",
                if_no="It isn't bought.",
                subject=("purchase_request", req.id),
                requested_by="pack:admin.procurement",
                priority=40,
            ),
        )
        req.decision_id = res.decision_id
    await session.flush()
    return req


@executor(APPROVE_PURCHASE.key)
async def _approve_purchase(ctx: ExecutionContext) -> ExecutionResult:
    from projectx.modules.finance.service import book_bill, propose_payment

    async with ctx.services.db.tenant(ctx.business_id) as session:
        req = await session.get(PurchaseRequest, uuid.UUID(ctx.payload["request_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if req is None or business is None or req.chosen is None:
            raise NotFound("Request not found")
        if req.status == "approved":
            return ExecutionResult(data={"request_id": str(req.id), "already": True})
        amount = int(req.chosen["amount_minor"])
        category = "software" if req.kind == "software" else "other"
        bill, _ = await book_bill(
            session,
            business,
            source_key=f"purchase:{req.id}",
            supplier=req.chosen["vendor"],
            category=category,
            amount_minor=amount,
            currency=req.currency,
            due_date=today_in(business.timezone) + timedelta(days=14),
        )
        await propose_payment(session, business, bill, why=f"Approved purchase: {req.item}.")
        req.status, req.bill_id = "approved", bill.id
        if req.kind in ("software", "device"):
            asset = Asset(
                business_id=business.id,
                kind=req.kind,
                name=req.item,
                vendor=req.chosen["vendor"],
                cost_minor=amount,
                currency=req.currency,
                billing="once" if req.kind == "device" else "yearly",
                renews_on=None if req.kind == "device" else today_in(business.timezone) + timedelta(days=365),
            )
            session.add(asset)
            await session.flush()
            req.asset_id = asset.id
        await _emit(session, business.id, "admin.purchase.approved", "purchase_request", req.id, "approved", amount)
        return ExecutionResult(
            data={"request_id": str(req.id), "bill_id": str(bill.id)},
            amount_minor=amount,
            currency=req.currency,
            summary=f"Approved {req.item}.",
        )


# ---------------------------------------------------------------- travel


async def ask_to_travel(session: AsyncSession, business: Business, **fields: Any) -> Trip:
    from projectx.modules.people.models import Employee

    if fields["end_date"] < fields["start_date"]:
        raise ValidationFailed("The trip ends before it starts")
    e = await session.get(Employee, fields["employee_id"])
    if e is None:
        raise NotFound("Employee not found")
    t = Trip(business_id=business.id, currency=business.currency, **fields)
    session.add(t)
    await session.flush()
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=APPROVE_TRAVEL.key,
            title=f"{e.name} to {t.destination}, {t.start_date:%d %b} to {t.end_date:%d %b}: "
            f"{format_money(t.budget_minor, t.currency)}",
            summary=t.purpose[:300],
            payload={"trip_id": str(t.id)},
            amount_minor=t.budget_minor,
            currency=t.currency,
            why_now="A trip was asked for.",
            if_no="The trip isn't approved.",
            subject=("trip", t.id),
            requested_by="pack:admin.travel",
            priority=40,
        ),
    )
    t.decision_id = res.decision_id
    return t


@executor(APPROVE_TRAVEL.key)
async def _approve_travel(ctx: ExecutionContext) -> ExecutionResult:
    from projectx.modules.people.models import Employee
    from projectx.spine.calendar.service import add_reminder

    async with ctx.services.db.tenant(ctx.business_id) as session:
        t = await session.get(Trip, uuid.UUID(ctx.payload["trip_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if t is None or business is None:
            raise NotFound("Trip not found")
        if t.status != "asked":
            return ExecutionResult(data={"trip_id": str(t.id), "already": t.status})
        e = await session.get(Employee, t.employee_id)
        t.status = "approved"
        start = datetime.combine(t.start_date, time(9), tzinfo=zone(business.timezone))
        if start > utcnow():
            await add_reminder(
                session,
                business,
                title=f"{e.name if e else 'Trip'}: {t.destination}",
                due_at=start,
                kind="task",
                all_day=True,
                notify_before_minutes=[2 * 1440],
                source="agent",
                dedupe_key=f"trip:{t.id}",
                actor=AGENT,
            )
        await _emit(session, business.id, "admin.travel.approved", "trip", t.id, "approved", t.budget_minor)
        return ExecutionResult(
            data={"trip_id": str(t.id)},
            amount_minor=t.budget_minor,
            currency=t.currency,
            summary=f"Approved the trip to {t.destination}.",
        )


async def close_trips(session: AsyncSession, business: Business, today: date) -> int:
    from projectx.modules.people.hr import ExpenseClaim

    n = 0
    ended = (
        await session.execute(
            select(Trip).where(Trip.status == "approved", Trip.end_date < today - timedelta(days=7)).with_for_update()
        )
    ).scalars()
    for t in ended:
        spent = int(
            await session.scalar(
                select(func.coalesce(func.sum(ExpenseClaim.amount_minor), 0)).where(
                    ExpenseClaim.employee_id == t.employee_id,
                    ExpenseClaim.category == "travel",
                    ExpenseClaim.status.in_(("approved", "paid")),
                    ExpenseClaim.spent_on >= t.start_date,
                    ExpenseClaim.spent_on <= t.end_date,
                )
            )
            or 0
        )
        t.status, t.spent_minor = "closed", spent
        await _emit(
            session,
            business.id,
            "admin.travel.closed",
            "trip",
            t.id,
            "over" if spent > t.budget_minor else "within",
            spent,
        )
        n += 1
    return n


# ---------------------------------------------------------------- document filing


def folder_for(title: str) -> tuple[str, int]:
    text = title.lower()
    for name, words, years in FOLDERS:
        if any(w in text for w in words):
            return name, years
    return "other", 0


def _years_on(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February, and that year has none
        return day.replace(year=day.year + years, day=28)


async def file_document(
    services: Services,
    session: AsyncSession,
    business: Business,
    *,
    title: str,
    data: bytes,
    content_type: str,
    document_date: date | None,
) -> tuple[Document, bool]:
    if not data:
        raise ValidationFailed("The file is empty")
    digest = hashlib.sha256(data).hexdigest()
    found = await session.scalar(select(Document).where(Document.sha256 == digest))
    if found is not None:
        return found, False
    folder, years = folder_for(title)
    day = document_date or today_in(business.timezone)
    doc_id = uuid.uuid4()
    key = f"documents/{business.id}/{doc_id}"
    await services.blobs.put(key, data, content_type)
    doc = Document(
        id=doc_id,
        business_id=business.id,
        title=title[:300],
        folder=folder,
        blob_key=key,
        sha256=digest,
        size=len(data),
        content_type=content_type[:100],
        document_date=day,
        keep_until=_years_on(day, years) if years else None,
    )
    session.add(doc)
    await session.flush()
    await _emit(session, business.id, "admin.document.filed", "document", doc.id, folder)
    return doc, True


async def search_documents(session: AsyncSession, q: str, folder: str | None) -> list[Document]:
    stmt = select(Document).order_by(Document.document_date.desc()).limit(100)
    words = re.findall(r"\w{2,}", q.lower())[:6]
    if words:
        stmt = stmt.where(or_(*[func.lower(Document.title).contains(w) for w in words]))
    if folder:
        stmt = stmt.where(Document.folder == folder)
    return list((await session.execute(stmt)).scalars())


async def retention(session: AsyncSession, today: date) -> int:
    rows = (
        await session.execute(
            select(Document).where(
                Document.status == "filed", Document.keep_until.is_not(None), Document.keep_until < today
            )
        )
    ).scalars()
    n = 0
    for d in rows:
        d.status = "review"
        n += 1
    return n


# ---------------------------------------------------------------- backups


async def backup(services: Services, business_id: uuid.UUID) -> Backup:
    from projectx.spine.export import build

    _name, data = await build(services, business_id, AGENT)
    digest = hashlib.sha256(data).hexdigest()
    backup_id = uuid.uuid4()
    key = f"backups/{business_id}/{backup_id}.zip"
    await services.blobs.put(key, data, "application/zip")
    async with services.db.tenant(business_id) as session:
        files = len(zipfile.ZipFile(io.BytesIO(data)).namelist())
        row = Backup(id=backup_id, business_id=business_id, blob_key=key, sha256=digest, size=len(data), files=files)
        session.add(row)
        await session.flush()
        await _emit(session, business_id, "admin.backup.made", "backup", row.id, "made")
    return await verify(services, business_id, backup_id)


async def verify(services: Services, business_id: uuid.UUID, backup_id: uuid.UUID) -> Backup:
    """Read it back: same fingerprint, the archive opens and every file inside is intact."""
    async with services.db.tenant(business_id) as session:
        row = await session.get(Backup, backup_id, with_for_update=True)
        if row is None:
            raise NotFound("Backup not found")
        try:
            data, _ = await services.blobs.get(row.blob_key)
            archive = zipfile.ZipFile(io.BytesIO(data))
            ok = (
                hashlib.sha256(data).hexdigest() == row.sha256
                and archive.testzip() is None
                and len(archive.namelist()) == row.files
            )
        except Exception:
            ok = False
        row.status, row.verified_at = ("verified" if ok else "failed"), utcnow()
        if ok:
            await _emit(session, business_id, "admin.backup.verified", "backup", row.id, "verified")
        else:
            from projectx.spine.incidents import record

            await record(
                session,
                business_id,
                kind="backup_failed",
                module="admin",
                title="A backup failed its check",
                severity=0.7,
                source=("backup", str(row.id)),
                occurred_at=utcnow(),
            )
        old = list(
            (
                await session.execute(
                    select(Backup)
                    .where(Backup.status == "verified")
                    .order_by(Backup.created_at.desc())
                    .offset(BACKUPS_KEPT)
                )
            ).scalars()
        )
        for b in old:
            await services.blobs.delete(b.blob_key)
            b.status = "deleted"
        return row


# ---------------------------------------------------------------- cycles


async def daily(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        await review_seats(session, business, today)
        await close_trips(session, business, today)
        await retention(session, today)


async def weekly(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        enabled = business is not None and _admin_settings(business).get("weekly_backups", True)
    if enabled:
        await backup(services, business_id)


async def numbers(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    saved = await session.scalar(select(func.coalesce(func.sum(SeatReview.saved_minor), 0)))
    waiting = await session.scalar(
        select(func.coalesce(func.sum(SeatReview.saving_minor), 0)).where(SeatReview.status == "open")
    )
    last = await session.scalar(select(func.max(Backup.verified_at)).where(Backup.status == "verified"))
    return {
        "admin": {
            "unused_seat_spend_minor": int(waiting or 0),
            "saved_on_seats_minor": int(saved or 0),
            "last_verified_backup": last.isoformat() if last else None,
        }
    }
