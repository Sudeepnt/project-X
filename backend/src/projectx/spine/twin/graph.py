"""The business twin as one connected picture (blueprint §6: "turn the record into customers, deals, invoices, people,
contracts and deadlines, plus a model of how they affect each other").

Every department keeps its own tables. This module is the layer that joins them, read-only and from records:

- `ontology()`: what kinds of thing the business is made of, how they are linked (the column that links them), and
  how they affect each other: each effect names the driver of the simulation it moves, so the map of causes and the
  engine that forecasts them are one model, not two.
- `customer_story()`: everything the business knows about one customer, across departments: deals, payments, invoices,
  subscriptions, tickets, projects, contracts and their obligations, meetings, recent touches, and the few numbers that
  matter (received, invoiced, still owed, what is open, what is due next).
- `deadlines()`: every date the business is held to, from every department, in one list, earliest first, with what is
  already overdue at the top.

Nothing here writes. Personal details appear only in these API answers, never in the ledger.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound
from projectx.kernel.time import today_in, zone
from projectx.spine.tenancy.models import Business

# ---------------------------------------------------------------- what the business is made of

ENTITIES: dict[str, dict[str, str]] = {
    "contact": {"department": "gtm", "table": "contacts", "what": "A person the business knows, at a funnel stage."},
    "deal": {"department": "gtm", "table": "deals", "what": "A sale in progress, won or lost."},
    "payment": {"department": "gtm", "table": "payments", "what": "Money received through a payment provider."},
    "invoice": {"department": "finance", "table": "fin_invoices", "what": "Money a customer owes."},
    "bill": {"department": "finance", "table": "fin_bills", "what": "Money the business owes."},
    "subscription": {
        "department": "finance",
        "table": "fin_subscriptions",
        "what": "A customer who pays every period.",
    },
    "tax_filing": {"department": "finance", "table": "fin_tax_filings", "what": "A tax return that falls due."},
    "ticket": {"department": "ops", "table": "ops_tickets", "what": "A customer asking for help."},
    "project": {"department": "ops", "table": "ops_projects", "what": "Work being delivered for a customer."},
    "contract": {"department": "legal", "table": "legal_contracts", "what": "An agreement, with dates and notice."},
    "obligation": {
        "department": "legal",
        "table": "legal_obligations",
        "what": "Something a contract makes someone do.",
    },
    "employee": {"department": "people", "table": "people_employees", "what": "A person on the team."},
    "compliance_item": {
        "department": "compliance",
        "table": "compliance_items",
        "what": "A filing, payment or renewal.",
    },
    "licence": {"department": "compliance", "table": "compliance_licences", "what": "A licence with a renewal date."},
    "event": {"department": "calendar", "table": "calendar_events", "what": "A meeting on the calendar."},
    "reminder": {"department": "calendar", "table": "reminders", "what": "A thing to remember by a date."},
}

# (from, to, the column that joins them): the arrows of the map.
RELATIONS: tuple[tuple[str, str, str], ...] = (
    ("deal", "contact", "deals.contact_id"),
    ("payment", "contact", "payments.contact_id"),
    ("payment", "deal", "payments.deal_id"),
    ("invoice", "contact", "fin_invoices.contact_id"),
    ("invoice", "deal", "fin_invoices.deal_id"),
    ("subscription", "contact", "fin_subscriptions.contact_id"),
    ("ticket", "contact", "ops_tickets.contact_id"),
    ("project", "deal", "ops_projects.deal_id"),
    ("project", "contact", "ops_projects.contact_id"),
    ("contract", "contact", "legal_contracts.contact_id"),
    ("contract", "deal", "legal_contracts.deal_id"),
    ("contract", "employee", "legal_contracts.employee_id"),
    ("obligation", "contract", "legal_obligations.contract_id"),
    ("event", "contact", "calendar_events.contact_id"),
)

# How things affect each other. `driver` is the simulation driver the effect moves (engine/montecarlo LEVERS or a
# supporting driver), so a cause here can be tried as a what-if there. `moves` is revenue, profit or churn.
EFFECTS: tuple[dict[str, str], ...] = (
    {"cause": "A lead arrives", "effect": "A deal may open", "driver": "qualify_rate", "moves": "revenue"},
    {
        "cause": "A deal is won",
        "effect": "A customer, a project and an invoice follow",
        "driver": "win_rate",
        "moves": "revenue",
    },
    {
        "cause": "A deal is lost",
        "effect": "The loss reason sharpens pricing and positioning",
        "driver": "win_rate",
        "moves": "revenue",
    },
    {
        "cause": "A one-time deal closes",
        "effect": "Revenue is booked once",
        "driver": "one_time_deal_size",
        "moves": "revenue",
    },
    {
        "cause": "A retainer starts",
        "effect": "Revenue repeats every month until it cancels",
        "driver": "retainer_monthly_fee",
        "moves": "revenue",
    },
    {
        "cause": "A retainer cancels",
        "effect": "Monthly recurring revenue falls",
        "driver": "retainer_churn_monthly",
        "moves": "churn",
    },
    {
        "cause": "A support ticket waits too long",
        "effect": "The customer is more likely to leave",
        "driver": "retainer_churn_monthly",
        "moves": "churn",
    },
    {
        "cause": "A project runs late",
        "effect": "Payment milestones slip and renewal gets harder",
        "driver": "days_to_get_paid",
        "moves": "churn",
    },
    {
        "cause": "An invoice goes unpaid past its due date",
        "effect": "Cash arrives later than planned",
        "driver": "paid_on_time_rate",
        "moves": "profit",
    },
    {"cause": "Customers pay later", "effect": "Cash runway shortens", "driver": "days_to_get_paid", "moves": "profit"},
    {
        "cause": "A person is hired",
        "effect": "Monthly costs rise before their work pays back",
        "driver": "monthly_costs",
        "moves": "profit",
    },
    {
        "cause": "Ad spend goes up",
        "effect": "More leads at the cost per lead",
        "driver": "leads_per_week",
        "moves": "revenue",
    },
    {
        "cause": "A contract nears its end date",
        "effect": "Renew, renegotiate or lose the revenue",
        "driver": "retainer_churn_monthly",
        "moves": "churn",
    },
    {"cause": "A filing is missed", "effect": "A penalty lands in costs", "driver": "monthly_costs", "moves": "profit"},
)


def ontology() -> dict[str, Any]:
    """`objects` is the full map (`twin.objects`): every kind, its properties, links, actions and packs; the cash loop
    is one path through it. `entities` and `relations` are the earlier short map, kept for what reads it."""
    from projectx.spine.twin.cash_loop import PATH
    from projectx.spine.twin.objects import types_view

    return {
        "cash_loop": list(PATH),
        "objects": types_view(),
        "entities": [{"kind": k, **v} for k, v in ENTITIES.items()],
        "relations": [{"from": a, "to": b, "via": via} for a, b, via in RELATIONS],
        "effects": list(EFFECTS),
    }


# ---------------------------------------------------------------- one customer, every department


def _day(moment: datetime | None, tz: Any) -> str | None:
    return moment.astimezone(tz).date().isoformat() if moment else None


async def customer_story(session: AsyncSession, business: Business, contact_id: uuid.UUID) -> dict[str, Any]:
    from projectx.modules.finance.models import Invoice
    from projectx.modules.finance.payments import CustomerSubscription
    from projectx.modules.legal.models import Contract, Obligation
    from projectx.modules.ops.models import Project, Ticket
    from projectx.spine.calendar.models import CalendarEvent
    from projectx.spine.twin.models import Contact, Deal, Payment, Touch

    contact = await session.get(Contact, contact_id)
    if contact is None:
        raise NotFound("Customer not found")
    tz, today = zone(business.timezone), today_in(business.timezone)

    deals = (
        (await session.execute(select(Deal).where(Deal.contact_id == contact_id).order_by(Deal.created_at.desc())))
        .scalars()
        .all()
    )
    payments = (
        (
            await session.execute(
                select(Payment).where(Payment.contact_id == contact_id).order_by(Payment.paid_at.desc())
            )
        )
        .scalars()
        .all()
    )
    invoices = (
        (
            await session.execute(
                select(Invoice).where(Invoice.contact_id == contact_id).order_by(Invoice.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    subs = (
        (await session.execute(select(CustomerSubscription).where(CustomerSubscription.contact_id == contact_id)))
        .scalars()
        .all()
    )
    tickets = (
        (
            await session.execute(
                select(Ticket).where(Ticket.contact_id == contact_id).order_by(Ticket.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    projects = (
        (
            await session.execute(
                select(Project).where(or_(Project.contact_id == contact_id, Project.deal_id.in_([d.id for d in deals])))
            )
        )
        .scalars()
        .all()
    )
    contracts = (
        (
            await session.execute(
                select(Contract).where(
                    or_(Contract.contact_id == contact_id, Contract.deal_id.in_([d.id for d in deals]))
                )
            )
        )
        .scalars()
        .all()
    )
    obligations = (
        (
            await session.execute(
                select(Obligation)
                .where(Obligation.contract_id.in_([c.id for c in contracts]))
                .order_by(Obligation.due_date)
            )
        )
        .scalars()
        .all()
        if contracts
        else []
    )
    meetings = (
        (
            await session.execute(
                select(CalendarEvent)
                .where(CalendarEvent.contact_id == contact_id, CalendarEvent.status == "scheduled")
                .order_by(CalendarEvent.starts_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    touches = (
        (
            await session.execute(
                select(Touch).where(Touch.contact_id == contact_id).order_by(Touch.occurred_at.desc()).limit(10)
            )
        )
        .scalars()
        .all()
    )

    owing = [i for i in invoices if i.status in ("sent", "partially_paid", "overdue")]
    upcoming = sorted(
        [
            *[(i.due_date, f"Invoice {i.number} due") for i in owing if i.due_date],
            *[(p.due_on, f"Project '{p.name}' due") for p in projects if p.status == "active" and p.due_on],
            *[(c.end_date, f"Contract '{c.title}' ends") for c in contracts if c.status == "active" and c.end_date],
            *[(o.due_date, o.text[:80]) for o in obligations if o.due_date >= today],
        ],
        key=lambda x: x[0],
    )
    next_due = next(((d, t) for d, t in upcoming if d >= today), None)
    return {
        "contact": {
            "id": str(contact.id),
            "name": contact.name,
            "email": contact.email,
            "company": contact.company,
            "stage": contact.stage,
            "status": contact.status,
            "source": contact.source,
        },
        "summary": {
            "currency": business.currency,
            "received_minor": int(sum(p.amount_minor for p in payments if p.status == "succeeded")),
            "invoiced_minor": int(sum(i.total_minor for i in invoices if i.status not in ("draft", "void"))),
            "still_owed_minor": int(sum(i.total_minor - i.paid_minor for i in owing)),
            "overdue_invoices": sum(1 for i in owing if i.due_date and i.due_date < today),
            "open_tickets": sum(1 for t in tickets if t.status != "solved"),
            "active_projects": sum(1 for p in projects if p.status == "active"),
            "active_contracts": sum(1 for c in contracts if c.status == "active"),
            "active_subscriptions": sum(1 for s in subs if s.status == "active"),
            "next_date": None if next_due is None else {"date": next_due[0].isoformat(), "what": next_due[1]},
        },
        "deals": [
            {
                "id": str(d.id),
                "title": d.title,
                "status": d.status,
                "stage": d.stage_key,
                "value_minor": d.value_minor,
                "type": d.deal_type,
            }
            for d in deals
        ],
        "payments": [
            {
                "id": str(p.id),
                "amount_minor": p.amount_minor,
                "kind": p.kind,
                "status": p.status,
                "paid_on": _day(p.paid_at, tz),
            }
            for p in payments
        ],
        "invoices": [
            {
                "id": str(i.id),
                "number": i.number,
                "status": i.status,
                "total_minor": i.total_minor,
                "paid_minor": i.paid_minor,
                "due": i.due_date.isoformat() if i.due_date else None,
            }
            for i in invoices
        ],
        "subscriptions": [
            {"id": str(s.id), "status": s.status, "renews": _day(s.current_period_end, tz)} for s in subs
        ],
        "tickets": [
            {
                "id": str(t.id),
                "subject": t.subject,
                "status": t.status,
                "kind": t.kind,
                "opened": _day(t.created_at, tz),
                "csat": t.csat,
            }
            for t in tickets
        ],
        "projects": [
            {"id": str(p.id), "name": p.name, "status": p.status, "due": p.due_on.isoformat() if p.due_on else None}
            for p in projects
        ],
        "contracts": [
            {
                "id": str(c.id),
                "title": c.title,
                "status": c.status,
                "ends": c.end_date.isoformat() if c.end_date else None,
                "auto_renews": c.auto_renews,
            }
            for c in contracts
        ],
        "obligations": [
            {"id": str(o.id), "kind": o.kind, "text": o.text, "due": o.due_date.isoformat()} for o in obligations
        ],
        "meetings": [{"id": str(m.id), "title": m.title, "starts": _day(m.starts_at, tz)} for m in meetings],
        "recent_touches": [{"kind": t.kind, "channel": t.channel, "on": _day(t.occurred_at, tz)} for t in touches],
    }


# ---------------------------------------------------------------- every date the business is held to


def _row(
    due: date, today: date, kind: str, module: str, title: str, ref: tuple[str, Any], **extra: Any
) -> dict[str, Any]:
    return {
        "date": due.isoformat(),
        "days_left": (due - today).days,
        "overdue": due < today,
        "kind": kind,
        "department": module,
        "title": title,
        "entity": {"kind": ref[0], "id": str(ref[1])},
        **extra,
    }


async def deadlines(session: AsyncSession, business: Business, days: int = 30, limit: int = 200) -> dict[str, Any]:
    from projectx.modules.compliance.service import ComplianceItem, Licence
    from projectx.modules.finance.models import Bill, Invoice, TaxFiling
    from projectx.modules.legal.models import Contract, Obligation
    from projectx.modules.ops.models import Project
    from projectx.spine.calendar.models import CalendarEvent, Reminder

    tz, today = zone(business.timezone), today_in(business.timezone)
    end = today + timedelta(days=days)
    start_of_today = datetime.combine(today, datetime.min.time(), tzinfo=tz).astimezone(UTC)
    end_dt = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=tz).astimezone(UTC)
    out: list[dict[str, Any]] = []

    # Money still open is listed even when its date has passed: overdue is the point. Nothing closed is listed.
    for i in (
        await session.execute(
            select(Invoice).where(Invoice.status.in_(("sent", "partially_paid", "overdue")), Invoice.due_date <= end)
        )
    ).scalars():
        assert i.due_date is not None
        out.append(
            _row(
                i.due_date,
                today,
                "invoice_due",
                "finance",
                f"Invoice {i.number} is due",
                ("invoice", i.id),
                amount_minor=i.total_minor - i.paid_minor,
            )
        )
    for b in (
        await session.execute(select(Bill).where(Bill.status.in_(("open", "approved")), Bill.due_date <= end))
    ).scalars():
        out.append(
            _row(
                b.due_date,
                today,
                "bill_due",
                "finance",
                f"Bill from {b.supplier} is due",
                ("bill", b.id),
                amount_minor=b.amount_minor,
            )
        )
    for f in (
        await session.execute(select(TaxFiling).where(TaxFiling.status == "ready", TaxFiling.due_date <= end))
    ).scalars():
        out.append(
            _row(
                f.due_date,
                today,
                "tax_filing",
                "finance",
                f"{f.tax_name} return is due",
                ("tax_filing", f.id),
                amount_minor=f.output_tax_minor,
            )
        )
    for c in (
        await session.execute(
            select(ComplianceItem).where(ComplianceItem.status.in_(("upcoming", "due")), ComplianceItem.due_date <= end)
        )
    ).scalars():
        out.append(_row(c.due_date, today, "compliance", "compliance", c.title, ("compliance_item", c.id)))
    for lic in (
        await session.execute(select(Licence).where(Licence.status == "active", Licence.expires_on <= end))
    ).scalars():
        out.append(
            _row(lic.expires_on, today, "licence_expires", "compliance", f"{lic.name} expires", ("licence", lic.id))
        )
    for k in (
        await session.execute(
            select(Contract).where(
                Contract.status == "active",
                Contract.end_date.is_not(None),
                Contract.end_date <= end + timedelta(days=90),
            )
        )
    ).scalars():
        assert k.end_date is not None
        notice_by = k.end_date - timedelta(days=k.notice_days) if k.auto_renews else None
        if notice_by is not None and notice_by <= end:
            out.append(
                _row(
                    notice_by,
                    today,
                    "contract_notice",
                    "legal",
                    f"Last day to give notice on '{k.title}'",
                    ("contract", k.id),
                )
            )
        if k.end_date <= end:
            out.append(
                _row(k.end_date, today, "contract_ends", "legal", f"Contract '{k.title}' ends", ("contract", k.id))
            )
    for o in (
        await session.execute(select(Obligation).where(Obligation.due_date >= today, Obligation.due_date <= end))
    ).scalars():
        out.append(_row(o.due_date, today, "obligation", "legal", o.text[:120], ("obligation", o.id)))
    for p in (
        await session.execute(
            select(Project).where(Project.status == "active", Project.due_on.is_not(None), Project.due_on <= end)
        )
    ).scalars():
        assert p.due_on is not None
        out.append(_row(p.due_on, today, "project_due", "ops", f"Project '{p.name}' is due", ("project", p.id)))
    for r in (
        await session.execute(select(Reminder).where(Reminder.status == "active", Reminder.due_at <= end_dt))
    ).scalars():
        out.append(
            _row(
                r.due_at.astimezone(tz).date(),
                today,
                "reminder",
                "calendar",
                r.title,
                ("reminder", r.id),
                importance=r.importance,
            )
        )
    for m in (
        await session.execute(
            select(CalendarEvent).where(
                CalendarEvent.status == "scheduled",
                CalendarEvent.starts_at >= start_of_today,
                CalendarEvent.starts_at < end_dt,
            )
        )
    ).scalars():
        out.append(_row(m.starts_at.astimezone(tz).date(), today, "meeting", "calendar", m.title, ("event", m.id)))

    out.sort(key=lambda r: (r["date"], r["kind"], r["title"]))
    overdue = [r for r in out if r["overdue"]]
    return {
        "as_of": today.isoformat(),
        "window_days": days,
        "overdue": len(overdue),
        "total": len(out),
        "items": out[:limit],
        "note": "Overdue money, filings and projects stay on the list until they are closed.",
    }


async def counts(session: AsyncSession) -> dict[str, int]:
    """How many of each kind of thing the twin holds: a quick check that the picture is filled in."""
    from sqlalchemy import text

    out: dict[str, int] = {}
    for kind, meta in ENTITIES.items():
        n = await session.scalar(select(func.count()).select_from(text(meta["table"])))
        out[kind] = int(n or 0)
    return out
