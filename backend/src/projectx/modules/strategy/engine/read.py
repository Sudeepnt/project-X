"""Copy one business's records into a plain `History` (inside its own tenant session; nothing else is visible)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.money import per_whole
from projectx.kernel.time import today_in, zone
from projectx.modules.strategy.engine.history import (
    FUNNEL_STAGES,
    RETAINER_KINDS,
    AdDay,
    BillRec,
    CampaignAdDay,
    CampaignRec,
    ContractRec,
    DealRec,
    EmailRec,
    History,
    InvoiceRec,
    Lead,
    PersonRec,
    ProjectRec,
    RetainerRec,
    SoldWork,
    TicketRec,
)
from projectx.spine.tenancy.models import Business
from projectx.spine.world import figures
from projectx.spine.world.models import WorldFigure

OWED = ("2000", "2100", "2200")  # bills, tax and pay already booked and not paid yet (books.AP, TAX, PAYROLL_LIAB)


class Home:
    """Amounts in the business's own currency. An amount in another one is turned at the latest public rate; with no
    rate it is left out and said, never counted as if it were the same money."""

    def __init__(self, currency: str, rates: dict[str, WorldFigure]) -> None:
        self.currency = currency
        self.rates = rates
        self.turned: set[str] = set()
        self.left_out: Counter[str] = Counter()

    def __call__(self, minor: int | None, currency: str | None) -> int:
        amount = int(minor or 0)
        if not amount or not currency or currency.upper() == self.currency:
            return amount
        rate = self.rates.get(currency.upper())
        if rate is None or not rate.value:
            self.left_out[currency.upper()] += 1
            return 0
        self.turned.add(currency.upper())
        worth: float = amount / per_whole(currency) * float(rate.value) * per_whole(self.currency)
        return round(worth)

    @property
    def seen(self) -> set[str]:
        return self.turned | set(self.left_out)

    def notes(self) -> list[str]:
        out = []
        for c in sorted(self.turned):
            r = self.rates[c]
            day = date.fromisoformat(r.as_of)
            out.append(
                f"Amounts in {c} are counted in {self.currency} at {r.value:,.4g}, the rate of {day.day} {day:%B %Y} "
                f"({r.source})."
            )
        for c, n in sorted(self.left_out.items()):
            out.append(f"{n} amount{'s' * (n != 1)} in {c} left out: there is no exchange rate for it yet.")
        return out


async def _outside(session: AsyncSession, business: Business, h: History, home: Home) -> None:
    """How fast prices rise here, and what was turned into this currency. What is missing is asked for."""
    today = today_in(business.timezone)
    rise = await figures.inflation(session, business.country, today)
    if rise is not None:
        h.prices_per_year, h.prices_note = rise.value, f"{rise.source}, {rise.as_of}"
    h.rates = {c: float(r.value) for c, r in home.rates.items() if r.value}
    h.money_notes = home.notes()


async def read_history(session: AsyncSession, business: Business) -> History:
    from projectx.modules.finance import books
    from projectx.modules.finance.models import Account, Bill, Invoice, JournalEntry, JournalLine
    from projectx.modules.finance.payments import CustomerSubscription, Plan
    from projectx.modules.gtm.models import Message
    from projectx.modules.gtm.models.ads import AdAccount, AdCampaign, AdMetricDaily
    from projectx.modules.gtm.models.strategy import Campaign
    from projectx.modules.legal.models import Contract
    from projectx.modules.ops.models import Project, Task, Ticket
    from projectx.modules.people.models import Employee, PayrollRun
    from projectx.spine.calendar.models import CalendarEvent
    from projectx.spine.twin.models import STAGES, Contact, ContactStageChange, Deal

    tz = zone(business.timezone)

    def day(moment: datetime) -> date:
        return moment.astimezone(tz).date()

    h = History(currency=business.currency, started_on=day(business.created_at))
    home = Home(business.currency, await figures.rates(session, business.currency, today_in(business.timezone)))

    # When each contact first reached a funnel stage, counted as GTM's goal metrics count it: the first move into the
    # stage (or beyond) from an earlier one; with no such move on record, its arrival if it is there now.
    rank = {s: i for i, s in enumerate(STAGES)}
    crossed: dict[object, dict[str, date]] = {}
    for cid, changed, to_stage, from_stage in (
        await session.execute(
            select(
                ContactStageChange.contact_id,
                ContactStageChange.changed_at,
                ContactStageChange.to_stage,
                ContactStageChange.from_stage,
            ).where(ContactStageChange.to_stage.is_not(None))
        )
    ).all():
        for stage in FUNNEL_STAGES:
            earlier = from_stage is None or rank.get(from_stage, 99) < rank[stage]
            if rank.get(to_stage, -1) >= rank[stage] and earlier:
                seen = crossed.setdefault(cid, {})
                seen[stage] = min(seen.get(stage, day(changed)), day(changed))

    keys: dict[object, int] = {}
    arrived: dict[object, date] = {}
    for cid, created, source, stage_now, first_campaign, first_touch in (
        await session.execute(
            select(
                Contact.id,
                Contact.created_at,
                Contact.source,
                Contact.stage,
                Contact.first_campaign_id,
                Contact.first_touch,
            )
        )
    ).all():
        keys[cid] = len(keys)
        arrived[cid] = day(created)
        reached = []
        for stage in FUNNEL_STAGES:
            on = crossed.get(cid, {}).get(stage)
            if on is None and rank.get(stage_now, -1) >= rank[stage]:
                on = arrived[cid]
            if on is not None:
                reached.append((stage, max(on, arrived[cid])))
        platform = (first_touch or {}).get("platform") if isinstance(first_touch, dict) else None
        h.leads.append(
            Lead(
                keys[cid],
                arrived[cid],
                source,
                tuple(reached),
                str(first_campaign) if first_campaign else None,
                str(platform)[:30] if platform else None,
            )
        )
    for camp_id, name, status, playbook in (
        await session.execute(select(Campaign.id, Campaign.name, Campaign.status, Campaign.playbook_key))
    ).all():
        h.campaigns[str(camp_id)] = CampaignRec(str(camp_id), name, status, playbook)

    subscribed = set(
        (
            await session.execute(
                select(CustomerSubscription.contact_id).where(CustomerSubscription.contact_id.is_not(None))
            )
        )
        .scalars()
        .all()
    )
    churned: dict[object, list[date]] = {}
    for cid, changed in (
        await session.execute(
            select(ContactStageChange.contact_id, ContactStageChange.changed_at).where(
                ContactStageChange.to_side_state == "churned"
            )
        )
    ).all():
        churned.setdefault(cid, []).append(day(changed))

    for d in (await session.execute(select(Deal))).scalars():
        kind = "retainer" if d.deal_type in RETAINER_KINDS else "one_time"
        fee = int((d.attributes or {}).get("monthly_fee_minor") or d.value_minor)
        monthly = home(fee if kind == "retainer" else d.value_minor, d.currency)
        closed_at = d.won_at if d.status == "won" else d.lost_at if d.status == "lost" else None
        closed = day(closed_at) if closed_at else None
        h.deals.append(
            DealRec(
                created=day(d.created_at),
                kind=kind,
                value_minor=monthly,
                closed=closed,
                won=None if closed is None else d.status == "won",
                lead_key=keys.get(d.contact_id),
                lead_arrived=arrived.get(d.contact_id),
                lost_reason=d.lost_reason if d.status == "lost" else None,
                expected=d.expected_close,
            )
        )
        if kind == "retainer" and d.status == "won" and closed and d.contact_id not in subscribed:
            ended = min((c for c in churned.get(d.contact_id, []) if c >= closed), default=None)
            h.retainers.append(RetainerRec(closed, monthly, ended))

    for created, updated, status, amount, interval, currency in (
        await session.execute(
            select(
                CustomerSubscription.created_at,
                CustomerSubscription.updated_at,
                CustomerSubscription.status,
                Plan.amount_minor,
                Plan.interval,
                Plan.currency,
            ).join(Plan, Plan.id == CustomerSubscription.plan_id)
        )
    ).all():
        monthly = home(amount if interval == "month" else amount // 12, currency)
        h.retainers.append(RetainerRec(day(created), monthly, day(updated) if status == "canceled" else None))

    for issued, due, total, currency, status, paid_at in (
        await session.execute(
            select(
                Invoice.issue_date,
                Invoice.due_date,
                Invoice.total_minor,
                Invoice.currency,
                Invoice.status,
                Invoice.paid_at,
            ).where(Invoice.issue_date.is_not(None), Invoice.status != "void")
        )
    ).all():
        paid = day(paid_at) if status == "paid" and paid_at else None
        h.invoices.append(InvoiceRec(issued, home(total, currency), due, paid))

    for due, done in (
        await session.execute(select(Project.due_on, Project.done_at).where(Project.due_on.is_not(None)))
    ).all():
        h.projects.append(ProjectRec(due, day(done) if done else None))
    for opened, first in (await session.execute(select(Ticket.created_at, Ticket.first_response_at))).all():
        h.tickets.append(TicketRec(opened, first))
    h.meetings = [
        day(s)
        for s in (
            await session.execute(
                select(CalendarEvent.starts_at).where(
                    CalendarEvent.kind == "meeting", CalendarEvent.status == "scheduled"
                )
            )
        ).scalars()
    ]
    for sent, clicked in (
        await session.execute(
            select(Message.sent_at, Message.clicked_at).where(Message.channel == "email", Message.sent_at.is_not(None))
        )
    ).all():
        h.emails.append(EmailRec(day(sent), day(clicked) if clicked else None))
    spent: dict[date, list[int]] = {}
    for camp_id, d, currency, amount, n in (
        await session.execute(
            select(
                AdCampaign.campaign_id,
                AdMetricDaily.day,
                AdAccount.currency,
                func.sum(AdMetricDaily.spend_minor),
                func.sum(AdMetricDaily.leads),
            )
            .join(AdCampaign, AdCampaign.id == AdMetricDaily.ad_campaign_id)
            .join(AdAccount, AdAccount.id == AdCampaign.ad_account_id)
            .group_by(AdCampaign.campaign_id, AdMetricDaily.day, AdAccount.currency)
            .order_by(AdMetricDaily.day)
        )
    ).all():
        cost = home(int(amount or 0), currency)
        total_day = spent.setdefault(d, [0, 0])
        total_day[0] += cost
        total_day[1] += int(n or 0)
        if camp_id is not None:
            h.campaign_ads.append(CampaignAdDay(str(camp_id), d, cost, int(n or 0)))
    h.ads = [AdDay(d, cost, n) for d, (cost, n) in spent.items()]

    signed = func.sum(JournalLine.debit_minor - JournalLine.credit_minor)
    for entry_date, code, kind, currency, amount in (
        await session.execute(
            select(JournalEntry.entry_date, Account.code, Account.type, JournalEntry.currency, signed)
            .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
            .join(Account, Account.id == JournalLine.account_id)
            .where(case((Account.code.in_((books.CASH, *OWED)), True), else_=Account.type.in_(("income", "expense"))))
            .group_by(JournalEntry.entry_date, Account.code, Account.type, JournalEntry.currency)
        )
    ).all():
        value = home(int(amount or 0), currency)
        if code == books.CASH:
            h.cash.append((entry_date, value))
        elif code in OWED:
            h.owing.append((entry_date, -value))  # credit-normal: what is still to be paid out
        elif kind == "income":
            h.income.append((entry_date, -value))  # credit-normal
        else:
            h.expenses.append((entry_date, value))
    await _still_to_come(
        session, h, day, home, Task=Task, Project=Project, Invoice=Invoice, Bill=Bill, Employee=Employee
    )
    h.payroll = [
        day(at)
        for at in (await session.execute(select(PayrollRun.created_at).where(PayrollRun.status != "draft"))).scalars()
    ]
    for created, signed_at, ends, value, currency, renews in (
        await session.execute(
            select(
                Contract.created_at,
                Contract.signed_at,
                Contract.end_date,
                Contract.value_minor,
                Contract.currency,
                Contract.auto_renews,
            ).where(Contract.kind == "customer", Contract.status == "active", Contract.end_date.is_not(None))
        )
    ).all():
        h.contracts.append(ContractRec(day(signed_at or created), ends, home(value, currency), renews))
    await _outside(session, business, h, home)
    return h


async def _still_to_come(
    session: AsyncSession, h: History, day: Callable[[datetime], date], home: Home, *, Task: Any, Project: Any,
    Invoice: Any, Bill: Any, Employee: Any,
) -> None:  # fmt: skip
    """What is already settled about the months ahead: work sold and not billed, bills that fall due, people who join
    or leave."""
    for started, due, amount, currency, done, created in (
        await session.execute(
            select(
                Project.started_on, Task.due_on, Task.billable_minor, Project.currency, Task.done_at, Task.created_at
            )
            .join(Project, Project.id == Task.project_id)
            .where(Project.billing == "milestones", Project.status != "on_hold", Task.billable_minor > 0)
        )
    ).all():
        worth, known = home(amount, currency), min(started, day(created))
        h.sold.append(SoldWork(known, due or started, worth, day(done) if done else None))
    for created, subtotal, currency in (
        await session.execute(
            select(Invoice.created_at, Invoice.subtotal_minor, Invoice.currency).where(Invoice.status == "draft")
        )
    ).all():
        if subtotal > 0:
            h.sold.append(SoldWork(day(created), day(created), home(subtotal, currency), None, milestone=False))
    for created, due, amount, currency, paid_at in (
        await session.execute(
            select(Bill.created_at, Bill.due_date, Bill.amount_minor, Bill.currency, Bill.paid_at).where(
                Bill.status != "void"
            )
        )
    ).all():
        h.bills.append(BillRec(day(created), due, home(amount, currency), day(paid_at) if paid_at else None))
    for created, start, end, monthly, currency in (
        await session.execute(
            select(
                Employee.created_at,
                Employee.start_date,
                Employee.end_date,
                Employee.monthly_salary_minor,
                Employee.currency,
            ).where(Employee.monthly_salary_minor > 0)
        )
    ).all():
        h.people.append(PersonRec(day(created), start, home(monthly, currency), end))
