"""Finding things in the twin: how many there are of each kind, one kind as a list, and the words for it all.

`object_view` shows one object whole when its id is known; a person starts from "our customers" or "the invoice for
Oakline", so this module lists. Read-only, one page at a time, and nothing here opens what the department's own screen
keeps for admins (pay, reviews, candidates, investors).
"""

from __future__ import annotations

import uuid
from functools import cache
from typing import Any

from sqlalchemy import Select, String, Text, Uuid, func, literal, or_, select, union_all
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Forbidden, NotFound
from projectx.kernel.pagination import decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.spine.brain.words import NAMES
from projectx.spine.tenancy.areas import without_pay
from projectx.spine.twin import objects, rows
from projectx.spine.twin.object_view import LABELS, label, plain

MONEY = ("total_minor", "amount_minor", "value_minor", "monthly_salary_minor")
ALSO_SEARCHED = ("email", "company", "counterparty")

# Events and actions whose own description is written for the people who build this.
PLAIN = {
    "gtm.consent.changed": "Someone agreed to hear from you, or took it back",
    "gtm.contact.created": "Someone new got in touch",
    "gtm.contact.erased": "A person's details were erased",
    "gtm.contact.stage_changed": "A person moved on: a lead, a customer, or no longer one",
    "gtm.message.sent": "A message was sent to a person",
    "marketplace.pack.changed": "A skill from the marketplace was added, removed or prepared some work",
    "network.handshake.revoked": "A link with another business was ended",
    "spine.action.blocked": "Your rules stopped something the AI wanted to do",
    "spine.action.proposed": "The AI prepared something, and your rules decided whether it had to ask",
    "spine.browser.ran": "The AI did something on a website, in a browser",
    "spine.credential.changed": "A password or key was stored, changed or removed",
    "spine.incident.closed": "A mistake was closed, with its cause and what was fixed",
    "spine.incident.opened": "A mistake was written down",
    "spine.mail.bounced": "A person's email address doesn't exist",
    "spine.mandate.revoked": "A signed permission for the AI was withdrawn",
    "spine.mandate.signed": "A signed permission for the AI was given",
    "spine.playbook.changed": "Lessons were proposed, put to use or taken back",
    "spine.policy.updated": "Someone changed the limits and rules for the AI",
    "spine.shadow.marked": "Work from a trial was marked right or wrong",
    "spine.sop.changed": "How one kind of work is done was changed",
    "strategy.simulation.asked": "A what-if question was asked",
    "gtm.send_outreach": "Write to someone for the first time",
    "gtm.update_playbook": "Put lessons to use",
    "network.a2a.reply": "Reply to another business's assistant",
    "network.a2a.send": "Write to another business's assistant",
    "ops.reply_ticket": "Answer a customer's question",
}


@cache
def words() -> dict[str, dict[str, str]]:
    """The plain name of every kind of thing, event, skill, action and department: what a screen says instead of a
    key. The same for every business."""
    from projectx.spine.ledger.events import all_event_types
    from projectx.spine.packs.registry import PACKS
    from projectx.spine.policy.actions import all_actions

    return {
        "kinds": {t.kind: t.title for t in objects.TYPES},
        "events": {e.key: PLAIN.get(e.key, e.description) for e in all_event_types()},
        "skills": {key: pack.title for key, pack in PACKS.items()},
        "skill_departments": {key: pack.module for key, pack in PACKS.items()},
        "actions": {a.key: PLAIN.get(a.key, a.title) for a in all_actions()},
        "departments": dict(NAMES),
    }


async def kinds(session: AsyncSession, business_id: uuid.UUID, role: str) -> list[dict[str, Any]]:
    """Every kind of thing the business has, with how many there are now. One question to the database."""
    counts = [
        _of_kind(
            select(literal(t.kind).label("kind"), func.count().label("n")).select_from(objects.model(path)), t
        ).where(rows.allowed(objects.table(path).name, objects.model(path), business_id, role))
        for t in objects.TYPES
        for path in t.models
        if objects.may_see(objects.table(path).name, role)
    ]
    held: dict[str, int] = {}
    for kind, n in (await session.execute(union_all(*counts))).tuples():
        held[kind] = held.get(kind, 0) + int(n)
    return [
        {
            "kind": t.kind,
            "title": t.title,
            "department": t.department,
            "what": t.what,
            "on_cash_loop": t.on_cash_loop,
            "count": held[t.kind],
        }
        for t in objects.TYPES
        if t.kind in held
    ]


