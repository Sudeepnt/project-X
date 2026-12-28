"""Finance planning and reporting (blueprint §6 finance: "cash forecast, budget, management reports, investor updates,
data room"; graded by forecast error and days to close).

- Cash forecast. Thirteen weeks from today's cash: open invoices come in on their due date pushed by how late this
  business's customers usually pay, open bills go out on their due dates, payroll on pay day, and the usual monthly
  spend that isn't billed (from the last three months) spread over the weeks. Every Monday a snapshot is kept; four
  weeks later it is checked against the cash that actually came, so the forecast error is a real number.
- Budget. Amounts per account per month; the variance is read from the books.
- Management report. When a month closes: profit and loss, balance sheet, runway, receivables by age and the budget
  variance, all computed in code.
- Investor update. From the management report, a short draft in plain words; sending it to the investor list asks first.
- Data room. Folders of documents (reports land there by themselves), shared by an expiring link; every view is logged.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel import keys
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow
from projectx.kernel.words import count
from projectx.modules.finance import books
from projectx.modules.finance.models import Bill, Invoice
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("finance")
WEEKS = 13

SEND_UPDATE = register_action(
    ActionType(
        key="finance.send_investor_update",
        module="finance",
        pack="finance.investors",
        title="Send the investor update",
        yes="Approve and send",
        description="Email the monthly update to the investor list.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        public=True,
    )
)


class CashForecast(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_cash_forecasts"
    __table_args__ = (Index("uq_fin_forecast_day", "business_id", "made_on", unique=True),)

    made_on: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3))
    start_cash_minor: Mapped[int]
    weeks: Mapped[list[Any]] = mapped_column(default=list)  # [{week_start, inflow, outflow, closing}]
    lowest_minor: Mapped[int]
    lowest_week: Mapped[str] = mapped_column(String(10))
    checked_on: Mapped[date | None] = mapped_column(Date)
    actual_minor: Mapped[int | None]  # cash four weeks later
    error_bp: Mapped[int | None]  # |forecast - actual| / |actual|, basis points


class BudgetLine(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_budget_lines"
    __table_args__ = (Index("uq_fin_budget", "business_id", "period", "account_code", unique=True),)

    period: Mapped[str] = mapped_column(String(7))
    account_code: Mapped[str] = mapped_column(String(10))
    amount_minor: Mapped[int]


class ManagementReport(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_management_reports"
    __table_args__ = (Index("uq_fin_mgmt_report", "business_id", "period", unique=True),)

    period: Mapped[str] = mapped_column(String(7))
    body: Mapped[dict[str, Any]] = mapped_column(default=dict)


class InvestorUpdate(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_investor_updates"
    __table_args__ = (Index("uq_fin_investor_update", "business_id", "period", unique=True),)

    period: Mapped[str] = mapped_column(String(7))
    subject: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | sent
    recipients: Mapped[int] = mapped_column(Integer, default=0)
    decision_id: Mapped[uuid.UUID | None]
    sent_at: Mapped[datetime | None]


class RoomDocument(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_room_documents"

    folder: Mapped[str] = mapped_column(String(60))  # finance | legal | people | product | company
    title: Mapped[str] = mapped_column(String(200))
    blob_key: Mapped[str | None] = mapped_column(String(300))
    body: Mapped[dict[str, Any] | None]  # generated reports keep their numbers here
    source: Mapped[str] = mapped_column(String(60), default="upload")


class RoomLink(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_room_links"

    label: Mapped[str] = mapped_column(String(200))  # who it's for
    folders: Mapped[list[Any]] = mapped_column(default=list)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class RoomView(IdMixin, TenantMixin, Base):
    __tablename__ = "fin_room_views"

    link_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID | None]
    viewed_at: Mapped[datetime] = mapped_column(default=utcnow)


class ForecastEvent(EventData):
    forecast_id: str
    lowest_minor: int
    error_bp: int | None = None


class ReportEvent(EventData):
    report_id: str
    period: str


class RoomEvent(EventData):
    link_id: str
    document_id: str | None = None


register_event("finance.forecast.made", "A 13-week cash forecast was made", ForecastEvent)
register_event("finance.forecast.checked", "A past cash forecast was checked against the cash that came", ForecastEvent)
register_event("finance.report.made", "A monthly management report was made from the closed books", ReportEvent)
register_event("finance.investor_update.sent", "The investor update was sent", ReportEvent)
register_event("finance.data_room.shared", "A data room link was made", RoomEvent)
register_event("finance.data_room.viewed", "Someone opened a data room document", RoomEvent)


# ---------------------------------------------------------------- cash forecast


async def _days_late(session: AsyncSession) -> int:
    """How late this business's customers usually pay (median of paid invoices, at most 60 days)."""
    rows = (
        await session.execute(
            select(Invoice.paid_at, Invoice.due_date)
            .where(Invoice.status == "paid", Invoice.paid_at.is_not(None), Invoice.due_date.is_not(None))
            .order_by(Invoice.paid_at.desc())
            .limit(50)
        )
    ).all()
    late = sorted(max(0, (p.date() - d).days) for p, d in rows if p and d)
    return min(60, late[len(late) // 2]) if late else 0


async def _usual_spend(session: AsyncSession, today: date) -> int:
    """Average monthly cash out over the last three full months that didn't go through a bill."""
    first = today.replace(day=1)
    start = first
    for _ in range(3):
        start = (start - timedelta(days=1)).replace(day=1)
    pnl = await books.profit_and_loss(session, start, first)
    billed = int(
        await session.scalar(
            select(func.coalesce(func.sum(Bill.amount_minor), 0)).where(
                Bill.due_date >= start, Bill.due_date < first, Bill.category.not_in(("tax", "refund"))
            )
        )
        or 0
    )
    return max(0, (int(pnl["total_expenses_minor"]) - billed) // 3)


async def forecast(session: AsyncSession, business: Business, today: date) -> dict[str, Any]:
    from projectx.modules.people.models import Employee, PeopleSettings

    cash = (await books.balances(session)).get(books.CASH, 0)
    lag = timedelta(days=await _days_late(session))
    starts = [today + timedelta(days=7 * i) for i in range(WEEKS)]

    def week_of(day: date) -> int | None:
        if day < today:
            return 0  # overdue: expected in the first week
        i = (day - today).days // 7
        return i if i < WEEKS else None

    inflow = [0] * WEEKS
    outflow = [0] * WEEKS
    for inv in (
        await session.execute(
            select(Invoice).where(
                Invoice.status.in_(("sent", "partially_paid", "overdue")), Invoice.currency == business.currency
            )
        )
    ).scalars():
        w = week_of((inv.due_date or today) + lag)
        if w is not None:
            inflow[w] += inv.total_minor - inv.paid_minor
    for bill in (
        await session.execute(select(Bill).where(Bill.status == "open", Bill.currency == business.currency))
    ).scalars():
        w = week_of(bill.due_date)
        if w is not None:
            outflow[w] += bill.amount_minor
    settings = await session.get(PeopleSettings, business.id)
    pay_day = settings.pay_day if settings else 28
    payroll = int(
        await session.scalar(
            select(func.coalesce(func.sum(Employee.monthly_salary_minor), 0)).where(
                Employee.status.in_(("active", "onboarding", "leaving"))
            )
        )
        or 0
    )
    billed_payroll = {
        b.due_date.strftime("%Y-%m")
        for b in (
            await session.execute(select(Bill).where(Bill.category == "payroll", Bill.status == "open"))
        ).scalars()
    }
    d = today
    while payroll and d < today + timedelta(days=7 * WEEKS):
        try:
            pay = d.replace(day=pay_day)
        except ValueError:
            pay = (d.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        if pay >= today and pay.strftime("%Y-%m") not in billed_payroll:
            w = week_of(pay)
            if w is not None:
                outflow[w] += payroll
        d = (d.replace(day=1) + timedelta(days=32)).replace(day=1)
    usual = await _usual_spend(session, today)
    for w in range(WEEKS):
        outflow[w] += usual * 12 // 52
    weeks: list[dict[str, Any]] = []
    running = cash
    for i in range(WEEKS):
        running += inflow[i] - outflow[i]
        weeks.append(
            {"week_start": starts[i].isoformat(), "inflow": inflow[i], "outflow": outflow[i], "closing": running}
        )
    low = min(weeks, key=lambda x: x["closing"])
    return {
        "made_on": today.isoformat(),
        "currency": business.currency,
        "start_cash_minor": cash,
        "customers_pay_days_late": lag.days,
        "usual_monthly_spend_minor": usual,
        "weeks": weeks,
        "lowest_minor": low["closing"],
        "lowest_week": low["week_start"],
        "runs_out": low["closing"] < 0,
    }


async def snapshot(session: AsyncSession, business: Business, today: date) -> CashForecast:
    found = await session.scalar(select(CashForecast).where(CashForecast.made_on == today))
    if found is not None:
        return found
    f = await forecast(session, business, today)
    row = CashForecast(
        business_id=business.id,
        made_on=today,
        currency=f["currency"],
        start_cash_minor=f["start_cash_minor"],
        weeks=f["weeks"],
        lowest_minor=f["lowest_minor"],
        lowest_week=f["lowest_week"],
    )
    session.add(row)
    await session.flush()
    await append(
        session,
        business_id=business.id,
        type="finance.forecast.made",
        actor=AGENT,
        subject=("cash_forecast", row.id),
        data={"forecast_id": str(row.id), "lowest_minor": row.lowest_minor},
    )
    if f["runs_out"]:
        from projectx.spine.notifications.service import notify

        await notify(
            session,
            business.id,
            kind="finance.cash_low",
            level="warning",
            title=f"Cash may run out the week of {f['lowest_week']}",
            body=f"Lowest point: {format_money(f['lowest_minor'], f['currency'])}.",
            link="/books",
        )
    return row


async def check_forecasts(session: AsyncSession, business: Business, today: date) -> int:
    """Forecasts made four weeks ago: compare week 4's closing cash with today's cash."""
    cash = (await books.balances(session)).get(books.CASH, 0)
    rows = (
        await session.execute(
            select(CashForecast).where(
                CashForecast.checked_on.is_(None), CashForecast.made_on <= today - timedelta(days=28)
            )
        )
    ).scalars()
    n = 0
    for f in rows:
        predicted = int(f.weeks[3]["closing"]) if len(f.weeks) > 3 else f.start_cash_minor
        f.checked_on, f.actual_minor = today, cash
        f.error_bp = abs(predicted - cash) * 10000 // max(abs(cash), 1)
        await append(
            session,
            business_id=business.id,
            type="finance.forecast.checked",
            actor=AGENT,
            subject=("cash_forecast", f.id),
            data={"forecast_id": str(f.id), "lowest_minor": f.lowest_minor, "error_bp": f.error_bp},
        )
        n += 1
    return n


# ---------------------------------------------------------------- budget and reports


PLANNED = ("income", "expense")  # the kinds of account a plan is set for


async def set_budget(session: AsyncSession, business_id: uuid.UUID, period: str, lines: dict[str, int]) -> int:
    from sqlalchemy.dialects.postgresql import insert

    accounts = {a for a, *_ in books.CHART}
    for code, amount in lines.items():
        if code not in accounts:
            raise ValidationFailed(f"No account {code}")
        await session.execute(
            insert(BudgetLine)
            .values(id=uuid.uuid4(), business_id=business_id, period=period, account_code=code, amount_minor=amount)
            .on_conflict_do_update(
                index_elements=["business_id", "period", "account_code"], set_={"amount_minor": amount}
            )
        )
    return len(lines)


def _month(period: str) -> tuple[date, date]:
    start = date.fromisoformat(period + "-01")
    return start, (start + timedelta(days=32)).replace(day=1)


async def variance(session: AsyncSession, period: str) -> list[dict[str, Any]]:
    start, end = _month(period)
    actual = await books.balances(session, start=start, end=end)
    names = {code: name for code, name, _ in books.CHART}
    kinds = {code: kind for code, _, kind in books.CHART}
    rows = []
    for line in (await session.execute(select(BudgetLine).where(BudgetLine.period == period))).scalars():
        got = actual.get(line.account_code, 0)
        rows.append(
            {
                "account": names.get(line.account_code, line.account_code),
                "code": line.account_code,
                "kind": kinds.get(line.account_code, "expense"),  # income: more is good; expense: less is good
                "budget_minor": line.amount_minor,
                "actual_minor": got,
                "variance_minor": got - line.amount_minor,
            }
        )
    return rows


async def receivables_by_age(session: AsyncSession, today: date) -> dict[str, int]:
    buckets = {"current": 0, "1_30": 0, "31_60": 0, "61_90": 0, "over_90": 0}
    for inv in (
        await session.execute(select(Invoice).where(Invoice.status.in_(("sent", "partially_paid", "overdue"))))
    ).scalars():
        late = (today - inv.due_date).days if inv.due_date else 0
        key = (
            "current"
            if late <= 0
            else "1_30"
            if late <= 30
            else "31_60"
            if late <= 60
            else "61_90"
            if late <= 90
            else "over_90"
        )
        buckets[key] += inv.total_minor - inv.paid_minor
    return buckets


async def report_body(session: AsyncSession, business: Business, period: str) -> dict[str, Any]:
    """The month's numbers, worked out from the books. Reading this saves nothing."""
    start, end = _month(period)
    today = today_in(business.timezone)
    prev_start = (start - timedelta(days=1)).replace(day=1)
    return {
        "period": period,
        "currency": business.currency,
        "profit_and_loss": await books.profit_and_loss(session, start, end),
        "previous_month": await books.profit_and_loss(session, prev_start, start),
        "balance_sheet": await books.balance_sheet(session),
        "runway": await books.runway(session, end),
        "receivables_by_age": await receivables_by_age(session, today),
        "budget_variance": await variance(session, period),
    }


def _report_title(period: str) -> str:
    return f"Management report {period}"


async def management_report(session: AsyncSession, business: Business, period: str) -> ManagementReport:
    """The saved report of a month: made once (with its data room copy), then kept in step with the books."""
    found = await session.scalar(select(ManagementReport).where(ManagementReport.period == period))
    body = await report_body(session, business, period)
    if found is not None:
        found.body = body
        copies = await session.execute(
            select(RoomDocument).where(RoomDocument.source == "report", RoomDocument.title == _report_title(period))
        )
        for copy in copies.scalars():  # what investors open must not fall behind the books
            copy.body = body
        return found
    row = ManagementReport(business_id=business.id, period=period, body=body)
    session.add(row)
    await session.flush()
    session.add(
        RoomDocument(business_id=business.id, folder="finance", title=_report_title(period), body=body, source="report")
    )
    await append(
        session,
        business_id=business.id,
        type="finance.report.made",
        actor=AGENT,
        subject=("management_report", row.id),
        data={"report_id": str(row.id), "period": period},
    )
    await draft_investor_update(session, business, row)
    return row


@on("finance.month.closed", "finance.management_report")
async def on_closed(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        business = await session.get(Business, ctx.business_id)
        if business is None:
            return None
        row = await management_report(session, business, ctx.data["period"])
        # A report that was already there (made before the close) still gets its investor update.
        await draft_investor_update(session, business, row)
        return {"report_id": str(row.id)}


# ---------------------------------------------------------------- investor updates


def _investors(business: Business) -> list[str]:
    return [str(x) for x in ((business.settings or {}).get("investors") or {}).get("emails", [])][:200]


investor_emails = _investors


def _pct(now: int, before: int) -> str:
    if not before:
        return ""
    change = (now - before) * 100 / abs(before)
    return f" ({'up' if change >= 0 else 'down'} {abs(change):.0f}% on last month)"


async def draft_investor_update(
    session: AsyncSession, business: Business, report: ManagementReport
) -> InvestorUpdate | None:
    """A plain draft from the numbers; the founder adds the story, then it asks before going out."""
    if not _investors(business):
        return None
    if await session.scalar(select(InvestorUpdate.id).where(InvestorUpdate.period == report.period)):
        return None
    b, cur = report.body, business.currency
    pnl, prev = b["profit_and_loss"], b["previous_month"]
    runway = b["runway"]["months"]
    text = (
        f"{business.name}: update for {report.period}\n\n"
        f"Revenue: {format_money(pnl['total_income_minor'], cur)}"
        f"{_pct(pnl['total_income_minor'], prev['total_income_minor'])}\n"
        f"Spending: {format_money(pnl['total_expenses_minor'], cur)}\n"
        f"Profit: {format_money(pnl['net_minor'], cur)}\n"
        f"Cash: {format_money(b['runway']['cash_minor'], cur)}"
        + (f", about {runway} months of runway\n" if runway else ", not burning cash\n")
        + "\nWhat went well:\n- \n\nWhat was hard:\n- \n\nWhere you can help:\n- \n"
    )
    up = InvestorUpdate(
        business_id=business.id, period=report.period, subject=f"{business.name} update: {report.period}", text=text
    )
    session.add(up)
    await session.flush()
    out = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=SEND_UPDATE.key,
            title=f"Send the {report.period} investor update to {count(len(_investors(business)), 'investor')}",
            summary="Fill in the three short sections first; the numbers come from the closed books.",
            payload={"update_id": str(up.id)},
            preview={"text": text},
            why_now="The month's books are closed.",
            if_no="No update goes out this month.",
            subject=("investor_update", up.id),
            requested_by="pack:finance.investors",
            priority=50,
        ),
    )
    up.decision_id = out.decision_id
    return up


@executor(SEND_UPDATE.key)
async def _send_update(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        up = await session.get(InvestorUpdate, uuid.UUID(ctx.payload["update_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if up is None or business is None:
            raise NotFound("Update not found")
        if up.status == "sent":
            return ExecutionResult(data={"update_id": str(up.id), "already": True})
        text = str(ctx.payload.get("text") or up.text)  # the founder's edit, if any
        to = _investors(business)
        for email in to:
            await queue_email(
                session,
                to=email,
                subject=up.subject,
                text=text,
                html=text.replace("\n", "<br>"),
                business_id=business.id,
                agent=True,
            )
        up.text, up.status, up.sent_at, up.recipients = text, "sent", utcnow(), len(to)
        await append(
            session,
            business_id=business.id,
            type="finance.investor_update.sent",
            actor=AGENT,
            subject=("investor_update", up.id),
            data={"report_id": str(up.id), "period": up.period},
        )
        return ExecutionResult(data={"update_id": str(up.id), "recipients": len(to)}, summary=f"Sent to {len(to)}.")


# ---------------------------------------------------------------- data room


def room_token(services: Services, business_id: uuid.UUID, link_id: uuid.UUID) -> str:
    from projectx.modules.finance.payments import _sign

    return _sign(keys.signing(services.settings, "link"), "room", business_id, link_id)


FOLDERS = ("finance", "legal", "people", "product", "company")


def room_url(services: Services, business_id: uuid.UUID, link_id: uuid.UUID) -> str:
    """The page an investor opens (the web app draws it from the public data room routes)."""
    return f"{services.settings.base_url}/data-room/{room_token(services, business_id, link_id)}"


async def share_room(
    services: Services, session: AsyncSession, business_id: uuid.UUID, *, label: str, folders: list[str], days: int
) -> tuple[RoomLink, str]:
    link = RoomLink(business_id=business_id, label=label, folders=folders, expires_at=utcnow() + timedelta(days=days))
    session.add(link)
    await session.flush()
    await append(
        session,
        business_id=business_id,
        type="finance.data_room.shared",
        actor=AGENT,
        subject=("room_link", link.id),
        data={"link_id": str(link.id)},
    )
    return link, room_url(services, business_id, link.id)


async def open_room(services: Services, token: str, document_id: uuid.UUID | None) -> dict[str, Any]:
    from projectx.modules.finance.payments import _unsign

    ids = _unsign(keys.checking(services.settings, "link"), "room", token)
    if ids is None:
        raise NotFound("Link not found")
    business_id, link_id = ids
    async with services.db.tenant(business_id) as session:
        link = await session.get(RoomLink, link_id)
        if link is None or link.revoked_at is not None or link.expires_at < utcnow():
            raise NotFound("This link has expired")
        docs = list(
            (await session.execute(select(RoomDocument).where(RoomDocument.folder.in_(link.folders)))).scalars()
        )
        if document_id is None:
            business = await session.get(Business, business_id)
            return {
                "from": business.name if business else "",
                "label": link.label,
                "expires_at": link.expires_at.isoformat(),
                "documents": [
                    {"id": str(d.id), "folder": d.folder, "title": d.title, "source": d.source} for d in docs
                ],
            }
        doc = next((d for d in docs if d.id == document_id), None)
        if doc is None:
            raise NotFound("Document not found")
        session.add(RoomView(business_id=business_id, link_id=link.id, document_id=doc.id))
        await append(
            session,
            business_id=business_id,
            type="finance.data_room.viewed",
            actor=Actor.system("data_room"),
            subject=("room_document", doc.id),
            data={"link_id": str(link.id), "document_id": str(doc.id)},
        )
        return {
            "id": str(doc.id),
            "title": doc.title,
            "body": doc.body,
            "download": services.blobs.signed_url(doc.blob_key, ttl_s=600) if doc.blob_key else None,
        }


# ---------------------------------------------------------------- cycles


async def weekly(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        await books.setup(session, business)
        await check_forecasts(session, business, today)
        await snapshot(session, business, today)
