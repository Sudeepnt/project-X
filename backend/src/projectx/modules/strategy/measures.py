"""The numbers a target can be set on, with their names in plain words.

Every department reports its numbers as it likes (`Module.numbers`); this is the one list that says what each is
called, what it is counted in and which way is better. A number is named by its path, "ops.delivery.on_time_rate".
A department that is not in the list yet still shows up: its plain numbers are offered under a name made from their
key, so a new department needs no change here to have targets (it is only named better once it is listed).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

UNITS = ("count", "money", "share", "score", "months")  # money is in the smallest unit; a share is 0 to 1


@dataclass(frozen=True)
class Measure:
    label: str
    unit: str = "count"
    direction: str = "up"  # which way is better: the usual direction of a target on it


KNOWN: dict[str, Measure] = {
    "finance.revenue_mtd_minor": Measure("Income this month", "money"),
    "finance.net_mtd_minor": Measure("Profit this month", "money"),
    "finance.cash_minor": Measure("Cash in the bank", "money"),
    "finance.runway_months": Measure("Months of cash left", "months"),
    "finance.receivables_overdue_minor": Measure("Overdue from customers", "money", "down"),
    "gtm.revenue.value_minor": Measure("Collected in the last 30 days", "money"),
    "gtm.customers": Measure("Paying customers"),
    "gtm.new_customers_30d": Measure("New customers in the last 30 days"),
    "gtm.new_leads_30d": Measure("New leads in the last 30 days"),
    "gtm.new_subscribers_30d": Measure("New subscribers in the last 30 days"),
    "gtm.churn.rate": Measure("Customers lost in the last 30 days", "share", "down"),
    "ops.open_tickets": Measure("Customer questions still open", "count", "down"),
    "ops.tickets_past_sla": Measure("Replies that are late", "count", "down"),
    "ops.csat": Measure("How happy customers are, 1 to 5", "score"),
    "ops.active_projects": Measure("Jobs under way"),
    "ops.overdue_tasks": Measure("Job steps past their date", "count", "down"),
    "ops.delivery.on_time_rate": Measure("Jobs finished on time", "share"),
    "ops.delivery.rework_rate": Measure("Work that had to be redone", "share", "down"),
    "ops.success.red": Measure("Customers at risk of leaving", "count", "down"),
    "people.headcount": Measure("People on the team"),
    "people.monthly_payroll_minor": Measure("Pay bill for a month", "money", "down"),
    "legal.active_contracts": Measure("Contracts in force"),
    "legal.unsigned_contracts": Measure("Contracts not yet signed", "count", "down"),
    "legal.contracts_ending_60d": Measure("Contracts ending within 60 days", "count", "down"),
    "legal.open_access_tasks": Measure("Account changes waiting", "count", "down"),
    "legal.software_monthly_minor": Measure("Software bill for a month", "money", "down"),
    "product.open_items": Measure("Requests still open", "count", "down"),
    "product.open_bugs": Measure("Faults still open", "count", "down"),
    "product.site_visitors_7d": Measure("Website visitors in the last 7 days"),
    "product.site_enquiries_7d": Measure("Website enquiries in the last 7 days"),
    "compliance.compliance.missed": Measure("Filing dates missed", "count", "down"),
    "compliance.compliance.on_time_rate": Measure("Filings done on time", "share"),
}
_LISTED = {k.split(".")[0] for k in KNOWN}


def value(numbers: dict[str, dict[str, Any]], metric: str) -> float | None:
    """Follow the path into what the departments report; None when it is not there or not a number."""
    at: Any = numbers
    for part in metric.split("."):
        if not isinstance(at, dict):
            return None
        at = at.get(part)
    return float(at) if isinstance(at, int | float) and not isinstance(at, bool) else None


def describe(metric: str) -> Measure:
    if metric in KNOWN:
        return KNOWN[metric]
    key = metric.rsplit(".", 1)[-1]
    unit = "money" if key.endswith("_minor") else "share" if key.endswith("_rate") else "count"
    return Measure(key.removesuffix("_minor").replace("_", " ").capitalize(), unit)


def catalogue(numbers: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Every number a target can be set on, with where it stands now (None: not reported at the moment)."""
    keys = [k for k in KNOWN if k.split(".")[0] in numbers]
    keys += [
        f"{module}.{key}"
        for module, reported in numbers.items()
        if module not in _LISTED
        for key in reported
        if value(numbers, f"{module}.{key}") is not None
    ]
    out = []
    for metric in keys:
        m = describe(metric)
        out.append(
            {
                "metric": metric,
                "module": metric.split(".")[0],
                "label": m.label,
                "unit": m.unit,
                "direction": m.direction,
                "value": value(numbers, metric),
            }
        )
    return out


def reported(numbers: dict[str, dict[str, Any]], metric: str) -> bool:
    return (metric in KNOWN and metric.split(".", maxsplit=1)[0] in numbers) or value(numbers, metric) is not None