def _pointing(path: str, kind: str) -> list[Any]:
    """The columns of this table that link to an object of that kind."""
    target = objects.kind_of(kind)
    if target is None:
        raise NotFound(f"There is no kind of thing called “{kind}”")
    tables = {objects.table(p).name for p in target.models}
    columns = objects.table(path).columns
    return [columns[link.column] for link in objects.links() if link.model == path and link.to_table in tables]


def _matches(path: str, q: str) -> Any:
    columns = objects.table(path).columns
    texts = [
        columns[name]
        for name in (*LABELS, *ALSO_SEARCHED)
        if name in columns and isinstance(columns[name].type, String | Text | CITEXT)
    ]
    return or_(*(c.icontains(q, autoescape=True) for c in texts)) if texts else None


def _item(t: objects.ObjectType, path: str, row: Any, role: str) -> dict[str, Any]:
    columns = objects.table(path).columns
    amounts = without_pay({m: getattr(row, m) for m in MONEY if m in columns}, role)
    money = next((m for m, amount in amounts.items() if amount is not None), None)
    status = next((s for s in ("status", "stage") if s in columns), None)
    return {
        "id": str(getattr(row, objects.key_columns(path)[0].name)),
        "kind": t.kind,
        "name": label(t, row),
        "status": plain(getattr(row, status)) if status else None,
        "amount_minor": getattr(row, money) if money else None,
        "currency": getattr(row, "currency", None) if money else None,
        "company": getattr(row, "company", None) if t.kind in ("client", "person") else None,
        "stage": getattr(row, "stage", None) if t.kind in ("client", "person") else None,
        "at": plain(getattr(row, "created_at", None)),
    }


async def listing(
    session: AsyncSession,
    business_id: uuid.UUID,
    kind: str,
    *,
    q: str | None,
    cursor: str | None,
    limit: int,
    role: str,
    of: tuple[str, uuid.UUID] | None = None,
) -> dict[str, Any]:
    """One kind of thing, newest first; with `of` only those that point at that one object (a customer's invoices).
    Ids are made in time order, so they are the order and the cursor; the few kinds without one (a rule is named by
    its skill) are short and come whole, on the first page."""
    t = objects.kind_of(kind)
    if t is None:
        raise NotFound(f"There is no kind of thing called “{kind}”")
    paths = [p for p in t.models if objects.may_see(objects.table(p).name, role)]
    if not paths:
        raise Forbidden("Only the owner or an admin can see this.")
    after: uuid.UUID | None = decode_cursor(cursor)[1] if cursor else None
    whole: list[tuple[str, Any]] = []
    paged: list[tuple[str, Any]] = []
    for path in paths:
        model, key = objects.model(path), objects.key_columns(path)[0]
        stmt = _of_kind(select(model), t).where(rows.allowed(objects.table(path).name, model, business_id, role))
        if of is not None:
            columns = _pointing(path, of[0])
            if not columns:
                continue
            stmt = stmt.where(or_(*(c == of[1] for c in columns)))
        if q and q.strip():
            found = _matches(path, q.strip())
            if found is None:
                continue
            stmt = stmt.where(found)
        if not isinstance(key.type, Uuid):
            if after is None:
                whole += [(path, r) for r in (await session.execute(stmt.order_by(key))).scalars()]
            continue
        if after is not None:
            stmt = stmt.where(key < after)
        page = (await session.execute(stmt.order_by(key.desc()).limit(limit + 1))).scalars()
        paged += [(path, r) for r in page]
    paged.sort(key=lambda x: x[1].id.int, reverse=True)
    more, paged = len(paged) > limit, paged[:limit]
    return {
        "kind": t.kind,
        "title": t.title,
        "what": t.what,
        "items": [_item(t, path, row, role) for path, row in (*whole, *paged)],
        "next_cursor": encode_cursor(utcnow(), paged[-1][1].id) if more else None,
    }


def _of_kind(stmt: Select[Any], t: objects.ObjectType) -> Select[Any]:
    """A client and a person are the same row. A client is one the money side of the map points at: they have a deal,
    an invoice, a contract, a job or a payment. A subscriber or a lead nobody has offered anything to is a person."""
    if t.kind != "client":
        return stmt
    from projectx.modules.finance.models import Invoice
    from projectx.modules.legal.models import Contract
    from projectx.modules.ops.models import Project
    from projectx.spine.twin.models import Contact, Deal, Payment

    linked = [
        select(m.id).where(m.contact_id == Contact.id).correlate(Contact).exists()
        for m in (Deal, Invoice, Contract, Project, Payment)
    ]
    return stmt.where(or_(Contact.stage.in_(("customer", "active", "expansion", "advocate")), *linked))
