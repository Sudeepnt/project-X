"""Sales and business development (blueprint §6: "lead research; outbound sequences; inbound qualifying; meeting
prep and notes; proposals and pricing; pipeline hygiene; partnerships"; graded by win rate, days from lead to deal,
loss reasons logged). Outbound sequences and inbound qualifying live in ``nurture`` and ``crm``; this adds the rest.

- Lead research. A card per contact built in code from what we already hold (their company, title, past deals,
  other people there) plus the company's own homepage title and description, fetched safely. Each fact keeps its
  source. Fit against the business's ideal customer (titles, keywords, countries) is scored with reasons.
- Outreach. A personal first email to a named prospect from their research card; it asks first, carries one-click
  unsubscribe, and is never sent to anyone who opted out, was erased, or got one in the last 90 days.
- Meeting prep and notes. When a meeting with a contact goes on the calendar (and each morning for the next day's
  meetings) a brief is put together: who they are, the research, open deals, unpaid invoices, open tickets and the
  last notes. Notes taken afterwards are read in code for action items; each becomes a reminder, and the first sets
  the deal's next step.
- Pipeline hygiene. Every day open deals are checked: stuck in a stage, no next step, close date passed, no value.
  Problems are listed until fixed and the founder hears about new ones once.
- Proposals and pricing. A proposal is written from the deal (summary, scope, price, terms, why us) on top of a
  finance quote, so sending still asks first. Discounts above the business's limit need the owner. A price guide
  reads past won and lost deals: the usual won value and the win rate by price band.
- Partnerships. Referral, reseller and integration partners each get a code; contacts arriving with
  ``partner:<code>`` as their source are theirs. When such a deal is won the commission is booked as a bill and its
  payment proposed (money out always asks).
"""

from __future__ import annotations

import html as html_lib
import itertools
import re
import secrets
import statistics
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Index, Integer, String, Text, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow, zone
from projectx.services import Services
from projectx.spine import safe_fetch
from projectx.spine.bus import BusContext, on
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.cash_loop import tie
from projectx.spine.twin.models import Contact, Deal, Pipeline

AGENT = Actor.agent("gtm.sales")
FREEMAIL = frozenset(
    (
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "icloud.com",
        "proton.me",
        "protonmail.com",
        "aol.com",
        "gmx.com",
        "mail.com",
        "yandex.com",
        "zoho.com",
    )
)
FETCH = safe_fetch.fetch_public  # tests swap this
ACTION_LINE = re.compile(r"^\s*(?:[-*]\s*\[ \]|todo[:\s]|action[:\s]|ai[:\s]|next[:\s])\s*(.+)$", re.IGNORECASE)


class LeadResearch(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_lead_research"
    __table_args__ = (Index("uq_gtm_lead_research_contact", "business_id", "contact_id", unique=True),)

    contact_id: Mapped[uuid.UUID]
    company: Mapped[str | None] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(300))
    facts: Mapped[list[Any]] = mapped_column(default=list)  # [{fact, source}]
    fit_score: Mapped[int] = mapped_column(Integer, default=0)
    fit_reasons: Mapped[list[Any]] = mapped_column(default=list)


