"""What the simulation reads from each department, and how fresh it is.

A forecast is only as good as what it is made from, so the person can see it: for every department what is on record,
how much of it, when the last of it came in, and whether it moves the numbers or is only watched. A record that
should come in every week and hasn't for a long time is called old, a connection that stopped is called broken, and a
department with nothing on record says what to add.

Every department in `spine/tenancy/areas.py` has an entry here; a test fails for one that hasn't. A new department
(or a new table worth reading) is one `register(...)`, from its own module if it likes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import today_in, zone
from projectx.spine.tenancy.areas import AREAS
from projectx.spine.tenancy.models import Business

Use = Literal["counted", "watched"]


@dataclass(frozen=True)
class Fact:
    what: str  # plain words: "Deals"
    use: Use  # counted: moves the forecast · watched: measured beside it, or used elsewhere in the simulation
    how: str  # one line: what the simulation does with it
    read: Callable[[], Select[Any]]  # one row: how many, and when the last one came
    good_for_days: int = 0  # with nothing newer than this it is called old; 0: it doesn't age
    add: str = ""  # what to do when there is nothing


@dataclass(frozen=True)
class Feed:
    """A connection that brings records in by itself."""

    what: str
    read: Callable[[], Select[Any]]  # rows of (name, last time it brought something, is it broken)


@dataclass(frozen=True)
class Known:
    area: str
    facts: tuple[Fact, ...]
    feeds: tuple[Feed, ...] = ()


_KNOWN: dict[str, list[Known]] = {}


def register(k: Known) -> Known:
    if k.area not in AREAS:
        raise ValueError(f"no department {k.area!r}")
    _KNOWN.setdefault(k.area, []).append(k)
    return k


def areas_known() -> set[str]:
    return set(_KNOWN)


def _day(value: Any, tz: Any) -> date | None:
    if isinstance(value, datetime):
        return value.astimezone(tz).date()
    return value if isinstance(value, date) else None


async def read(session: AsyncSession, business: Business) -> list[dict[str, Any]]:
    """Every department, in the order people know them."""
    today, tz = today_in(business.timezone), zone(business.timezone)
    out = []
    for area, title in AREAS.items():
        facts: list[dict[str, Any]] = []
        feeds: list[dict[str, Any]] = []
        for k in _KNOWN.get(area, []):
            for f in k.facts:
                n, last = (await session.execute(f.read())).one()
                day = min(d, today) if (d := _day(last, tz)) else None
                old = bool(f.good_for_days and day and (today - day).days > f.good_for_days)
                facts.append(
                    {
                        "what": f.what,
                        "use": f.use,
                        "how": f.how,
                        "count": int(n or 0),
                        "latest": day.isoformat() if day else None,
                        "state": "none" if not n else "old" if old else "current",
                        "add": f.add if not n or old else "",
                    }
                )
            for feed in k.feeds:
                for name, last, broken in (await session.execute(feed.read())).all():
                    day = _day(last, tz)
                    feeds.append(
                        {
                            "what": feed.what,
                            "name": str(name or "")[:120],
                            "latest": day.isoformat() if day else None,
                            "state": "broken" if broken else "current",
                        }
                    )
        counted = [f for f in facts if f["use"] == "counted"] or facts
        latest = max((f["latest"] for f in facts if f["latest"]), default=None)
        state = (
            "broken"
            if any(f["state"] == "broken" for f in feeds)
            else "none"
            if all(f["state"] == "none" for f in facts)
            else "current"
            if any(f["state"] == "current" for f in counted)
            else "old"
            if any(f["state"] == "old" for f in counted)
            else "current"
        )
        out.append({"area": area, "title": title, "state": state, "latest": latest, "facts": facts, "feeds": feeds})
    return out


# ---------------------------------------------------------------- the departments


def _count(model: Any, moment: Any, *where: Any) -> Select[Any]:
    return select(func.count(), func.max(moment)).select_from(model).where(*where)


def _fill() -> None:
    from projectx.modules.finance.bank import BankAccount, BankTransaction
    from projectx.modules.finance.models import Bill, Invoice, JournalEntry
    from projectx.modules.finance.payments import CustomerSubscription
    from projectx.modules.gtm.models import Message
    from projectx.modules.gtm.models.ads import AdCampaign, AdMetricDaily
    from projectx.modules.gtm.models.strategy import Campaign, Goal
    from projectx.modules.legal.admin import PurchaseRequest, Trip
    from projectx.modules.legal.models import Asset, Contract
    from projectx.modules.network.models import Partner
    from projectx.modules.ops.models import Project, Task, Ticket
    from projectx.modules.people.hiring import Opening
    from projectx.modules.people.models import Employee, PayrollRun
    from projectx.modules.product.models import Offer, SiteCount
    from projectx.modules.strategy.models import Outside
    from projectx.modules.strategy.steering import PriceTest
    from projectx.spine.calendar.models import CalendarConnection, CalendarEvent
    from projectx.spine.mailbox.models import Mailbox
    from projectx.spine.twin.models import Contact, Deal

    register(
        Known(
            "gtm",
            (
                Fact(
                    "New contacts",
                    "counted",
                    "How many come in a week, and which campaign brought them",
                    lambda: _count(Contact, Contact.created_at),
                    30,
                    "Connect a form or a channel, or add your contacts",
                ),
                Fact(
                    "Deals",
                    "counted",
                    "How often you win, how much a deal is, and what is open now",
                    lambda: _count(Deal, Deal.updated_at),
                    45,
                    "Add your deals and mark them won or lost",
                ),
                Fact(
                    "Campaigns",
                    "counted",
                    "What each one brings, and what stopping it would do",
                    lambda: _count(Campaign, Campaign.updated_at),
                    0,
                    "Start a campaign",
                ),
                Fact(
                    "Ad spend",
                    "counted",
                    "What a new contact costs",
                    lambda: _count(AdMetricDaily, AdMetricDaily.day),
                    14,
                    "Connect your ad account",
                ),
                Fact(
                    "Emails sent",
                    "watched",
                    "How often people open the link in them",
                    lambda: _count(Message, Message.sent_at, Message.channel == "email", Message.sent_at.is_not(None)),
                ),
            ),
            (
                Feed(
                    "Ads",
                    lambda: (
                        select(AdCampaign.name, AdCampaign.last_synced_at, AdCampaign.status == "error")
                        .where(AdCampaign.external_id.is_not(None))
                        .order_by(AdCampaign.last_synced_at.desc())
                        .limit(5)
                    ),
                ),
                Feed(
                    "Mailbox",
                    lambda: select(
                        func.split_part(Mailbox.address, "@", 2), Mailbox.last_synced_at, Mailbox.status == "error"
                    ),
                ),
            ),
        )
    )
    register(
        Known(
            "finance",
            (
                Fact(
                    "Invoices",
                    "counted",
                    "How soon customers pay, and what is written and not sent yet",
                    lambda: _count(Invoice, Invoice.updated_at, Invoice.status != "void"),
                    45,
                    "Send an invoice, or import the ones you have",
                ),
                Fact(
                    "Books",
                    "counted",
                    "Costs a month, cash in the bank, and what you still owe",
                    lambda: _count(JournalEntry, JournalEntry.entry_date),
                    35,
                    "Record your costs and your bank balance",
                ),
                Fact(
                    "Bills to pay",
                    "counted",
                    "They leave the bank when they fall due",
                    lambda: _count(Bill, Bill.updated_at, Bill.status != "void"),
                    0,
                    "Add the bills you get",
                ),
                Fact(
                    "Customers who pay every month",
                    "counted",
                    "What they bring in, and how many cancel",
                    lambda: _count(CustomerSubscription, CustomerSubscription.updated_at),
                ),
                Fact(
                    "Bank lines",
                    "watched",
                    "They reach the books once they are matched",
                    lambda: _count(BankTransaction, BankTransaction.posted_on),
                    14,
                    "Connect your bank",
                ),
            ),
            (
                Feed(
                    "Bank", lambda: select(BankAccount.name, BankAccount.last_synced_at, BankAccount.status == "error")
                ),
            ),
        )
    )
    register(
        Known(
            "ops",
            (
                Fact(
                    "Work sold, billed in parts",
                    "counted",
                    "It is billed when each part is done",
                    lambda: _count(Task, Task.updated_at, Task.billable_minor > 0),
                ),
                Fact(
                    "Projects",
                    "watched",
                    "How many are finished on time",
                    lambda: _count(Project, Project.updated_at),
                    45,
                    "Add the work you are doing",
                ),
                Fact(
                    "Support questions",
                    "watched",
                    "How fast the first answer goes out",
                    lambda: _count(Ticket, Ticket.created_at),
                ),
            ),
        )
    )
    register(
        Known(
            "people",
            (
                Fact(
                    "People and their pay",
                    "counted",
                    "Who joins and who leaves changes your costs from that month",
                    lambda: _count(Employee, Employee.updated_at, Employee.monthly_salary_minor > 0),
                    0,
                    "Add your people and what they are paid",
                ),
                Fact(
                    "Pay runs",
                    "counted",
                    "Whether pay is part of the costs already",
                    lambda: _count(PayrollRun, PayrollRun.created_at, PayrollRun.status != "draft"),
                    40,
                    "Run your payroll here",
                ),
                Fact(
                    "Jobs you are hiring for",
                    "watched",
                    "Counted once someone is hired; ask a what-if before",
                    lambda: _count(Opening, Opening.updated_at, Opening.status == "open"),
                ),
            ),
        )
    )
    register(
        Known(
            "legal",
            (
                Fact(
                    "Customer contracts",
                    "counted",
                    "The ones that end in the time you ask about are named",
                    lambda: _count(Contract, Contract.updated_at, Contract.kind == "customer"),
                    0,
                    "Add your signed customer contracts",
                ),
            ),
        )
    )
    register(
        Known(
            "product",
            (
                Fact(
                    "What you sell and its price",
                    "watched",
                    "Which news outside matters to you, and what to charge",
                    lambda: _count(Offer, Offer.updated_at, Offer.active),
                    0,
                    "Add what you sell to your website",
                ),
                Fact(
                    "Visits to your website",
                    "watched",
                    "Shown beside the forecast; a visit counts once it is a contact",
                    lambda: _count(SiteCount, SiteCount.day),
                    14,
                    "Publish your website",
                ),
            ),
        )
    )
    register(
        Known(
            "strategy",
            (
                Fact(
                    "Your goal",
                    "counted",
                    "Every answer is set beside it",
                    lambda: _count(Goal, Goal.updated_at, Goal.status == "active"),
                    0,
                    "Set a goal",
                ),
                Fact(
                    "Price tests",
                    "watched",
                    "What a different price really did",
                    lambda: _count(PriceTest, PriceTest.updated_at),
                ),
                Fact(
                    "News outside about your work",
                    "watched",
                    "What it could cost you, and what to charge instead",
                    lambda: _count(Outside, Outside.told_at, Outside.told_at.is_not(None)),
                ),
            ),
        )
    )
    register(
        Known(
            "network",
            (
                Fact(
                    "Partners who send you work",
                    "watched",
                    "Their customers count as new contacts",
                    lambda: _count(Partner, Partner.last_contact_at, Partner.status == "active"),
                ),
            ),
        )
    )
    register(
        Known(
            "calendar",
            (
                Fact(
                    "Meetings",
                    "watched",
                    "How many you hold a week",
                    lambda: _count(CalendarEvent, CalendarEvent.starts_at, CalendarEvent.kind == "meeting"),
                    30,
                    "Connect your calendar",
                ),
            ),
            (
                Feed(
                    "Calendar",
                    lambda: select(
                        CalendarConnection.provider,
                        CalendarConnection.last_synced_at,
                        CalendarConnection.status == "error",
                    ),
                ),
            ),
        )
    )
    register(
        Known(
            "admin",
            (
                Fact(
                    "Things to buy",
                    "watched",
                    "Counted once the bill is in",
                    lambda: _count(PurchaseRequest, PurchaseRequest.updated_at),
                ),
                Fact(
                    "Tools and subscriptions",
                    "watched",
                    "Their cost is in your books once the bill is in",
                    lambda: _count(Asset, Asset.updated_at, Asset.status == "active"),
                ),
                Fact("Trips", "watched", "Counted once the money is spent", lambda: _count(Trip, Trip.updated_at)),
            ),
        )
    )


_fill()
