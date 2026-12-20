"""Copy one business's records into a plain `History` (inside its own tenant session; nothing else is visible)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import zone
from projectx.modules.strategy.engine.history import (
    FUNNEL_STAGES,
    RETAINER_KINDS,
    AdDay,
    CampaignAdDay,
    CampaignRec,
    DealRec,
    EmailRec,
    History,
    InvoiceRec,
    Lead,
    ProjectRec,
    RetainerRec,
    TicketRec,
)
from projectx.spine.tenancy.models import Business


async def read_history(session: AsyncSession, business: Business) -> History:
    from projectx.modules.finance import books
    from projectx.modules.finance.models import Account, Invoice, JournalEntry, JournalLine
    from projectx.modules.finance.payments import CustomerSubscription, Plan
    from projectx.modules.gtm.models import Message
    from projectx.modules.gtm.models.ads import AdCampaign, AdMetricDaily
    from projectx.modules.gtm.models.strategy import Campaign
    from projectx.modules.ops.models import Project, Ticket
    from projectx.spine.calendar.models import CalendarEvent
    from projectx.spine.twin.models import STAGES, Contact, ContactStageChange, Deal

    tz = zone(business.timezone)

    def day(moment: datetime) -> date:
        return moment.astimezone(tz).date()

    h = History(currency=business.currency, started_on=day(business.created_at))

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
        monthly = int((d.attributes or {}).get("monthly_fee_minor") or d.value_minor)
        closed_at = d.won_at if d.status == "won" else d.lost_at if d.status == "lost" else None
        closed = day(closed_at) if closed_at else None
        h.deals.append(
            DealRec(
                created=day(d.created_at),
                kind=kind,
                value_minor=monthly if kind == "retainer" else d.value_minor,
                closed=closed,
                won=None if closed is None else d.status == "won",
                lead_key=keys.get(d.contact_id),
                lead_arrived=arrived.get(d.contact_id),
                lost_reason=d.lost_reason if d.status == "lost" else None,
            )
        )
        if kind == "retainer" and d.status == "won" and closed and d.contact_id not in subscribed:
            ended = min((c for c in churned.get(d.contact_id, []) if c >= closed), default=None)
            h.retainers.append(RetainerRec(closed, monthly, ended))

    for created, updated, status, amount, interval in (
        await session.execute(
            select(
                CustomerSubscription.created_at,
                CustomerSubscription.updated_at,
                CustomerSubscription.status,
                Plan.amount_minor,
                Plan.interval,
            ).join(Plan, Plan.id == CustomerSubscription.plan_id)
        )
    ).all():
        monthly = amount if interval == "month" else amount // 12
        h.retainers.append(RetainerRec(day(created), monthly, day(updated) if status == "canceled" else None))

    for issued, due, total, status, paid_at in (
        await session.execute(
            select(Invoice.issue_date, Invoice.due_date, Invoice.total_minor, Invoice.status, Invoice.paid_at).where(
                Invoice.issue_date.is_not(None), Invoice.status != "void"
            )
        )
    ).all():
        h.invoices.append(InvoiceRec(issued, total, due, day(paid_at) if status == "paid" and paid_at else None))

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
    h.ads = [
        AdDay(d, int(s), int(n))
        for d, s, n in (
            await session.execute(
                select(AdMetricDaily.day, func.sum(AdMetricDaily.spend_minor), func.sum(AdMetricDaily.leads)).group_by(
                    AdMetricDaily.day
                )
            )
        ).all()
    ]

    for camp_id, d, s, n in (
        await session.execute(
            select(
                AdCampaign.campaign_id,
                AdMetricDaily.day,
                func.sum(AdMetricDaily.spend_minor),
                func.sum(AdMetricDaily.leads),
            )
            .join(AdCampaign, AdCampaign.id == AdMetricDaily.ad_campaign_id)
            .where(AdCampaign.campaign_id.is_not(None))
            .group_by(AdCampaign.campaign_id, AdMetricDaily.day)
        )
    ).all():
        h.campaign_ads.append(CampaignAdDay(str(camp_id), d, int(s or 0), int(n or 0)))

    signed = func.sum(JournalLine.debit_minor - JournalLine.credit_minor)
    for entry_date, code, kind, amount in (
        await session.execute(
            select(JournalEntry.entry_date, Account.code, Account.type, signed)
            .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
            .join(Account, Account.id == JournalLine.account_id)
            .where(case((Account.code == books.CASH, True), else_=Account.type.in_(("income", "expense"))))
            .group_by(JournalEntry.entry_date, Account.code, Account.type)
        )
    ).all():
        value = int(amount or 0)
        if code == books.CASH:
            h.cash.append((entry_date, value))
        elif kind == "income":
            h.income.append((entry_date, -value))  # credit-normal
        else:
            h.expenses.append((entry_date, value))
    return h
