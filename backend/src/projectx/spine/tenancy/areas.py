"""Letting someone into part of a business: an accountant to the money, a recruiter to hiring.

A membership may name some departments (``areas``). Empty means all of them, as before. The role still counts: an
admin limited to hiring runs hiring and nothing else. This file is the one place that says which department an address
belongs to; ``api/deps.py`` asks it on every request. An address nobody listed is closed to a person with limits, so a
new feature is shut until someone decides (a test lists what is undecided).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Final

# What the founder can pick, in plain words.
AREAS: Final[dict[str, str]] = {
    "gtm": "Marketing and sales",
    "finance": "Money and books",
    "ops": "Work and support",
    "people": "Hiring and staff",
    "legal": "Contracts and rules",
    "product": "Website and product",
    "strategy": "Plans and simulations",
    "network": "The village",
    "calendar": "Calendar",
    "admin": "Office",
}

# The first part of an address after /b/<business>/ -> its department.
OF_ADDRESS: Final[dict[str, str]] = {
    "gtm": "gtm",
    "finance": "finance",
    "ops": "ops",
    "success": "ops",
    "people": "people",
    "legal": "legal",
    "compliance": "legal",
    "product": "product",
    "strategy": "strategy",
    "network": "network",
    "calendar": "calendar",
    "admin": "admin",
}

# Open to every member: answers here hold only what the person may see (the routes filter), or nothing private.
SHARED: Final[frozenset[str]] = frozenset(
    {"", "ask-us", "cockpit", "decisions", "floor", "map", "notifications", "reminders", "sdk", "toolbox"}
)

# For people who see the whole business.
WHOLE: Final[frozenset[str]] = frozenset(
    {
        "activation", "apps", "assistant", "autonomy", "billing", "brain", "browser", "ceo", "context", "coordinator",
        "desk", "executives", "export", "founder-channels", "founder-minutes", "help", "incidents",
        "incidents-settings", "integrations", "learning", "ledger", "loops", "mail", "mailboxes", "marketplace",
        "members", "money-style", "onboarding", "packs", "playbooks", "policy", "practice", "public-dashboard",
        "public-profile", "region", "sdk-keys", "sops", "traces", "twin", "usage", "wallet", "ways",
    }
)  # fmt: skip


def clean(areas: Iterable[str] | None) -> list[str] | None:
    """What to store: known names once each, or None for the whole business."""
    if areas is None:
        return None
    wanted = set(areas)
    unknown = wanted - set(AREAS)
    if unknown:
        raise ValueError(f"Unknown area: {', '.join(sorted(unknown))}")
    if not wanted:
        return None
    return [a for a in AREAS if a in wanted]


def may_open(areas: list[str] | None, address: str) -> bool:
    """`address` is the part after /b/<business>/."""
    if not areas:
        return True
    first = address.strip("/").split("/", 1)[0]
    return first in SHARED or OF_ADDRESS.get(first) in areas


def of_action(action_type: str) -> str | None:
    """The department an action (and so a decision about it) belongs to."""
    from projectx.spine.policy.actions import get_action

    action = get_action(action_type)
    module = action.module if action else action_type.split(".", 1)[0]
    return OF_ADDRESS.get(module, module if module in AREAS else None)


def about_pay(action_type: str) -> bool:
    from projectx.spine.policy.actions import get_action

    action = get_action(action_type)
    return action is not None and action.pay


def may_decide(areas: list[str] | None, action_type: str, role: str) -> bool:
    """Whether this person sees and may answer a decision: their departments, and what people are paid only for the
    owner and admins."""
    from projectx.spine.tenancy.service import role_at_least

    if about_pay(action_type) and not role_at_least(role, "admin"):
        return False
    return not areas or of_action(action_type) in areas


def pay_actions() -> list[str]:
    from projectx.spine.policy.actions import all_actions

    return [a.key for a in all_actions() if a.pay]


def action_types(areas: list[str]) -> list[str]:
    from projectx.spine.policy.actions import all_actions

    return [a.key for a in all_actions() if of_action(a.key) in areas]


def of_notice(kind: str) -> str | None:
    return OF_ADDRESS.get(kind.split(".", 1)[0])


# What people are paid is for the owner and admins, wherever it would show up (a number on the home, a person's record).
PAY = frozenset({"monthly_payroll_minor", "monthly_salary_minor", "salary_minor", "rate_minor"})


def without_pay(values: dict[str, Any], role: str) -> dict[str, Any]:
    from projectx.spine.tenancy.service import role_at_least

    return values if role_at_least(role, "admin") else {k: v for k, v in values.items() if k not in PAY}
