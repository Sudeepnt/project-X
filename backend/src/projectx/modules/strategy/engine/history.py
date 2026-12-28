"""A business's history as plain records: dates, amounts and kinds, nothing that names a person.

The engine never reads the database while it does maths. `read_history` copies what it needs, once, inside the
business's own tenant session (row-level security keeps every business sealed), and everything after that is
plain code over these records. Each record carries the date it became true, so the history can be "rewound":
looking at it as of an earlier day only sees what was known on that day (the backtest relies on this).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

RETAINER_KINDS = ("retainer", "subscription")  # money that repeats every month; every other deal type is one-time


FUNNEL_STAGES = ("subscriber", "lead")  # the stages a marketing goal counts (GTM's new_subscribers and new_leads)


@dataclass(frozen=True)
class Lead:
    """A new contact (any stage): what the engine calls a lead."""

    key: int  # opaque, only links a lead to its deals
    arrived: date
    source: str | None = None
    reached: tuple[tuple[str, date], ...] = ()  # (stage, the day the contact first got there or beyond)
    campaign: str | None = None  # the campaign of its first touch (an opaque key), when it came through one
    channel: str | None = None  # the platform of its first touch (instagram, linkedin, newsletter...)

    def reached_on(self, stage: str) -> date | None:
        return next((d for s, d in self.reached if s == stage), None)


@dataclass(frozen=True)
class DealRec:
    created: date
    kind: str  # one_time | retainer
    value_minor: int  # one-time: the deal; retainer: the monthly fee
    closed: date | None = None
    won: bool | None = None  # None while open
    lead_key: int | None = None
    lead_arrived: date | None = None
    lost_reason: str | None = None
    expected: date | None = None  # the day the person selling it expects an answer


@dataclass(frozen=True)
class InvoiceRec:
    issued: date
    total_minor: int
    due: date | None = None
    paid_on: date | None = None


@dataclass(frozen=True)
class RetainerRec:
    started: date
    monthly_minor: int
    ended: date | None = None


@dataclass(frozen=True)
class ProjectRec:
    due: date
    done: date | None = None


@dataclass(frozen=True)
class SoldWork:
    """Work already sold and billed later: a milestone of a project, or an invoice written and not sent."""

    known: date  # when it went on record (a project's start, an invoice's day)
    due: date  # the day it is planned to be billed
    amount_minor: int
    billed: date | None = None  # the day it was
    milestone: bool = True


@dataclass(frozen=True)
class BillRec:
    known: date
    due: date
    amount_minor: int
    paid_on: date | None = None


@dataclass(frozen=True)
class PersonRec:
    """Someone on the payroll: dates and what they are paid, never who."""

    known: date
    start: date
    monthly_minor: int
    end: date | None = None


@dataclass(frozen=True)
class ContractRec:
    known: date
    ends: date
    value_minor: int
    renews: bool = False


@dataclass(frozen=True)
class TicketRec:
    opened: datetime
    first_response: datetime | None = None


@dataclass(frozen=True)
class EmailRec:
    sent: date
    clicked: date | None = None


@dataclass(frozen=True)
class AdDay:
    day: date
    spend_minor: int
    leads: int


@dataclass(frozen=True)
class CampaignRec:
    key: str
    name: str
    status: str
    playbook: str


@dataclass(frozen=True)
class CampaignAdDay:
    """One day of ad spend and ad-reported leads for one campaign (all its ad campaigns together)."""

    campaign: str
    day: date
    spend_minor: int
    leads: int


@dataclass
class History:
    currency: str
    started_on: date  # when the business joined
    leads: list[Lead] = field(default_factory=list)
    deals: list[DealRec] = field(default_factory=list)
    invoices: list[InvoiceRec] = field(default_factory=list)
    retainers: list[RetainerRec] = field(default_factory=list)
    projects: list[ProjectRec] = field(default_factory=list)
    tickets: list[TicketRec] = field(default_factory=list)
    meetings: list[date] = field(default_factory=list)  # meetings on the calendar that weren't cancelled
    emails: list[EmailRec] = field(default_factory=list)
    ads: list[AdDay] = field(default_factory=list)
    campaigns: dict[str, CampaignRec] = field(default_factory=dict)
    campaign_ads: list[CampaignAdDay] = field(default_factory=list)
    cash: list[tuple[date, int]] = field(default_factory=list)  # signed daily movements in the cash account
    income: list[tuple[date, int]] = field(default_factory=list)  # daily revenue booked
    expenses: list[tuple[date, int]] = field(default_factory=list)  # daily costs booked
    owing: list[tuple[date, int]] = field(default_factory=list)  # signed daily changes in what the business owes
    bills: list[BillRec] = field(default_factory=list)  # when what is owed falls due
    sold: list[SoldWork] = field(default_factory=list)
    people: list[PersonRec] = field(default_factory=list)
    payroll: list[date] = field(default_factory=list)  # the days pay was booked: is pay part of the measured costs?
    contracts: list[ContractRec] = field(default_factory=list)  # signed customer contracts with an end date
    prices_per_year: float | None = None  # how fast prices rise where the business is (0.05 = 5% a year), from outside
    prices_note: str = ""  # where that figure comes from, in plain words
    rates: dict[str, float] = field(default_factory=dict)  # other currency -> its worth in this one, from outside
    money_notes: list[str] = field(default_factory=list)  # what was turned into this currency, and what was left out
