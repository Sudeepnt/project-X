"""What the Sales screens read back and the few small acts they need: every deal, proposal, lead and meeting with
names beside the ids; one deal or one person with everything around it; the price list and the sales settings on
their own (so saving one line can't wipe the rest); and saying that a partner sent someone.

Lists are cut with a cursor. Nothing here writes to a customer, and a price that exists is never changed here: that
goes through ``strategy.change_price`` and its card.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import AdminDep, BusinessContext, BusinessDep, EditorDep
from projectx.kernel.errors import Conflict, NotFound
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import today_in, utcnow
from projectx.modules.gtm import sales
from projectx.modules.gtm import sales_views as views
from projectx.modules.gtm.crm.deals import pipeline_view
from projectx.spine.bench.review import with_us
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact, Deal, Pipeline

router = APIRouter(prefix="/api/v1/b/{business_id}/gtm/sales", tags=["gtm: sales"])

LEAD_STAGES = ("lead", "mql", "sql", "opportunity")
CARDS = ("gtm.send_outreach", "finance.send_quote", "strategy.change_price")
CHANGE_PRICE = "strategy.change_price"


async def _page(
    session: AsyncSession, stmt: Any, model: Any, cursor: str | None, limit: int | None, *, oldest_first: Any = None
) -> tuple[list[Any], str | None]:
    """One page, newest first (or earliest first by the column given), and where the next one starts."""
    n = clamp_limit(limit)
    col = oldest_first if oldest_first is not None else model.created_at
    if cursor:
        ts, last = decode_cursor(cursor)
        after = col > ts if oldest_first is not None else col < ts
        same = model.id > last if oldest_first is not None else model.id < last
        stmt = stmt.where(or_(after, (col == ts) & same))
    order = (col, model.id) if oldest_first is not None else (col.desc(), model.id.desc())
    rows = list((await session.execute(stmt.order_by(*order).limit(n + 1))).scalars())
    more = encode_cursor(getattr(rows[n - 1], col.key), rows[n - 1].id) if len(rows) > n else None
    return rows[:n], more


# ---------------------------------------------------------------- which record is this


@router.get("/lookup/{record_id}")
async def lookup(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """A link carries only an id: say what it is, so the screen can open the right thing."""
    from projectx.spine.calendar.models import CalendarEvent

    s = ctx.session
    if await s.get(Deal, record_id) is not None:
        return {"kind": "deal", "id": str(record_id)}
    if await s.get(Contact, record_id) is not None:
        return {"kind": "contact", "id": str(record_id)}
    event = await s.get(CalendarEvent, record_id)
    if event is not None and event.contact_id is not None:
        return {"kind": "meeting", "id": str(record_id)}
    prop = await s.get(sales.SalesProposal, record_id)
    if prop is not None:
        return {"kind": "deal", "id": str(prop.deal_id)}
    for model in (sales.Outreach, sales.LeadResearch):
        row: Any = await s.get(model, record_id)
        if row is not None:
            return {"kind": "contact", "id": str(row.contact_id)}
    note = await s.get(sales.MeetingNote, record_id)
    if note is not None and (note.deal_id or note.contact_id):
        return {"kind": "deal" if note.deal_id else "contact", "id": str(note.deal_id or note.contact_id)}
    prep = await s.get(sales.MeetingPrep, record_id)
    if prep is not None:
        return {"kind": "meeting", "id": str(prep.event_id)}
    raise NotFound("Nothing here has that address")


# ---------------------------------------------------------------- where things stand


@router.get("/overview")
async def overview(ctx: BusinessDep) -> dict[str, Any]:
    """The figures at the top, and the open deals by stage. Money is added up per currency, never across."""
    s = ctx.session
    boards = list(
        (await s.execute(select(Pipeline).order_by(Pipeline.is_default.desc(), Pipeline.created_at))).scalars()
    )
    sums = (
        await s.execute(
            select(Deal.pipeline_id, Deal.stage_key, Deal.currency, func.count(), func.sum(Deal.value_minor))
            .where(Deal.status == "open")
            .group_by(Deal.pipeline_id, Deal.stage_key, Deal.currency)
        )
    ).all()
    totals: dict[str, int] = {}
    for _, _, cur, _, value in sums:
        totals[cur] = totals.get(cur, 0) + int(value or 0)
    own = ctx.business.currency
    stages = [
        {
            "pipeline": b.name,
            "pipeline_id": str(b.id),
            "key": st["key"],
            "stage": st.get("label") or st["key"],
            "probability": float(st.get("probability") or 0),
            "currency": cur,
            "count": int(n),
            "value_minor": int(value or 0),
        }
        for b in boards
        for st in b.stages
        for pid, key, cur, n, value in sums
        if pid == b.id and key == st["key"]
    ]
    today = today_in(ctx.business.timezone)
    month_end = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    closing = await s.scalar(
        select(func.count())
        .select_from(Deal)
        .where(Deal.status == "open", Deal.expected_close >= today, Deal.expected_close < month_end)
    )
    slipping = await s.scalar(
        select(func.count(func.distinct(sales.HygieneIssue.deal_id)))
        .join(Deal, Deal.id == sales.HygieneIssue.deal_id)
        .where(sales.HygieneIssue.status == "open", Deal.status == "open")
    )
    cards = await s.scalar(
        select(func.count())
        .select_from(Decision)
        .where(Decision.status == "pending", Decision.action_type.in_(CARDS), ~with_us())
    )
    card = await sales.scorecard(s)
    return {
        "currency": own,
        "timezone": ctx.business.timezone,
        "today": today.isoformat(),
        "role": ctx.role,
        "boards": len(boards),
        "open_deals": sum(int(n) for *_, n, _ in sums),
        "open_value": [{"currency": c, "value_minor": v} for c, v in sorted(totals.items(), key=lambda x: x[0] != own)],
        "stages": stages,
        "closing_this_month": int(closing or 0),
        "need_a_look": int(slipping or 0),
        "waiting_for_yes": int(cards or 0),
        "win_rate": card["win_rate"],
        "closed": card["closed"],
        "window_days": card["window_days"],
    }


# ---------------------------------------------------------------- deals


@router.get("/deals")
async def deals(
    ctx: BusinessDep,
    status: str | None = None,
    q: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    stmt = select(Deal)
    if status:
        stmt = stmt.where(Deal.status.in_(status.split(",")))
    if q and q.strip():
        like = f"%{q.strip()}%"
        who = select(Contact.id).where(
            or_(Contact.name.ilike(like), Contact.company.ilike(like), Contact.email.ilike(like))
        )
        stmt = stmt.where(or_(Deal.title.ilike(like), Deal.contact_id.in_(who)))
    rows, more = await _page(ctx.session, stmt, Deal, cursor, limit)
    return {"items": await views.deal_rows(ctx.session, rows), "next_cursor": more}


async def _made(session: AsyncSession, deal: Deal) -> list[dict[str, Any]]:
    """What came of the deal elsewhere: its agreement, its job with the first meeting, its invoices."""
    from projectx.modules.finance.models import Invoice
    from projectx.modules.legal.models import Contract
    from projectx.modules.ops.models import Project
    from projectx.spine.calendar.models import CalendarEvent

    out = []
    for c in (await session.execute(select(Contract).where(Contract.deal_id == deal.id).limit(5))).scalars():
        out.append({"kind": "contract", "id": str(c.id), "name": c.title})
    for p in (await session.execute(select(Project).where(Project.deal_id == deal.id).limit(5))).scalars():
        out.append({"kind": "project", "id": str(p.id), "name": p.name})
        first = await session.get(CalendarEvent, p.kickoff_event_id) if p.kickoff_event_id else None
        if first is not None and first.status != "cancelled":
            out.append({"kind": "meeting", "id": str(first.id), "name": first.title})
    for i in (await session.execute(select(Invoice).where(Invoice.deal_id == deal.id).limit(10))).scalars():
        out.append({"kind": "invoice", "id": str(i.id), "name": i.number or "Invoice, not sent yet"})
    return out


@router.get("/deals/{deal_id}")
async def one_deal(deal_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    s = ctx.session
    deal = await s.get(Deal, deal_id)
    if deal is None:
        raise NotFound("Deal not found")
    (view,) = await views.deal_rows(s, [deal])
    board = await s.get(Pipeline, deal.pipeline_id)
    person = (await views.people(s, [deal.contact_id])).get(deal.contact_id) if deal.contact_id else None
    props = list(
        (
            await s.execute(
                select(sales.SalesProposal)
                .where(sales.SalesProposal.deal_id == deal.id)
                .order_by(sales.SalesProposal.created_at.desc())
                .limit(20)
            )
        ).scalars()
    )
    notes = (
        await s.execute(
            select(sales.MeetingNote)
            .where(sales.MeetingNote.deal_id == deal.id)
            .order_by(sales.MeetingNote.created_at.desc())
            .limit(20)
        )
    ).scalars()
    return view | {
        "pipeline": pipeline_view(board) if board else None,
        "person": person,
        "proposals": await views.proposal_rows(s, props),
        "meeting_notes": [views.note_view(n) for n in notes],
        "made": await _made(s, deal),
    }


@router.get("/proposals")
async def proposals(ctx: BusinessDep, cursor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    rows, more = await _page(ctx.session, select(sales.SalesProposal), sales.SalesProposal, cursor, limit)
    return {"items": await views.proposal_rows(ctx.session, rows), "next_cursor": more}


# ---------------------------------------------------------------- leads


@router.get("/leads")
async def leads(
    ctx: BusinessDep,
    show: Literal["all", "good_fit", "not_looked_up"] = "all",
    q: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """The people who might buy: how well each fits, and whether a first email or a deal is already under way."""
    s = ctx.session
    card = sales.LeadResearch
    stmt = select(Contact).where(
        Contact.erased_at.is_(None), Contact.stage.in_(LEAD_STAGES), Contact.side_state.is_distinct_from("disqualified")
    )
    if show == "good_fit":
        stmt = stmt.where(Contact.id.in_(select(card.contact_id).where(card.fit_score >= 60)))
    elif show == "not_looked_up":
        stmt = stmt.where(Contact.id.not_in(select(card.contact_id)))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Contact.name.ilike(like), Contact.company.ilike(like), Contact.email.ilike(like)))
    rows, more = await _page(s, stmt, Contact, cursor, limit)
    ids = [c.id for c in rows]
    scores: dict[uuid.UUID, int] = {}
    emails: dict[uuid.UUID, dict[str, Any]] = {}
    open_deals: dict[uuid.UUID, Deal] = {}
    if ids:
        fits = await s.execute(select(card.contact_id, card.fit_score).where(card.contact_id.in_(ids)))
        scores = dict(fits.tuples().all())
        sent = list(
            (
                await s.execute(
                    select(sales.Outreach).where(sales.Outreach.contact_id.in_(ids)).order_by(sales.Outreach.created_at)
                )
            ).scalars()
        )
        emails = {uuid.UUID(v["contact_id"]): v for v in await views.outreach_rows(s, sent)}
        for d in (
            await s.execute(
                select(Deal).where(Deal.contact_id.in_(ids), Deal.status == "open").order_by(Deal.created_at)
            )
        ).scalars():
            if d.contact_id:
                open_deals[d.contact_id] = d
    items = []
    for c in rows:
        mail, deal = emails.get(c.id), open_deals.get(c.id)
        items.append(
            views.person_view(c)
            | {
                "fit_score": scores.get(c.id),
                "first_email": {k: mail[k] for k in ("status", "decision_id", "sent_at")} if mail else None,
                "deal": {"id": str(deal.id), "title": deal.title} if deal else None,
            }
        )
    return {"items": items, "next_cursor": more}


@router.get("/leads/{contact_id}")
async def one_lead(contact_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    from projectx.spine.calendar.models import CalendarEvent

    s = ctx.session
    c = await s.get(Contact, contact_id)
    if c is None or c.erased_at is not None:
        raise NotFound("Contact not found")
    card = await s.scalar(select(sales.LeadResearch).where(sales.LeadResearch.contact_id == c.id))
    mails = list(
        (
            await s.execute(
                select(sales.Outreach)
                .where(sales.Outreach.contact_id == c.id)
                .order_by(sales.Outreach.created_at.desc())
                .limit(20)
            )
        ).scalars()
    )
    own = list(
        (
            await s.execute(select(Deal).where(Deal.contact_id == c.id).order_by(Deal.created_at.desc()).limit(20))
        ).scalars()
    )
    notes = (
        await s.execute(
            select(sales.MeetingNote)
            .where(sales.MeetingNote.contact_id == c.id)
            .order_by(sales.MeetingNote.created_at.desc())
            .limit(20)
        )
    ).scalars()
    events = list(
        (
            await s.execute(
                select(CalendarEvent)
                .where(CalendarEvent.contact_id == c.id, CalendarEvent.status == "scheduled")
                .order_by(CalendarEvent.starts_at.desc())
                .limit(20)
            )
        ).scalars()
    )
    partner = None
    if (c.source or "").startswith("partner:"):
        p = await s.scalar(select(sales.Partner).where(sales.Partner.code == (c.source or "").split(":", 1)[1]))
        partner = {"id": str(p.id), "name": p.name} if p else None
    return views.person_view(c) | {
        "research": {
            "company": card.company,
            "website": card.website,
            "facts": card.facts,
            "fit_score": card.fit_score,
            "fit_reasons": card.fit_reasons,
            "updated_at": card.updated_at.isoformat(),
        }
        if card
        else None,
        "why_no_email": await sales.can_reach(s, c),
        "first_emails": await views.outreach_rows(s, mails),
        "deals": await views.deal_rows(s, own),
        "meetings": await _meetings(ctx, events),
        "meeting_notes": [views.note_view(n) for n in notes],
        "partner": partner,
    }


# ---------------------------------------------------------------- meetings


async def _meetings(ctx: BusinessContext, events: list[Any]) -> list[dict[str, Any]]:
    who = await views.people(ctx.session, [e.contact_id for e in events])
    noted = await views.meeting_notes_count(ctx.session, [e.id for e in events])
    return [
        {
            "id": str(e.id),
            "title": e.title,
            "starts_at": e.starts_at.isoformat(),
            "ends_at": e.ends_at.isoformat(),
            "location": e.location,
            "contact_id": str(e.contact_id) if e.contact_id else None,
            "customer_name": who[e.contact_id]["display"] if e.contact_id in who else None,
            "person_name": who[e.contact_id]["name"] if e.contact_id in who else None,
            "notes": noted.get(e.id, 0),
        }
        for e in events
    ]


@router.get("/meetings")
async def meetings(
    ctx: BusinessDep, when: Literal["ahead", "past"] = "ahead", cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    """Meetings with a person on them: the ones ahead, soonest first, or the ones behind, latest first."""
    from projectx.spine.calendar.models import CalendarEvent as Event

    stmt = select(Event).where(Event.contact_id.is_not(None), Event.status == "scheduled")
    n, now = clamp_limit(limit), utcnow()
    if when == "ahead":
        rows, more = await _page(
            ctx.session, stmt.where(Event.ends_at >= now), Event, cursor, n, oldest_first=Event.starts_at
        )
    else:
        stmt = stmt.where(Event.ends_at < now)
        if cursor:
            ts, last = decode_cursor(cursor)
            stmt = stmt.where(or_(Event.starts_at < ts, (Event.starts_at == ts) & (Event.id < last)))
        rows = list(
            (await ctx.session.execute(stmt.order_by(Event.starts_at.desc(), Event.id.desc()).limit(n + 1))).scalars()
        )
        more = encode_cursor(rows[n - 1].starts_at, rows[n - 1].id) if len(rows) > n else None
        rows = rows[:n]
    return {"items": await _meetings(ctx, rows), "next_cursor": more}


# ---------------------------------------------------------------- the price list and the sales settings


async def _settings_view(ctx: BusinessContext, business: Business) -> dict[str, Any]:
    from projectx.modules.strategy.steering import PriceTest

    conf = sales._settings(business)
    icp = conf.get("icp") or {}
    cards = {
        str(payload.get("line")): {"decision_id": str(did), "new_minor": payload.get("new_minor")}
        for did, payload in (
            await ctx.session.execute(
                select(Decision.id, Decision.payload)
                .where(Decision.action_type == CHANGE_PRICE, Decision.status == "pending")
                .order_by(Decision.created_at)
            )
        ).all()
    }
    testing = set((await ctx.session.execute(select(PriceTest.line).where(PriceTest.status == "running"))).scalars())
    return {
        "currency": business.currency,
        "price_list": [
            {
                "line": line,
                "price_minor": int(price),
                "waiting": cards.get(line),
                "testing": line in testing,
            }
            for line, price in sorted((conf.get("price_book") or {}).items(), key=lambda x: str(x[0]).lower())
        ],
        "max_discount_bp": int(conf.get("max_discount_bp", 1500)),
        "stale_days": int(conf.get("stale_days", 21)),
        "titles": [str(t) for t in icp.get("titles") or []],
        "keywords": [str(k) for k in icp.get("keywords") or []],
    }


@router.get("/settings")
async def settings(ctx: BusinessDep) -> dict[str, Any]:
    return await _settings_view(ctx, ctx.business)


async def _locked(ctx: BusinessContext) -> Business:
    """The business as it is now, held until we are done: an approved price change may be writing it too."""
    return (
        await ctx.session.execute(
            select(Business)
            .where(Business.id == ctx.business_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


def _write(business: Business, **changes: Any) -> None:
    business.settings = {**(business.settings or {}), "sales": {**sales._settings(business), **changes}}


class SettingsIn(BaseModel):
    max_discount_bp: int | None = Field(default=None, ge=0, le=9000)
    stale_days: int | None = Field(default=None, ge=1, le=365)
    titles: list[str] | None = Field(default=None, max_length=50)
    keywords: list[str] | None = Field(default=None, max_length=50)


@router.patch("/settings")
async def change_settings(body: SettingsIn, ctx: AdminDep) -> dict[str, Any]:
    """Only what is sent changes; the price list is never touched from here."""
    business = await _locked(ctx)
    changes: dict[str, Any] = {
        k: getattr(body, k) for k in ("max_discount_bp", "stale_days") if getattr(body, k) is not None
    }
    icp = dict(sales._settings(business).get("icp") or {})
    for key in ("titles", "keywords"):
        words = getattr(body, key)
        if words is not None:
            icp[key] = list(dict.fromkeys(w.strip()[:80] for w in words if w.strip()))
            changes["icp"] = icp
    _write(business, **changes)
    await ctx.session.flush()
    return await _settings_view(ctx, business)


class PriceIn(BaseModel):
    line: str = Field(min_length=1, max_length=300)
    price_minor: int = Field(gt=0, le=10**12)


@router.post("/price-list", status_code=201)
async def add_price(body: PriceIn, ctx: AdminDep) -> dict[str, Any]:
    """Put something new on the price list. A line that is there already keeps its price: changing it asks first."""
    business = await _locked(ctx)
    line = body.line.strip()
    book = dict(sales._settings(business).get("price_book") or {})
    if not line:
        raise Conflict("Give it a name")
    if any(str(k).lower() == line.lower() for k in book):
        raise Conflict("That is on the price list already. Change its price instead.")
    book[line] = body.price_minor
    _write(business, price_book=book)
    await _price_event(ctx, line, body.price_minor)
    return await _settings_view(ctx, business)


class LineOnly(BaseModel):
    line: str = Field(min_length=1, max_length=300)


@router.post("/price-list/remove")
async def remove_price(body: LineOnly, ctx: AdminDep) -> dict[str, Any]:
    business = await _locked(ctx)
    view = await _settings_view(ctx, business)
    known = next((x for x in view["price_list"] if x["line"] == body.line), None)
    if known is None:
        raise NotFound("That isn't on the price list")
    if known["testing"]:
        raise Conflict("A price test is running on this. Stop the test first.")
    if known["waiting"]:
        raise Conflict("A new price for this waits for your yes. Answer that first.")
    book = {k: v for k, v in (sales._settings(business).get("price_book") or {}).items() if k != body.line}
    _write(business, price_book=book)
    await _price_event(ctx, body.line, None)
    return await _settings_view(ctx, business)


async def _price_event(ctx: BusinessContext, line: str, minor: int | None) -> None:
    await append(
        ctx.session,
        business_id=ctx.business_id,
        type="strategy.price.changed",
        actor=Actor.user(ctx.user.id),
        subject=None,
        data={"ref_id": str(ctx.business_id), "status": line[:100], "amount_minor": minor},
    )


# ---------------------------------------------------------------- partners


class PartnerPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    email: str | None = Field(default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    commission_bp: int | None = Field(default=None, ge=0, le=5000)
    status: Literal["active", "paused"] | None = None


@router.patch("/partners/{partner_id}")
async def change_partner(partner_id: uuid.UUID, body: PartnerPatch, ctx: EditorDep) -> dict[str, Any]:
    """Deals won from now on use the new share; what was booked stays. A paused partner earns nothing new."""
    p = await ctx.session.get(sales.Partner, partner_id, with_for_update=True)
    if p is None:
        raise NotFound("Partner not found")
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(p, key, value)
    await ctx.session.flush()
    return await views.partner_row(ctx.session, p, ctx.business.currency)


@router.get("/partners/{partner_id}/people")
async def partner_people(
    partner_id: uuid.UUID, ctx: BusinessDep, cursor: str | None = None, limit: int | None = None
) -> dict[str, Any]:
    p = await ctx.session.get(sales.Partner, partner_id)
    if p is None:
        raise NotFound("Partner not found")
    stmt = select(Contact).where(Contact.source == sales.partner_source(p), Contact.erased_at.is_(None))
    rows, more = await _page(ctx.session, stmt, Contact, cursor, limit)
    return {"items": [views.person_view(c) for c in rows], "next_cursor": more}


@router.post("/partners/{partner_id}/people/{contact_id}", status_code=201)
async def partner_sent(partner_id: uuid.UUID, contact_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    p = await sales.sent_by_partner(ctx.session, partner_id, contact_id, on_=True)
    return await views.partner_row(ctx.session, p, ctx.business.currency)


@router.delete("/partners/{partner_id}/people/{contact_id}")
async def partner_did_not_send(partner_id: uuid.UUID, contact_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    p = await sales.sent_by_partner(ctx.session, partner_id, contact_id, on_=False)
    return await views.partner_row(ctx.session, p, ctx.business.currency)
