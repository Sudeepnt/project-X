"""Starter compliance calendars per country (blueprint §6 tax and compliance, §14 stage 6 country packs).

Rules are data, not code. Each gives the general due date; real dates move (holidays, extensions, a company's own
year end), so every item is a task a person or a professional on the desk confirms. Businesses add their own rules
for anything local (state filings, sector licences). Country packs from partners add or replace these.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta


@dataclass(frozen=True)
class Rule:
    key: str
    title: str
    authority: str
    module: str  # tax | payroll | legal | admin
    kind: str  # filing | payment | year_end | registration
    monthly_day: int | None = None  # due on this day of the month after each month
    quarterly_offset_days: int | None = None  # due this many days after each calendar quarter ends
    yearly: tuple[tuple[int, int], ...] = field(default=())  # fixed (month, day) dates each year
    handshake: str | None = None  # the desk professional who can do it: tax | payroll | legal | accounting


STARTER_NOTE = "A starter calendar from the general rules; confirm dates with a professional for your company."

CALENDARS: dict[str, tuple[Rule, ...]] = {
    "IN": (
        Rule("IN.gstr1", "GSTR-1 (outward supplies)", "GSTN", "tax", "filing", monthly_day=11, handshake="tax"),
        Rule(
            "IN.gstr3b",
            "GSTR-3B (summary return and GST payment)",
            "GSTN",
            "tax",
            "filing",
            monthly_day=20,
            handshake="tax",
        ),
        Rule(
            "IN.tds_pay",
            "TDS deposit for last month",
            "Income Tax Department",
            "tax",
            "payment",
            monthly_day=7,
            handshake="tax",
        ),
        Rule(
            "IN.tds_return",
            "TDS quarterly returns (24Q/26Q)",
            "Income Tax Department",
            "tax",
            "filing",
            yearly=((7, 31), (10, 31), (1, 31), (5, 31)),
            handshake="tax",
        ),
        Rule(
            "IN.pf_esi",
            "PF and ESI contributions",
            "EPFO / ESIC",
            "payroll",
            "payment",
            monthly_day=15,
            handshake="payroll",
        ),
        Rule(
            "IN.form16",
            "Form 16 to employees",
            "Income Tax Department",
            "payroll",
            "year_end",
            yearly=((6, 15),),
            handshake="payroll",
        ),
        Rule(
            "IN.itr_company",
            "Company income tax return",
            "Income Tax Department",
            "tax",
            "filing",
            yearly=((10, 31),),
            handshake="tax",
        ),
        Rule(
            "IN.aoc4",
            "AOC-4 financial statements to the ROC",
            "MCA",
            "legal",
            "filing",
            yearly=((10, 30),),
            handshake="legal",
        ),
        Rule(
            "IN.mgt7", "MGT-7 annual return to the ROC", "MCA", "legal", "filing", yearly=((11, 29),), handshake="legal"
        ),
    ),
    "GB": (
        Rule("GB.vat", "VAT return and payment", "HMRC", "tax", "filing", quarterly_offset_days=37, handshake="tax"),
        Rule(
            "GB.paye",
            "PAYE and National Insurance payment",
            "HMRC",
            "payroll",
            "payment",
            monthly_day=22,
            handshake="payroll",
        ),
        Rule("GB.p60", "P60s to employees", "HMRC", "payroll", "year_end", yearly=((5, 31),), handshake="payroll"),
        Rule(
            "GB.confirmation",
            "Confirmation statement",
            "Companies House",
            "legal",
            "filing",
            yearly=((12, 31),),
            handshake="legal",
        ),
        Rule(
            "GB.accounts",
            "Annual accounts to Companies House",
            "Companies House",
            "legal",
            "filing",
            yearly=((9, 30),),
            handshake="accounting",
        ),
        Rule(
            "GB.ct600", "Corporation tax return (CT600)", "HMRC", "tax", "filing", yearly=((12, 31),), handshake="tax"
        ),
    ),
    "US": (
        Rule(
            "US.941",
            "Form 941 (quarterly payroll taxes)",
            "IRS",
            "payroll",
            "filing",
            yearly=((4, 30), (7, 31), (10, 31), (1, 31)),
            handshake="payroll",
        ),
        Rule(
            "US.estimated",
            "Estimated income tax payment",
            "IRS",
            "tax",
            "payment",
            yearly=((4, 15), (6, 15), (9, 15), (1, 15)),
            handshake="tax",
        ),
        Rule(
            "US.w2_1099",
            "W-2 and 1099-NEC forms",
            "IRS / SSA",
            "payroll",
            "year_end",
            yearly=((1, 31),),
            handshake="payroll",
        ),
        Rule(
            "US.1120",
            "Corporate income tax return (Form 1120)",
            "IRS",
            "tax",
            "filing",
            yearly=((4, 15),),
            handshake="tax",
        ),
    ),
}


def _month_after(d: date) -> date:
    return (d.replace(day=1) + timedelta(days=32)).replace(day=1)


def occurrences(rule: Rule, start: date, end: date) -> list[tuple[str, date]]:
    """(period label, due date) for every due date from start to end, inclusive."""
    out: list[tuple[str, date]] = []
    if rule.monthly_day:
        month = (start.replace(day=1) - timedelta(days=1)).replace(day=1)
        while month <= end:
            nxt = _month_after(month)
            due = nxt.replace(day=min(rule.monthly_day, 28))
            if start <= due <= end:
                out.append((month.strftime("%Y-%m"), due))
            month = nxt
    if rule.quarterly_offset_days is not None:
        for year in range(start.year - 1, end.year + 1):
            for q, (m, d) in enumerate(((3, 31), (6, 30), (9, 30), (12, 31)), start=1):
                due = date(year, m, d) + timedelta(days=rule.quarterly_offset_days)
                if start <= due <= end:
                    out.append((f"{year}-Q{q}", due))
    for year in range(start.year, end.year + 1):
        for m, d in rule.yearly:
            due = date(year, m, d)
            if start <= due <= end:
                out.append((due.isoformat(), due))
    return sorted(out, key=lambda x: x[1])
