"""Which rows of a table one person may see: the same answer for the Twin's own pages and for a program that reads the
business as objects (`spine/ontology`).

The database already keeps businesses apart wherever a row belongs to one business (`db/rls.py`). What is left is
what it can't know: a row that three businesses share, a card that says what somebody is paid.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, true

from projectx.spine.tenancy import areas as departments
from projectx.spine.tenancy.service import role_at_least

# Rows that belong to no single business: the columns that name the businesses each one is about.
SHARED = {"village_referrals": ("referrer_business_id", "to_business_id", "introduced_business_id")}


def allowed(
    table_name: str, row: Any, business_id: uuid.UUID, role: str, areas: Collection[str] = ()
) -> ColumnElement[bool]:
    """A condition for the database. `row` is the model, or the model under another name in a larger question."""
    if table_name in SHARED:
        held: list[ColumnElement[bool]] = [or_(*(getattr(row, c) == business_id for c in SHARED[table_name]))]
    else:
        held = [row.business_id == business_id]  # a table with neither fails here, before anything is read
    admin = role_at_least(role, "admin")
    if table_name == "decisions":  # as on the Decisions page (spine/api.py `own_decisions`)
        if areas:
            held.append(row.action_type.in_(departments.action_types(list(areas))))
        if not admin:
            held.append(row.action_type.not_in(departments.pay_actions()))
    if table_name == "strategy_objectives" and not admin:  # a target on what the team is paid
        number = func.regexp_replace(row.metric, r"^.*\.", "")
        held.append(number.not_in(sorted(departments.PAY)))
    return and_(true(), *held)
