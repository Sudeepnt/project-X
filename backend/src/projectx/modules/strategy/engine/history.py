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


@dataclass(frozen=True)
class Lead:
    key: int  # opaque, only links a lead to its deals
    arrived: date
    source: str | None = None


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
    cash: list[tuple[date, int]] = field(default_factory=list)  # signed daily movements in the cash account
    income: list[tuple[date, int]] = field(default_factory=list)  # daily revenue booked
    expenses: list[tuple[date, int]] = field(default_factory=list)  # daily costs booked