class Outreach(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_outreach"
    __table_args__ = (Index("ix_gtm_outreach_contact", "business_id", "contact_id"),)

    contact_id: Mapped[uuid.UUID]
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | sent | skipped | answered
    decision_id: Mapped[uuid.UUID | None]
    sent_at: Mapped[datetime | None]


class MeetingPrep(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_meeting_preps"
    __table_args__ = (Index("uq_gtm_meeting_prep_event", "business_id", "event_id", unique=True),)

    event_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID]
    brief: Mapped[dict[str, Any]] = mapped_column(default=dict)


class MeetingNote(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_meeting_notes"

    event_id: Mapped[uuid.UUID | None]
    deal_id: Mapped[uuid.UUID | None]
    contact_id: Mapped[uuid.UUID | None]
    text: Mapped[str] = mapped_column(Text)
    actions: Mapped[list[Any]] = mapped_column(default=list)


class HygieneIssue(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_hygiene_issues"
    __table_args__ = (Index("uq_gtm_hygiene", "business_id", "deal_id", "kind", unique=True),)

    deal_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(20))  # stale | no_next_step | close_passed | no_value
    detail: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | fixed
    fixed_at: Mapped[datetime | None]


class SalesProposal(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_proposals"

    deal_id: Mapped[uuid.UUID]
    quote_id: Mapped[uuid.UUID]
    sections: Mapped[list[Any]] = mapped_column(default=list)  # [{title, text}]
    discount_bp: Mapped[int] = mapped_column(Integer, default=0)


class Partner(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_partners"
    __table_args__ = (Index("uq_gtm_partner_code", "business_id", "code", unique=True),)

    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(12), default="referral")  # referral | reseller | integration
    email: Mapped[str] = mapped_column(String(320))
    code: Mapped[str] = mapped_column(String(20))
    commission_bp: Mapped[int] = mapped_column(Integer, default=1000)
    status: Mapped[str] = mapped_column(String(10), default="active")


class PartnerCommission(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_partner_commissions"
    __table_args__ = (Index("uq_gtm_partner_commission_deal", "business_id", "deal_id", unique=True),)

    partner_id: Mapped[uuid.UUID]
    deal_id: Mapped[uuid.UUID]
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    bill_id: Mapped[uuid.UUID | None]


class SalesEvent(EventData):
    ref_id: str
    status: str
    count: int | None = None


for _k, _d in (
    ("gtm.lead.researched", "A research card was put together for a lead"),
    ("gtm.outreach.sent", "A first personal email went to a prospect"),
    ("gtm.meeting.prepared", "A brief was ready before a meeting"),
    ("gtm.meeting.noted", "Meeting notes were taken and their action items set"),
    ("gtm.pipeline.checked", "Open deals were checked for missing steps"),
    ("gtm.proposal.created", "A proposal was written on top of a quote"),
    ("gtm.partner.commission", "A partner earned a commission on a won deal"),
):
    register_event(_k, _d, SalesEvent)


async def _emit(
    session: AsyncSession, bid: uuid.UUID, type_: str, kind: str, ref: uuid.UUID, status: str, count: int | None = None
) -> None:
    await append(
        session,
        business_id=bid,
        type=type_,
        actor=AGENT,
        subject=(kind, ref),
        data={"ref_id": str(ref), "status": status, "count": count},
    )


def _settings(business: Business) -> dict[str, Any]:
    return dict((business.settings or {}).get("sales") or {})


# ---------------------------------------------------------------- lead research


def _meta(page: str) -> dict[str, str]:
    out = {}
    t = re.search(r"<title[^>]*>(.*?)</title>", page, re.IGNORECASE | re.DOTALL)
    if t:
        out["title"] = html_lib.unescape(re.sub(r"\s+", " ", t.group(1))).strip()[:200]
    d = re.search(
        r"<meta[^>]+name=[\"']description[\"'][^>]+content=[\"']([^\"']*)[\"']", page, re.IGNORECASE
    ) or re.search(r"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]+name=[\"']description[\"']", page, re.IGNORECASE)
    if d:
        out["description"] = html_lib.unescape(d.group(1)).strip()[:400]
    return out


def fit(business: Business, contact: Contact, text: str) -> tuple[int, list[str]]:
    icp = _settings(business).get("icp") or {}
    score, reasons = 0, []
    title = (contact.job_title or "").lower()
    if any(t.lower() in title for t in icp.get("titles") or []):
        score += 40
        reasons.append(f"Their role ({contact.job_title}) is one you sell to")
    words = text.lower()
    hits = [k for k in icp.get("keywords") or [] if k.lower() in words]
    if hits:
        score += 40
        reasons.append(f"Their company mentions {', '.join(hits[:3])}")
    if contact.email:
        score += 20
        reasons.append("We can reach them by email")
    return score, reasons


async def research(services: Services, business_id: uuid.UUID, contact_id: uuid.UUID) -> LeadResearch:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        contact = await session.get(Contact, contact_id)
        if business is None or contact is None or contact.erased_at:
            raise NotFound("Contact not found")
        facts: list[dict[str, str]] = []
        if contact.job_title:
            facts.append({"fact": f"Works as {contact.job_title}", "source": "contact record"})
        domain = contact.email.split("@")[-1].lower() if contact.email and "@" in contact.email else None
        website = f"https://{domain}" if domain and domain not in FREEMAIL else None
        company = contact.company
        if company:
            others = await session.scalar(
                select(func.count())
                .select_from(Contact)
                .where(Contact.company == company, Contact.id != contact.id, Contact.erased_at.is_(None))
            )
            if others:
                known = "1 other person" if others == 1 else f"{others} other people"
                facts.append({"fact": f"We know {known} at {company}", "source": "contacts"})
        deals = list((await session.execute(select(Deal).where(Deal.contact_id == contact.id))).scalars())
        for d in deals[:5]:
            facts.append({"fact": f"Deal “{d.title}” is {d.status}", "source": "pipeline"})
    page_text = ""
    if website:
        try:
            got = await FETCH(website, timeout_s=6.0)
        except Exception:
            got = None
        if got is not None and got.status < 400 and "html" in got.content_type:
            meta = _meta(got.text)
            if meta.get("title"):
                facts.append({"fact": f"Their homepage is titled “{meta['title']}”", "source": website})
                company = company or meta["title"].split("|")[0].split("\u2013")[0].split(" - ")[0].strip()[:200]
            if meta.get("description"):
                facts.append({"fact": meta["description"], "source": website})
            page_text = " ".join(meta.values())
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        contact = await session.get(Contact, contact_id)
        if business is None or contact is None:
            raise NotFound("Contact not found")
        score, reasons = fit(business, contact, f"{company or ''} {page_text}")
        row = await session.scalar(select(LeadResearch).where(LeadResearch.contact_id == contact_id).with_for_update())
        if row is None:
            row = LeadResearch(business_id=business_id, contact_id=contact_id)
            session.add(row)
        row.company, row.website, row.facts, row.fit_score, row.fit_reasons = company, website, facts, score, reasons
        await session.flush()
        await _emit(session, business_id, "gtm.lead.researched", "contact", contact_id, "done", score)
        await session.refresh(row)  # the database stamps updated_at: read it before the session closes
        return row


# ---------------------------------------------------------------- outreach


async def can_reach(session: AsyncSession, contact: Contact) -> str | None:
    """Why this contact must not get a first email, or None if they may."""
    if not contact.email or contact.erased_at:
        return "No email address"
    if contact.side_state == "do_not_contact" or contact.unsubscribed_at is not None:
        return "They asked not to be contacted"
    if contact.email_status in ("bounced", "complained"):
        return "Their address bounced or they complained"
    recent = await session.scalar(
        select(Outreach.id).where(
            Outreach.contact_id == contact.id,
            Outreach.status == "sent",
            Outreach.sent_at > utcnow() - timedelta(days=90),
        )
    )
    if recent:
        return "They already got a first email in the last 90 days"
    return None


async def draft_outreach(session: AsyncSession, business: Business, contact_id: uuid.UUID) -> Outreach:
    contact = await session.get(Contact, contact_id, with_for_update=True)
    if contact is None:
        raise NotFound("Contact not found")
    why_not = await can_reach(session, contact)
    if why_not:
        raise ValidationFailed(why_not)
    waiting = await session.scalar(
        select(Outreach)
        .join(Decision, Decision.id == Outreach.decision_id)
        .where(Outreach.contact_id == contact_id, Outreach.status == "draft", Decision.status == "pending")
        .order_by(Outreach.created_at.desc())
        .limit(1)
    )
    if waiting is not None:  # one first email per person: the draft that waits is the answer, not a second one
        return waiting
    card = await session.scalar(select(LeadResearch).where(LeadResearch.contact_id == contact_id))
    first = (contact.name or "").split()[0] if contact.name else "there"
    hook = ""
    if card is not None:
        described = next(
            (f["fact"] for f in card.facts if f["source"].startswith("http") and "titled" not in f["fact"]), None
        )
        if described:
            hook = f"I was reading about {card.company or 'your company'}: “{described[:160]}”. "
    offer = (business.description or business.name).strip().rstrip(".")
    body = (
        f"Hi {first},\n\n{hook}I'm writing from {business.name}: {offer[:1].lower() + offer[1:]}."
        f"\n\nWould a 20-minute call next week be useful? If not, no problem: just say so and I won't write again.\n"
    )
    subject = (
        f"{business.name} and {card.company}" if card and card.company else f"A quick question from {business.name}"
    )
    o = Outreach(business_id=business.id, contact_id=contact_id, subject=subject[:200], body=body)
    session.add(o)
    await session.flush()
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type="gtm.send_outreach",
            title=f"Email {contact.name or contact.email} for the first time",
            payload={"outreach_id": str(o.id)},
            preview={"subject": o.subject, "body": body},
            why_now=f"Fit {card.fit_score}/100." if card else "A named prospect.",
            if_no="They aren't contacted.",
            subject=("contact", contact_id),
            requested_by="pack:gtm.outreach",
            priority=60,
        ),
    )
    o.decision_id = res.decision_id
    return o


@executor("gtm.send_outreach")
async def _send_outreach(ctx: ExecutionContext) -> ExecutionResult:
    from projectx.modules.gtm.nurture.sequences import build_email

    async with ctx.services.db.tenant(ctx.business_id) as session:
        o = await session.get(Outreach, uuid.UUID(ctx.payload["outreach_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if o is None or business is None:
            raise NotFound("Outreach not found")
        if o.status != "draft":
            return ExecutionResult(data={"outreach_id": str(o.id), "already": o.status})
        contact = await session.get(Contact, o.contact_id)
        why_not = await can_reach(session, contact) if contact else "Contact gone"
        if why_not or contact is None or not contact.email:
            o.status = "skipped"
            return ExecutionResult(data={"outreach_id": str(o.id), "skipped": why_not}, summary=f"Not sent: {why_not}.")
        mail = build_email(
            ctx.services, business, contact, subject=o.subject, body=str(ctx.payload.get("body") or o.body)
        )
        await queue_email(
            session,
            to=contact.email,
            subject=mail["subject"],
            html=mail["html"],
            text=mail["text"],
            business_id=business.id,
            headers=mail["headers"],
            agent=True,
            ref=("outreach", o.id),
        )
        o.status, o.sent_at = "sent", utcnow()
        await _emit(session, business.id, "gtm.outreach.sent", "contact", contact.id, "sent")
        return ExecutionResult(
            data={"outreach_id": str(o.id)},
            undo_payload={"outreach_id": str(o.id)},
            summary=f"First email sent to {contact.name or 'the prospect'}.",
        )


# ---------------------------------------------------------------- meeting prep and notes


async def build_brief(session: AsyncSession, event_id: uuid.UUID) -> tuple[uuid.UUID, dict[str, Any]] | None:
    """Who they are and where things stand, as of now. Reads only. None when there is no meeting with a contact."""
    from projectx.modules.finance.models import Invoice
    from projectx.modules.ops.models import Ticket
    from projectx.spine.calendar.models import CalendarEvent

    ev = await session.get(CalendarEvent, event_id)
    if ev is None or ev.contact_id is None or ev.status != "scheduled":
        return None
    contact = await session.get(Contact, ev.contact_id)
    if contact is None or contact.erased_at:
        return None
    card = await session.scalar(select(LeadResearch).where(LeadResearch.contact_id == contact.id))
    deals = list(
        (await session.execute(select(Deal).where(Deal.contact_id == contact.id, Deal.status == "open"))).scalars()
    )
    unpaid = await session.scalar(
        select(func.coalesce(func.sum(Invoice.total_minor - Invoice.paid_minor), 0)).where(
            Invoice.contact_id == contact.id, Invoice.status.in_(("sent", "overdue", "partially_paid"))
        )
    )
    tickets = await session.scalar(
        select(func.count()).select_from(Ticket).where(Ticket.contact_id == contact.id, Ticket.status != "solved")
    )
    notes = list(
        (
            await session.execute(
                select(MeetingNote)
                .where(MeetingNote.contact_id == contact.id)
                .order_by(MeetingNote.created_at.desc())
                .limit(3)
            )
        ).scalars()
    )
    labels = await stage_labels(session)
    return contact.id, {
        "meeting": ev.title,
        "starts_at": ev.starts_at.isoformat(),
        "who": {
            "name": contact.name,
            "title": contact.job_title,
            "company": contact.company or (card.company if card else None),
        },
        "research": card.facts if card else [],
        "fit": {"score": card.fit_score, "reasons": card.fit_reasons} if card else None,
        "open_deals": [
            {
                "title": d.title,
                "id": str(d.id),
                "stage": d.stage_key,
                "stage_label": labels.get((d.pipeline_id, d.stage_key), d.stage_key),
                "value_minor": d.value_minor,
                "currency": d.currency,
                "next": d.next_action,
            }
            for d in deals
        ],
        "unpaid_minor": int(unpaid or 0),
        "open_tickets": int(tickets or 0),
        "last_notes": [{"at": n.created_at.isoformat(), "text": n.text[:500], "actions": n.actions} for n in notes],
    }


async def prepare(session: AsyncSession, business: Business, event_id: uuid.UUID) -> MeetingPrep | None:
    from projectx.spine.notifications.service import notify

    if await session.scalar(select(MeetingPrep.id).where(MeetingPrep.event_id == event_id)):
        return None
    built = await build_brief(session, event_id)
    if built is None:
        return None
    contact_id, brief = built
    prep = MeetingPrep(business_id=business.id, event_id=event_id, contact_id=contact_id, brief=brief)
    session.add(prep)
    await session.flush()
    await _emit(session, business.id, "gtm.meeting.prepared", "calendar_event", event_id, "ready")
    await notify(
        session,
        business.id,
        kind="gtm.meeting_brief",
        title=f"Brief ready: {brief['meeting']}"[:200],
        link=f"/sales/{event_id}",
    )
    return prep


@on("spine.calendar.scheduled", "gtm.prepare_meeting")
async def on_scheduled(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        business = await session.get(Business, ctx.business_id)
        if business is None:
            return None
        prep = await prepare(session, business, uuid.UUID(ctx.data["event_id"]))
        return {"prepared": prep is not None}


def action_items(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        m = ACTION_LINE.match(line)
        if m:
            out.append(m.group(1).strip()[:300])
    return out


async def take_notes(
    session: AsyncSession,
    business: Business,
    *,
    text: str,
    event_id: uuid.UUID | None = None,
    deal_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
    actor: Actor,
) -> MeetingNote:
    from projectx.spine.calendar.models import CalendarEvent
    from projectx.spine.calendar.service import add_reminder

    # A note tied to nothing that exists could never be found again: say so instead of keeping it loose.
    if event_id:
        ev = await session.get(CalendarEvent, event_id)
        if ev is None:
            raise NotFound("That meeting isn't in your calendar any more")
        contact_id = contact_id or ev.contact_id
    deal = await session.get(Deal, deal_id, with_for_update=True) if deal_id else None
    if deal_id and deal is None:
        raise NotFound("Deal not found")
    if contact_id and await session.get(Contact, contact_id) is None:
        raise NotFound("Contact not found")
    if deal is not None and contact_id is None:
        contact_id = deal.contact_id
    if deal is None and contact_id:
        deal = await session.scalar(
            select(Deal)
            .where(Deal.contact_id == contact_id, Deal.status == "open")
            .order_by(Deal.created_at.desc())
            .limit(1)
        )
    actions = action_items(text)
    tz = zone(business.timezone)
    due = datetime.combine(
        today_in(business.timezone) + timedelta(days=1), datetime.min.time().replace(hour=9), tzinfo=tz
    )
    note = MeetingNote(
        business_id=business.id,
        event_id=event_id,
        deal_id=deal.id if deal else None,
        contact_id=contact_id,
        text=text,
        actions=[{"text": a} for a in actions],
    )
    session.add(note)
    await session.flush()
    for i, a in enumerate(actions):
        await add_reminder(
            session,
            business,
            title=a,
            due_at=due,
            kind="task",
            source="agent",
            dedupe_key=f"note:{note.id}:{i}",
            actor=actor,
        )
    if deal is not None and actions:
        deal.next_action, deal.next_action_at = actions[0], due
        await check_deal(session, business, deal)
    await _emit(session, business.id, "gtm.meeting.noted", "meeting_note", note.id, "noted", len(actions))
    return note


# ---------------------------------------------------------------- pipeline hygiene


async def stage_labels(session: AsyncSession) -> dict[tuple[uuid.UUID, str], str]:
    """What each stage of each board is called on screen."""
    boards = (await session.execute(select(Pipeline))).scalars()
    return {(p.id, s["key"]): str(s.get("label") or s["key"]) for p in boards for s in p.stages}


def deal_issues(business: Business, d: Deal, labels: dict[tuple[uuid.UUID, str], str]) -> dict[str, str]:
    """What is wrong with one deal right now: kind → a sentence to show. Nothing for a closed deal."""
    if d.status != "open":
        return {}
    stale_days = int(_settings(business).get("stale_days", 21))
    now, out = utcnow(), {}
    if d.stage_entered_at and d.stage_entered_at < now - timedelta(days=stale_days):
        stage = labels.get((d.pipeline_id, d.stage_key), d.stage_key)
        out["stale"] = f"In “{stage}” for {(now - d.stage_entered_at).days} days"
    if not d.next_action or (d.next_action_at and d.next_action_at < now - timedelta(days=1)):
        out["no_next_step"] = "No next step" if not d.next_action else "The next step is overdue"
    if d.expected_close and d.expected_close < today_in(business.timezone):
        out["close_passed"] = f"Expected to close on {d.expected_close.day} {d.expected_close:%b}"
    if d.value_minor <= 0:
        out["no_value"] = "No value set"
    return out


async def check_deal(session: AsyncSession, business: Business, deal: Deal) -> None:
    """Look at one deal again right after a person changed it, so the list of problems is never behind what they
    just fixed. Says nothing to anyone: they are looking at it."""
    found = deal_issues(business, deal, await stage_labels(session))
    rows = await session.execute(select(HygieneIssue).where(HygieneIssue.deal_id == deal.id).with_for_update())
    known = {i.kind: i for i in rows.scalars()}
    for kind, detail in found.items():
        if kind in known:
            known[kind].status, known[kind].detail, known[kind].fixed_at = "open", detail, None
        else:
            session.add(HygieneIssue(business_id=business.id, deal_id=deal.id, kind=kind, detail=detail))
    for kind, issue in known.items():
        if kind not in found and issue.status == "open":
            issue.status, issue.fixed_at = "fixed", utcnow()
    await session.flush()


async def check_pipeline(session: AsyncSession, business: Business) -> dict[str, int]:
    from projectx.spine.notifications.service import notify

    now, labels = utcnow(), await stage_labels(session)
    found: dict[tuple[uuid.UUID, str], str] = {}
    for d in (await session.execute(select(Deal).where(Deal.status == "open"))).scalars():
        for kind, detail in deal_issues(business, d, labels).items():
            found[(d.id, kind)] = detail
    existing = {
        (i.deal_id, i.kind): i for i in (await session.execute(select(HygieneIssue).with_for_update())).scalars()
    }
    new = 0
    for key, detail in found.items():
        issue = existing.get(key)
        if issue is None:
            session.add(HygieneIssue(business_id=business.id, deal_id=key[0], kind=key[1], detail=detail))
            new += 1
        else:
            if issue.status == "fixed":
                new += 1
            issue.status, issue.detail, issue.fixed_at = "open", detail, None
    fixed = 0
    for key, issue in existing.items():
        if key not in found and issue.status == "open":
            issue.status, issue.fixed_at = "fixed", now
            fixed += 1
    await session.flush()
    if new:
        await notify(
            session,
            business.id,
            kind="gtm.pipeline",
            title=f"{new} deal{'s' if new != 1 else ''} need a look",
            body="Stuck, missing a next step, past their close date or without a value.",
            link="/sales",
        )
    await append(
        session,
        business_id=business.id,
        type="gtm.pipeline.checked",
        actor=AGENT,
        subject=None,
        data={"ref_id": str(business.id), "status": "checked", "count": len(found)},
    )
    return {"open": len(found), "new": new, "fixed": fixed}


# ---------------------------------------------------------------- proposals and pricing


async def write_proposal(
    session: AsyncSession,
    business: Business,
    deal_id: uuid.UUID,
    *,
    lines: list[dict[str, Any]],
    discount_bp: int = 0,
    owner: bool = False,
    valid_days: int = 30,
) -> SalesProposal:
    from projectx.modules.finance.selling import create_quote
    from projectx.modules.gtm.brand.service import current_book

    deal = await session.get(Deal, deal_id, with_for_update=True)
    if deal is None:
        raise NotFound("Deal not found")
    limit = int(_settings(business).get("max_discount_bp", 1500))
    if not 0 <= discount_bp <= 9000:
        raise ValidationFailed("Discounts are between 0 and 90%")
    if discount_bp > limit and not owner:
        raise ValidationFailed(f"Discounts above {limit / 100:g}% need the owner")
    book = _settings(business).get("price_book") or {}
    priced = []
    for line in lines:
        unit = line.get("unit_minor")
        if unit is None:
            from projectx.modules.strategy.steering import price_for

            unit = await price_for(session, business, line["description"], deal.id)
        if unit is None:
            unit = book.get(line["description"])
        if unit is None:
            raise ValidationFailed(f"No price for “{line['description']}”: give one or add it to the price book")
        priced.append(
            {
                "description": line["description"],
                "quantity": int(line.get("quantity", 1)),
                "unit_minor": int(unit) * (10_000 - discount_bp) // 10_000,
            }
        )
    contact = await session.get(Contact, deal.contact_id) if deal.contact_id else None
    quote = await create_quote(
        session,
        business,
        lines=priced,
        contact_id=deal.contact_id,
        deal_id=deal.id,
        valid_days=valid_days,
        currency=deal.currency,
        notes=f"Proposal for {deal.title}" + (f", {discount_bp / 100:g}% off" if discount_bp else ""),
    )
    approved = await current_book(session, business.id)
    proofs = [str(p.get("text") or p.get("claim") or "") for p in (approved.proof_points if approved else [])][:3]
    who = (contact.company or contact.name) if contact else None
    sections = [
        {"title": "Summary", "text": f"{deal.title}" + (f" for {who}" if who else "") + "."},
        {"title": "What we'll do", "text": "\n".join(f"- {x['quantity']} x {x['description']}" for x in priced)},
        {
            "title": "Price",
            "text": f"{format_money(quote.total_minor, quote.currency)} including tax"
            + (f" ({discount_bp / 100:g}% discount applied)" if discount_bp else ""),
        },
        {"title": "Terms", "text": f"Valid until {quote.valid_until:%d %b %Y}. Accept online from the quote link."},
        {
            "title": "Why us",
            "text": "\n".join(f"- {p}" for p in proofs if p) or (business.description or business.name),
        },
    ]
    prop = SalesProposal(
        business_id=business.id, deal_id=deal.id, quote_id=quote.id, sections=sections, discount_bp=discount_bp
    )
    session.add(prop)
    if deal.value_minor <= 0:
        deal.value_minor = quote.subtotal_minor
        await check_deal(session, business, deal)
    await session.flush()
    await tie(session, deal.id)
    await _emit(session, business.id, "gtm.proposal.created", "deal", deal.id, "written")
    return prop


@on("finance.quote.sent", "gtm.proposal_sent")
async def on_quote_sent(ctx: BusContext) -> dict[str, Any] | None:
    """A proposal's quote reached the customer: the deal moves on to the board's "proposal" stage by itself. Never
    backwards, never a closed deal, and only on a board that has such a stage."""
    from projectx.modules.gtm.crm.deals import move_deal

    async with ctx.services.db.tenant(ctx.business_id) as session:
        prop = await session.scalar(
            select(SalesProposal).where(SalesProposal.quote_id == uuid.UUID(ctx.data["quote_id"])).limit(1)
        )
        deal = await session.get(Deal, prop.deal_id, with_for_update=True) if prop else None
        board = await session.get(Pipeline, deal.pipeline_id) if deal else None
        if deal is None or board is None or deal.status != "open":
            return None
        keys = [s["key"] for s in board.stages]
        if "proposal" not in keys or deal.stage_key not in keys:
            return None
        if keys.index(deal.stage_key) >= keys.index("proposal"):
            return None
        await move_deal(session, deal, stage_key="proposal", actor=AGENT)
        return {"moved": True}


async def price_guide(session: AsyncSession, deal_type: str | None = None) -> dict[str, Any]:
    since = utcnow() - timedelta(days=365)
    q = select(Deal.value_minor, Deal.status).where(Deal.status.in_(("won", "lost")), Deal.updated_at >= since)
    if deal_type:
        q = q.where(Deal.deal_type == deal_type)
    # Prices in different currencies can't be put side by side: only deals in the business's own.
    own = await session.scalar(select(Business.currency).join(Deal, Deal.business_id == Business.id).limit(1))
    if own:
        q = q.where(Deal.currency == own)
    rows = [(int(v), s) for v, s in (await session.execute(q)).all() if v and v > 0]
    won = sorted(v for v, s in rows if s == "won")
    if not rows:
        return {
            "deals": 0,
            "won": 0,
            "median_won_minor": None,
            "won_range_minor": None,
            "bands": [],
            "note": "No closed deals with a value in the last year yet.",
        }
    values = sorted(v for v, _ in rows)
    cuts = statistics.quantiles(values, n=4) if len(values) >= 4 else [values[0], values[len(values) // 2], values[-1]]
    edges = [0, *[int(c) for c in cuts], max(values) + 1]
    bands = []
    for lo, hi in itertools.pairwise(edges):
        inside = [s for v, s in rows if lo <= v < hi]
        if inside:
            bands.append(
                {
                    "from_minor": lo,
                    "to_minor": hi,
                    "deals": len(inside),
                    "win_rate": round(sum(1 for s in inside if s == "won") / len(inside), 2),
                }
            )
    return {
        "deals": len(rows),
        "won": len(won),
        "median_won_minor": int(statistics.median(won)) if won else None,
        "won_range_minor": [won[len(won) // 4], won[(3 * len(won)) // 4]] if len(won) >= 4 else None,
        "bands": bands,
    }


async def scorecard(session: AsyncSession) -> dict[str, Any]:
    """Win rate, days from lead to deal and loss reasons (the blueprint's grading for this module)."""
    since = utcnow() - timedelta(days=90)
    # By the day it closed, so editing an old deal's notes doesn't bring it back into the count.
    ended = func.coalesce(case((Deal.status == "won", Deal.won_at), else_=Deal.lost_at), Deal.updated_at)
    closed = list(
        (await session.execute(select(Deal).where(Deal.status.in_(("won", "lost")), ended >= since))).scalars()
    )
    won = [d for d in closed if d.status == "won"]
    days = []
    for d in won:
        c = await session.get(Contact, d.contact_id) if d.contact_id else None
        start = c.created_at if c else d.created_at
        if d.won_at:
            days.append((d.won_at - start).total_seconds() / 86400)
    reasons: dict[str, int] = {}
    for d in closed:
        if d.status == "lost":
            key = (d.lost_reason or "not logged").strip().lower()[:80]
            reasons[key] = reasons.get(key, 0) + 1
    return {
        "window_days": 90,
        "closed": len(closed),
        "win_rate": round(len(won) / len(closed), 2) if closed else None,
        "days_lead_to_deal": round(statistics.median(days), 1) if days else None,
        "loss_reasons": dict(sorted(reasons.items(), key=lambda x: -x[1])),
    }


# ---------------------------------------------------------------- partners


async def add_partner(session: AsyncSession, business: Business, **fields: Any) -> Partner:
    if not 0 <= int(fields.get("commission_bp", 1000)) <= 5000:
        raise ValidationFailed("Commission is between 0 and 50%")
    p = Partner(business_id=business.id, code=secrets.token_hex(4), **fields)
    session.add(p)
    await session.flush()
    return p


def partner_source(p: Partner) -> str:
    return f"partner:{p.code}"


async def sent_by_partner(session: AsyncSession, partner_id: uuid.UUID, contact_id: uuid.UUID, *, on_: bool) -> Partner:
    """Say that a partner sent this person (or take it back). Their deals won from then on earn the partner's share;
    where the person came from before is kept, so taking it back restores it."""
    partner = await session.get(Partner, partner_id)
    if partner is None:
        raise NotFound("Partner not found")
    contact = await session.get(Contact, contact_id, with_for_update=True)
    if contact is None or contact.erased_at:
        raise NotFound("Contact not found")
    now = contact.source or ""
    extra = dict(contact.attributes or {})
    if on_:
        if now == partner_source(partner):
            return partner
        if now.startswith("partner:"):
            raise Conflict("Another partner already sent this person. Take that back first.")
        contact.attributes = {**extra, "source_before_partner": contact.source}
        contact.source = partner_source(partner)
    else:
        if now != partner_source(partner):
            raise Conflict("This person isn't marked as sent by this partner.")
        contact.source = extra.pop("source_before_partner", None) or "manual"
        contact.attributes = extra
    await session.flush()
    return partner


@on("gtm.deal.changed", "gtm.partner_commission", when=lambda d: d.get("status") == "won")
async def on_won(ctx: BusContext) -> dict[str, Any] | None:
    from projectx.modules.finance.service import book_bill, propose_payment

    async with ctx.services.db.tenant(ctx.business_id) as session:
        business = await session.get(Business, ctx.business_id)
        deal = await session.get(Deal, uuid.UUID(ctx.data["deal_id"]))
        if business is None or deal is None or deal.contact_id is None:
            return None
        contact = await session.get(Contact, deal.contact_id)
        source = (contact.source or "") if contact else ""
        if not source.startswith("partner:"):
            return None
        partner = await session.scalar(
            select(Partner).where(Partner.code == source.split(":", 1)[1], Partner.status == "active")
        )
        if partner is None or deal.value_minor <= 0:
            return None
        if await session.scalar(select(PartnerCommission.id).where(PartnerCommission.deal_id == deal.id)):
            return {"already": True}
        amount = deal.value_minor * partner.commission_bp // 10_000
        if amount <= 0:
            return None
        bill, created = await book_bill(
            session,
            business,
            source_key=f"partner:{deal.id}",
            supplier=partner.name,
            category="commission",
            amount_minor=amount,
            currency=deal.currency,
            due_date=today_in(business.timezone) + timedelta(days=30),
            notes=f"{partner.commission_bp / 100:g}% on {deal.title}",
        )
        session.add(
            PartnerCommission(
                business_id=business.id,
                partner_id=partner.id,
                deal_id=deal.id,
                amount_minor=amount,
                currency=deal.currency,
                bill_id=bill.id,
            )
        )
        if created:
            await propose_payment(session, business, bill, why=f"{partner.name} referred a won deal.")
        await _emit(session, business.id, "gtm.partner.commission", "deal", deal.id, "booked", amount)
        return {"commission_minor": amount}


async def partner_stats(session: AsyncSession, p: Partner) -> dict[str, Any]:
    leads = await session.scalar(select(func.count()).select_from(Contact).where(Contact.source == f"partner:{p.code}"))
    paid = await session.scalar(
        select(func.coalesce(func.sum(PartnerCommission.amount_minor), 0)).where(PartnerCommission.partner_id == p.id)
    )
    deals = await session.scalar(
        select(func.count()).select_from(PartnerCommission).where(PartnerCommission.partner_id == p.id)
    )
    return {"leads": int(leads or 0), "won_deals": int(deals or 0), "commission_minor": int(paid or 0)}


# ---------------------------------------------------------------- cycles


async def daily(services: Services, business_id: uuid.UUID) -> None:
    from projectx.spine.calendar.models import CalendarEvent

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        await check_pipeline(session, business)
        now = utcnow()
        soon = (
            await session.execute(
                select(CalendarEvent.id).where(
                    CalendarEvent.status == "scheduled",
                    CalendarEvent.contact_id.is_not(None),
                    CalendarEvent.starts_at > now,
                    CalendarEvent.starts_at <= now + timedelta(days=1),
                )
            )
        ).scalars()
        for eid in list(soon):
            await prepare(session, business, eid)
