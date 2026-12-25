"""What the screens need beside a record: who the customer is, which card is waiting for a yes, the next page.

The list answers carry an id for the customer; a screen should not have to load the whole contact list to show a
name, nor every waiting card to say "waiting for your yes". These look both up for one page of rows in one query each.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.modules.finance.models import Invoice
from projectx.spine.decisions.models import Decision
from projectx.spine.twin.models import Contact


def display_name(c: Contact | None) -> str | None:
    """How a customer is named in a list: the company, else the person, else the email."""
    if c is None or c.erased_at is not None:
        return None
    return c.company or c.name or c.email


async def customer_names(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = (await session.execute(select(Contact).where(Contact.id.in_(wanted)))).scalars()
    return {c.id: name for c in rows if (name := display_name(c))}


async def known_customer(session: AsyncSession, contact_id: uuid.UUID | None) -> Contact | None:
    """The customer a new record names. An id that isn't one of this business's customers is refused in plain words
    (it used to slip through and fail later, when the invoice was drafted)."""
    if contact_id is None:
        return None
    contact = await session.get(Contact, contact_id)
    if contact is None or contact.erased_at is not None:
        raise ValidationFailed("That customer isn't in your contacts any more. Pick one from the list.")
    return contact


async def waiting_cards(
    session: AsyncSession, subject_type: str, ids: Iterable[uuid.UUID], action_type: str | None = None
) -> dict[uuid.UUID, uuid.UUID]:
    """The card that waits for a yes on each of these records (the newest when there are several)."""
    wanted = list(set(ids))
    if not wanted:
        return {}
    stmt = (
        select(Decision.subject_id, Decision.id)
        .where(Decision.subject_type == subject_type, Decision.subject_id.in_(wanted), Decision.status == "pending")
        .order_by(Decision.created_at)
    )
    if action_type:
        stmt = stmt.where(Decision.action_type == action_type)
    return {sid: did for sid, did in (await session.execute(stmt)).all() if sid is not None}


async def invoice_numbers(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, Invoice]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {i.id: i for i in (await session.execute(select(Invoice).where(Invoice.id.in_(wanted)))).scalars()}


async def page(
    session: AsyncSession,
    stmt: Any,
    model: Any,
    cursor: str | None,
    limit: int | None,
    *,
    default: int = 50,
    by: str = "created_at",
) -> tuple[list[Any], str | None]:
    """One page of `model`, newest first by the column named, and the cursor for the next (None at the end)."""
    n = clamp_limit(limit if limit is not None else default)
    col = getattr(model, by)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where((col < ts) | ((col == ts) & (model.id < last_id)))
    rows = list((await session.execute(stmt.order_by(col.desc(), model.id.desc()).limit(n + 1))).scalars())
    more = encode_cursor(getattr(rows[n - 1], by), rows[n - 1].id) if len(rows) > n else None
    return rows[:n], more


async def credited(session: AsyncSession, invoice_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, int]:
    """How much of each invoice was settled by credit notes (the rest of `paid_minor` is money received)."""
    from projectx.modules.finance.selling import CreditNote

    wanted = list(set(invoice_ids))
    if not wanted:
        return {}
    rows = await session.execute(
        select(CreditNote.invoice_id, func.coalesce(func.sum(CreditNote.credited_minor), 0))
        .where(CreditNote.invoice_id.in_(wanted), CreditNote.status == "issued")
        .group_by(CreditNote.invoice_id)
    )
    return {iid: int(total) for iid, total in rows.all()}
