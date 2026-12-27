"""How the Sales screens read a record: names beside the ids, and which card waits for a yes. Each helper takes one
page of rows and looks the rest up in one query per table, so a list never asks once per row. Reads only."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.gtm import sales
from projectx.modules.gtm.crm.deals import deal_view
from projectx.spine.decisions.models import Decision
from projectx.spine.twin.models import Contact, Deal, Pipeline


def person_view(c: Contact) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "name": c.name,
        "company": c.company,
        "job_title": c.job_title,
        "email": c.email,
        "display": c.company or c.name or c.email or next((f"@{h}" for h in (c.handles or {}).values() if h), None),
        "stage": c.stage,
        "source": c.source,
        "last_activity_at": c.last_activity_at.isoformat() if c.last_activity_at else None,
        "created_at": c.created_at.isoformat(),
    }


async def people(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, dict[str, Any]]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = (await session.execute(select(Contact).where(Contact.id.in_(wanted), Contact.erased_at.is_(None)))).scalars()
    return {c.id: person_view(c) for c in rows}


async def waiting(session: AsyncSession, decision_ids: Iterable[uuid.UUID | None]) -> set[uuid.UUID]:
    """Of these cards, the ones that still wait for a yes."""
    wanted = {i for i in decision_ids if i is not None}
    if not wanted:
        return set()
    return set(
        (
            await session.execute(select(Decision.id).where(Decision.id.in_(wanted), Decision.status == "pending"))
        ).scalars()
    )


async def deal_rows(session: AsyncSession, deals: list[Deal], *, issues: bool = True) -> list[dict[str, Any]]:
    who = await people(session, [d.contact_id for d in deals])
    boards = {p.id: p for p in (await session.execute(select(Pipeline))).scalars()}
    found: dict[uuid.UUID, list[dict[str, str]]] = {}
    if issues and deals:
        for i in (
            await session.execute(
                select(sales.HygieneIssue)
                .where(sales.HygieneIssue.status == "open", sales.HygieneIssue.deal_id.in_([d.id for d in deals]))
                .order_by(sales.HygieneIssue.kind)
            )
        ).scalars():
            found.setdefault(i.deal_id, []).append({"kind": i.kind, "detail": i.detail})
    out = []
    for d in deals:
        board = boards.get(d.pipeline_id)
        stage = next((s for s in (board.stages if board else []) if s["key"] == d.stage_key), None)
        person = who.get(d.contact_id) if d.contact_id else None
        row = deal_view(d) | {
            "pipeline_name": board.name if board else None,
            "stage_label": (stage or {}).get("label") or d.stage_key,
            "customer_name": person["display"] if person else None,
            "lost_at": d.lost_at.isoformat() if d.lost_at else None,
        }
        if issues:
            row["issues"] = found.get(d.id, []) if d.status == "open" else []
        out.append(row)
    return out


async def proposal_rows(session: AsyncSession, rows: list[sales.SalesProposal]) -> list[dict[str, Any]]:
    """A proposal is as far as its quote is: draft, sent, accepted, declined, expired or withdrawn."""
    from projectx.modules.finance import lookups
    from projectx.modules.finance.selling import SEND_QUOTE, Quote

    if not rows:
        return []
    quote_ids = [p.quote_id for p in rows]
    quotes = {q.id: q for q in (await session.execute(select(Quote).where(Quote.id.in_(quote_ids)))).scalars()}
    deals = {
        d.id: d for d in (await session.execute(select(Deal).where(Deal.id.in_({p.deal_id for p in rows})))).scalars()
    }
    who = await people(session, [d.contact_id for d in deals.values()])
    cards = await lookups.waiting_cards(session, "quote", quote_ids, SEND_QUOTE.key)
    out = []
    for p in rows:
        q, d = quotes.get(p.quote_id), deals.get(p.deal_id)
        person = who.get(d.contact_id) if d and d.contact_id else None
        out.append(
            {
                "id": str(p.id),
                "deal_id": str(p.deal_id),
                "deal_title": d.title if d else None,
                "deal_status": d.status if d else None,
                "customer_name": person["display"] if person else None,
                "customer_email": person["email"] if person else None,
                "quote_id": str(p.quote_id),
                "quote_number": q.number if q else None,
                "status": q.status if q else "withdrawn",
                "total_minor": q.total_minor if q else None,
                "currency": q.currency if q else None,
                "valid_until": q.valid_until.isoformat() if q else None,
                "decline_reason": q.decline_reason if q else None,
                "decision_id": str(cards[p.quote_id]) if p.quote_id in cards else None,
                "discount_bp": p.discount_bp,
                "sections": p.sections,
                "created_at": p.created_at.isoformat(),
            }
        )
    return out


async def outreach_rows(session: AsyncSession, rows: list[sales.Outreach]) -> list[dict[str, Any]]:
    open_cards = await waiting(session, [o.decision_id for o in rows])
    return [
        {
            "id": str(o.id),
            "contact_id": str(o.contact_id),
            "subject": o.subject,
            "body": o.body,
            "status": o.status,
            # Only a card that still waits: a turned-down one is not "waiting for your yes".
            "decision_id": str(o.decision_id) if o.decision_id in open_cards else None,
            "sent_at": o.sent_at.isoformat() if o.sent_at else None,
            "created_at": o.created_at.isoformat(),
        }
        for o in rows
    ]


def note_view(n: sales.MeetingNote) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "event_id": str(n.event_id) if n.event_id else None,
        "deal_id": str(n.deal_id) if n.deal_id else None,
        "contact_id": str(n.contact_id) if n.contact_id else None,
        "text": n.text,
        "actions": n.actions,
        "created_at": n.created_at.isoformat(),
    }


async def partner_row(session: AsyncSession, p: sales.Partner, currency: str) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "name": p.name,
        "kind": p.kind,
        "email": p.email,
        "code": p.code,
        "status": p.status,
        "commission_bp": p.commission_bp,
        "currency": currency,
        **await sales.partner_stats(session, p),
    }


async def meeting_notes_count(session: AsyncSession, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not event_ids:
        return {}
    rows = await session.execute(
        select(sales.MeetingNote.event_id, func.count())
        .where(sales.MeetingNote.event_id.in_(event_ids))
        .group_by(sales.MeetingNote.event_id)
    )
    return {eid: int(n) for eid, n in rows.all() if eid is not None}
