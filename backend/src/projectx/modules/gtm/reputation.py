"""PR and reputation (blueprint §6: "press list and pitching; founder profile and speaking; reviews and ratings; crisis
watch"; graded by coverage earned, review score, enquiries from coverage).

- Press list and pitching. Journalists and their beats (personal data stays in this table). A story is matched to
  journalists whose beat fits its words; each pitch is a personal email that asks first. Coverage is logged with its
  link; enquiries from coverage are contacts whose source names that coverage.
- Founder profile and speaking. Short and long bios kept with the business; talks and calls for papers tracked, with
  a reminder before each deadline. Accepted talks go on the calendar.
- Reviews and ratings. Reviews come in from the review sites (or are added by hand). Each gets a drafted reply that
  asks first, since it's public; low scores also tell the founder. Happy customers (a finished project, a finished
  onboarding) are asked for a review, at most once a quarter each. The review score is the 90-day average.
- Crisis watch. Every hour: unhappy reviews, unhappy tickets and unhappy mentions in the last day are compared with the
  usual day. A spike opens an incident, tells the founder, and pauses scheduled posting on every account (undo
  resumes it) so nothing cheerful goes out in the middle of it.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Float, Index, Integer, SmallInteger, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.kernel.words import count
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact

AGENT = Actor.agent("gtm.reputation")
CRISIS_FACTOR = 3.0
CRISIS_MIN = 3

SEND_PITCH = register_action(
    ActionType(
        key="gtm.send_pitch",
        module="gtm",
        pack="gtm.pr",
        title="Pitch a story to a journalist",
        yes="Approve and send",
        description="A personal email offering a story to one journalist.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        public=True,
    )
)
REPLY_REVIEW = register_action(
    ActionType(
        key="gtm.reply_review",
        module="gtm",
        pack="gtm.reviews",
        title="Reply to a review",
        yes="Approve and reply",
        description="A public reply under a customer's review.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        public=True,
    )
)
ASK_FOR_REVIEW = register_action(
    ActionType(
        key="gtm.ask_for_review",
        module="gtm",
        pack="gtm.reviews",
        title="Ask a happy customer for a review",
        yes="Approve and send",
        description="A short email with the link to the business's review page.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
    )
)


class Journalist(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_journalists"

    name: Mapped[str] = mapped_column(String(200))
    outlet: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    beats: Mapped[list[Any]] = mapped_column(default=list)
    last_pitched_at: Mapped[datetime | None]
    do_not_pitch: Mapped[bool] = mapped_column(default=False)


class Story(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_stories"

    headline: Mapped[str] = mapped_column(String(300))
    angle: Mapped[str] = mapped_column(Text)
    keywords: Mapped[list[Any]] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(10), default="open")


class Pitch(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_pitches"
    __table_args__ = (Index("uq_gtm_pitch", "business_id", "story_id", "journalist_id", unique=True),)

    story_id: Mapped[uuid.UUID]
    journalist_id: Mapped[uuid.UUID]
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | sent | covered | declined
    decision_id: Mapped[uuid.UUID | None]


class Coverage(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_coverage"

    outlet: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(String(500))
    published_on: Mapped[date] = mapped_column(Date)
    pitch_id: Mapped[uuid.UUID | None]
    ref: Mapped[str] = mapped_column(String(40))  # contacts arriving with source "coverage:<ref>" are its enquiries


class Talk(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_talks"

    event: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(500), default="")
    cfp_deadline: Mapped[date | None] = mapped_column(Date)
    event_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="idea")  # idea | applied | accepted | declined | given
    reminded: Mapped[bool] = mapped_column(default=False)


class Review(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_reviews"
    __table_args__ = (Index("uq_gtm_review_ext", "business_id", "platform", "external_id", unique=True),)

    platform: Mapped[str] = mapped_column(String(30))
    external_id: Mapped[str] = mapped_column(String(200))
    rating: Mapped[int] = mapped_column(SmallInteger)
    text: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(String(200), default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    reviewed_at: Mapped[datetime]
    reply: Mapped[str | None] = mapped_column(Text)
    replied_at: Mapped[datetime | None]
    decision_id: Mapped[uuid.UUID | None]


class ReviewAsk(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_review_asks"
    __table_args__ = (Index("ix_gtm_review_ask_contact", "business_id", "contact_id"),)

    contact_id: Mapped[uuid.UUID]
    reason: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | sent
    decision_id: Mapped[uuid.UUID | None]


class Crisis(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_crises"

    detected_at: Mapped[datetime]
    signals: Mapped[dict[str, Any]] = mapped_column(default=dict)
    baseline: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | resolved
    resolved_at: Mapped[datetime | None]
    paused_accounts: Mapped[int] = mapped_column(Integer, default=0)


class RepEvent(EventData):
    ref_id: str
    status: str
    rating: int | None = None


for _k, _d in (
    ("gtm.pitch.sent", "A story was pitched to a journalist"),
    ("gtm.coverage.logged", "Press coverage was logged"),
    ("gtm.talk.accepted", "A speaking slot was accepted"),
    ("gtm.review.received", "A customer review came in"),
    ("gtm.review.replied", "A reply was posted under a review"),
    ("gtm.review.asked", "A happy customer was asked for a review"),
    ("gtm.crisis.detected", "Complaints spiked well above the usual day"),
    ("gtm.crisis.resolved", "A crisis was marked over"),
):
    register_event(_k, _d, RepEvent)


def _usually(per_day: float) -> str:
    return "almost none on a usual day" if per_day < 0.5 else f"about {round(per_day)} on a usual day"


def _said(signals: dict[str, int]) -> str:
    """ "3 unhappy reviews and 1 unhappy message in the last day." """
    names = {"reviews": "unhappy review", "tickets": "unhappy support question", "mentions": "unhappy message"}
    parts = [count(n, names[k]) for k, n in signals.items() if n and k in names]
    return f"{' and '.join([', '.join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)} in the last day."


async def _emit(
    session: AsyncSession,
    business_id: uuid.UUID,
    type_: str,
    kind: str,
    ref: uuid.UUID,
    status: str,
    rating: int | None = None,
) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=AGENT,
        subject=(kind, ref),
        data={"ref_id": str(ref), "status": status, "rating": rating},
    )


def _settings(business: Business) -> dict[str, Any]:
    return dict((business.settings or {}).get("reputation") or {})


# ---------------------------------------------------------------- press


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}", text.lower()))


async def pitch_story(session: AsyncSession, business: Business, story: Story, *, limit: int = 10) -> list[Pitch]:
    """Match the story to journalists by beat and draft one personal pitch each (each asks first)."""
    words = _words(f"{story.headline} {story.angle} {' '.join(map(str, story.keywords))}")
    since = utcnow() - timedelta(days=30)
    candidates = []
    for j in (await session.execute(select(Journalist).where(Journalist.do_not_pitch.is_(False)))).scalars():
        if j.last_pitched_at and j.last_pitched_at > since:
            continue  # once a month at most
        overlap = len(words & _words(" ".join(map(str, j.beats))))
        if overlap:
            candidates.append((overlap, j))
    candidates.sort(key=lambda x: -x[0])
    made = []
    for _, j in candidates[:limit]:
        if await session.scalar(select(Pitch.id).where(Pitch.story_id == story.id, Pitch.journalist_id == j.id)):
            continue
        first = j.name.split()[0] if j.name else "there"
        body = (
            f"Hi {first},\n\nI read your work on {', '.join(map(str, j.beats[:2]))} at {j.outlet}. "
            f"I think this could interest your readers: {story.headline}.\n\n{story.angle}\n\n"
            f"Happy to share numbers, a founder interview or pictures. Would it be useful?\n\n"
            f"Best,\n{business.name}\n"
        )
        p = Pitch(business_id=business.id, story_id=story.id, journalist_id=j.id, body=body)
        session.add(p)
        await session.flush()
        res = await decisions.propose(
            session,
            business.id,
            decisions.Proposal(
                action_type=SEND_PITCH.key,
                title=f"Pitch “{story.headline[:80]}” to {j.name} ({j.outlet})",
                summary=body,  # the words that go out, so nobody says yes to an email they can't see
                payload={"pitch_id": str(p.id)},
                preview={"body": body},
                why_now="The story matches their beat.",
                if_no="This journalist isn't pitched.",
                subject=("pitch", p.id),
                requested_by="pack:gtm.pr",
                priority=50,
            ),
        )
        p.decision_id = res.decision_id
        made.append(p)
    return made


@executor(SEND_PITCH.key)
async def _send_pitch(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        p = await session.get(Pitch, uuid.UUID(ctx.payload["pitch_id"]), with_for_update=True)
        if p is None:
            raise NotFound("Pitch not found")
        if p.status != "draft":
            return ExecutionResult(data={"pitch_id": str(p.id), "already": p.status})
        j = await session.get(Journalist, p.journalist_id, with_for_update=True)
        story = await session.get(Story, p.story_id)
        business = await session.get(Business, ctx.business_id)
        if j is None or story is None or business is None:
            raise NotFound("Pitch is missing its journalist or story")
        body = str(ctx.payload.get("body") or p.body)
        await queue_email(
            session,
            to=j.email,
            subject=story.headline[:200],
            text=body,
            html=body.replace("\n", "<br>"),
            business_id=business.id,
            agent=True,
        )
        p.status, p.body, j.last_pitched_at = "sent", body, utcnow()
        await _emit(session, business.id, "gtm.pitch.sent", "pitch", p.id, "sent")
        return ExecutionResult(data={"pitch_id": str(p.id)}, summary=f"Pitched {j.outlet}.")


async def log_coverage(session: AsyncSession, business: Business, **fields: Any) -> Coverage:
    c = Coverage(business_id=business.id, ref=uuid.uuid4().hex[:10], **fields)
    session.add(c)
    if c.pitch_id:
        p = await session.get(Pitch, c.pitch_id, with_for_update=True)
        if p is not None:
            p.status = "covered"
    await session.flush()
    await _emit(session, business.id, "gtm.coverage.logged", "coverage", c.id, "logged")
    return c


async def coverage_enquiries(session: AsyncSession, c: Coverage) -> int:
    return int(
        await session.scalar(select(func.count()).select_from(Contact).where(Contact.source == f"coverage:{c.ref}"))
        or 0
    )


# ---------------------------------------------------------------- speaking


def bios(business: Business) -> dict[str, str]:
    founder = _settings(business).get("founder") or {}
    name = founder.get("name") or "The founder"
    role = founder.get("role") or "founder"
    about = (business.description or "").strip()
    short = f"{name} is the {role} of {business.name}." + (f" {about.split('.')[0]}." if about else "")
    long = (
        short
        + (f" {founder.get('story')}" if founder.get("story") else "")
        + (f" Topics: {', '.join(founder.get('topics', []))}." if founder.get("topics") else "")
    )
    return {"short": short[:400], "long": long[:2000]}


async def speaking_daily(session: AsyncSession, business: Business, today: date) -> int:
    from projectx.spine.notifications.service import notify

    n = 0
    due = (
        await session.execute(
            select(Talk)
            .where(
                Talk.status == "idea",
                Talk.reminded.is_(False),
                Talk.cfp_deadline.is_not(None),
                Talk.cfp_deadline <= today + timedelta(days=14),
                Talk.cfp_deadline >= today,
            )
            .with_for_update()
        )
    ).scalars()
    for t in due:
        assert t.cfp_deadline is not None
        await notify(
            session,
            business.id,
            kind="gtm.cfp_due",
            title=f"Talk proposal for {t.event} is due {t.cfp_deadline:%d %b}",
            body=bios(business)["short"],
            link="/gtm/speaking",
            subject=("talk", t.id),
        )
        t.reminded = True
        n += 1
    return n


async def _talk_reminders(session: AsyncSession, talk_id: uuid.UUID) -> list[Any]:
    from projectx.spine.calendar.models import Reminder

    return list(await session.scalars(select(Reminder).where(Reminder.dedupe_key == f"talk:{talk_id}")))


async def edit_talk(
    session: AsyncSession,
    business: Business,
    talk_id: uuid.UUID,
    *,
    event: str,
    url: str,
    cfp_deadline: date | None,
    event_date: date | None,
) -> Talk:
    t = await session.get(Talk, talk_id, with_for_update=True)
    if t is None:
        raise NotFound("Talk not found")
    if cfp_deadline != t.cfp_deadline:
        t.reminded = False
    changed = (event, event_date) != (t.event, t.event_date)
    t.event, t.url, t.cfp_deadline, t.event_date = event, url, cfp_deadline, event_date
    if changed and t.status == "accepted":  # its place on the calendar moves with it
        for r in await _talk_reminders(session, t.id):
            await session.delete(r)
        await session.flush()
        await talk_status(session, business, t.id, t.status)
    return t


async def remove_talk(session: AsyncSession, talk_id: uuid.UUID) -> None:
    t = await session.get(Talk, talk_id, with_for_update=True)
    if t is None:
        raise NotFound("Talk not found")
    for r in await _talk_reminders(session, t.id):
        await session.delete(r)
    await session.delete(t)


async def talk_status(
    session: AsyncSession, business: Business, talk_id: uuid.UUID, status: str, event_date: date | None = None
) -> Talk:
    from projectx.kernel.time import zone
    from projectx.spine.calendar.service import add_reminder

    t = await session.get(Talk, talk_id, with_for_update=True)
    if t is None:
        raise NotFound("Talk not found")
    before, t.status, t.event_date = t.status, status, event_date or t.event_date
    if status == "accepted":
        if before != "accepted":
            await _emit(session, business.id, "gtm.talk.accepted", "talk", t.id, "accepted")
        if t.event_date and t.event_date >= today_in(business.timezone):
            await add_reminder(
                session,
                business,
                title=f"Speaking at {t.event}",
                due_at=datetime.combine(
                    t.event_date, datetime.min.time().replace(hour=9), tzinfo=zone(business.timezone)
                ),
                kind="task",
                all_day=True,
                notify_before_minutes=[7 * 1440, 1440],
                source="agent",
                dedupe_key=f"talk:{t.id}",
                actor=AGENT,
            )
    return t


# ---------------------------------------------------------------- reviews


def draft_reply(business: Business, r: Review) -> str:
    who = r.author.split()[0] if r.author else ""  # many sites don't show a name
    if r.rating >= 4:
        return f"Thank you{who and f', {who}'}! We're glad it worked for you. — {business.name}"
    if r.rating == 3:
        return (
            f"Thanks for the honest review{who and f', {who}'}. We'd love to hear what would have made it better: "
            f"please write to us. — {business.name}"
        )
    return (
        f"{f'{who}, we' if who else 'We'}'re sorry this wasn't good enough. We'd like to put it right: "
        f"please write to us so we can look into it properly. — {business.name}"
    )


async def propose_reply(session: AsyncSession, business: Business, r: Review, text: str | None = None) -> None:
    """Put a public answer to a review on a card: the drafted one, or the founder's own words."""
    text = text or draft_reply(business, r)
    said = r.text or f"{count(r.rating, 'star')}, without any words."
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=REPLY_REVIEW.key,
            title=f"Reply to a {r.rating}-star review on {r.platform}",
            summary=r.text[:300],
            payload={"review_id": str(r.id), "text": text},
            preview={"incoming": said, "reply": text},
            why_now="Replies show other customers someone is listening.",
            if_no="The review stays unanswered.",
            subject=("review", r.id),
            requested_by="pack:gtm.reviews",
            priority=20 if r.rating <= 2 else 60,
        ),
    )
    r.decision_id = res.decision_id


async def answer_review(session: AsyncSession, business: Business, review_id: uuid.UUID, text: str | None) -> Review:
    """Ask again for a review whose answer was turned down, with the founder's words or a fresh draft."""
    r = await session.get(Review, review_id, with_for_update=True)
    if r is None:
        raise NotFound("Review not found")
    if r.reply or r.replied_at:
        raise Conflict("This review already has an answer")
    card = await session.get(Decision, r.decision_id) if r.decision_id else None
    if card is not None and card.status in ("pending", "approved", "executing"):
        raise Conflict("An answer to this review is already waiting for a yes, or on its way")
    await propose_reply(session, business, r, text)
    return r


async def answer_pasted(session: AsyncSession, business_id: uuid.UUID, review_id: uuid.UUID) -> Review:
    """Where we can't post for them, a person pastes the approved answer and says so."""
    r = await session.get(Review, review_id, with_for_update=True)
    if r is None:
        raise NotFound("Review not found")
    if not r.reply:
        raise Conflict("There is no approved answer to paste yet")
    if r.replied_at is None:
        r.replied_at = utcnow()
        await _emit(session, business_id, "gtm.review.replied", "review", r.id, "pasted", r.rating)
    return r


async def add_review(session: AsyncSession, business: Business, **fields: Any) -> tuple[Review, bool]:
    from projectx.spine.notifications.service import notify

    if not 1 <= int(fields["rating"]) <= 5:
        raise ValidationFailed("Ratings are 1 to 5")
    if not fields.get("external_id"):  # typed in by hand: the same words twice are the same review
        said = [str(fields.get(k) or "") for k in ("author", "rating", "text")]
        if not said[2]:  # a rating without words is told apart by its day
            said.append(f"{fields.get('reviewed_at') or utcnow():%Y-%m-%d}")
        fields["external_id"] = "typed:" + hashlib.sha256("|".join(said).encode()).hexdigest()[:40]
    found = await session.scalar(
        select(Review).where(Review.platform == fields["platform"], Review.external_id == fields["external_id"])
    )
    if found is not None:
        return found, False
    r = Review(business_id=business.id, reviewed_at=fields.pop("reviewed_at", None) or utcnow(), **fields)
    session.add(r)
    await session.flush()
    await _emit(session, business.id, "gtm.review.received", "review", r.id, r.platform, r.rating)
    await propose_reply(session, business, r)
    if r.rating <= 2:
        await notify(
            session,
            business.id,
            kind="gtm.bad_review",
            level="warning",
            title=f"A {r.rating}-star review on {r.platform}",
            body=r.text[:300],
            link="/gtm/reviews",
            subject=("review", r.id),
        )
    return r, True


REVIEW_POSTERS: dict[str, Any] = {}  # platform -> async (services, business_id, review, text) -> None; connectors add


@executor(REPLY_REVIEW.key)
async def _reply_review(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        r = await session.get(Review, uuid.UUID(ctx.payload["review_id"]), with_for_update=True)
        if r is None:
            raise NotFound("Review not found")
        if r.replied_at:
            return ExecutionResult(data={"review_id": str(r.id), "already": True})
        text = str(ctx.payload["text"])[:2000]
        poster = REVIEW_POSTERS.get(r.platform)
        posted = False
        if poster is not None:
            await poster(ctx.services, ctx.business_id, r, text)
            posted = True
        r.reply = text
        if posted:  # otherwise it is on the review site only once someone pastes it (answer_pasted)
            r.replied_at = utcnow()
            await _emit(session, ctx.business_id, "gtm.review.replied", "review", r.id, "posted", r.rating)
        return ExecutionResult(
            data={"review_id": str(r.id), "posted": posted},
            summary="Reply posted." if posted else f"Reply ready to paste on {r.platform} (no connection yet).",
        )


async def why_not_ask(session: AsyncSession, business: Business, contact: Contact | None) -> str | None:
    """Why this customer can't be asked for a review now, in plain words; None when they can."""
    if not _settings(business).get("review_link"):
        return "Add the link to your review page first."
    if contact is None or contact.erased_at:
        return "This customer is no longer in your records."
    if not contact.email:
        return "There is no email address for this customer."
    recent = await session.scalar(
        select(ReviewAsk.id).where(
            ReviewAsk.contact_id == contact.id, ReviewAsk.created_at > utcnow() - timedelta(days=90)
        )
    )
    return "They were asked in the last three months. Nobody is asked more often than that." if recent else None


def ask_words(business: Business, contact: Contact) -> str:
    link = _settings(business).get("review_link")
    return (
        f"Hello {contact.name or ''},\n\nThank you for working with {business.name}. If you have a minute, a short "
        f"review would help others find us: {link}\n\nThank you!\n"
    )


async def ask_for_review(
    session: AsyncSession, business: Business, contact_id: uuid.UUID, reason: str
) -> ReviewAsk | None:
    contact = await session.get(Contact, contact_id)
    if contact is None or await why_not_ask(session, business, contact):
        return None
    ask = ReviewAsk(business_id=business.id, contact_id=contact_id, reason=reason)
    session.add(ask)
    await session.flush()
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=ASK_FOR_REVIEW.key,
            title=f"Ask {contact.name or contact.email} for a review",
            summary=ask_words(business, contact),
            payload={"ask_id": str(ask.id)},
            why_now=f"They just finished: {reason}.",
            if_no="No review is asked for.",
            subject=("contact", contact_id),
            requested_by="pack:gtm.reviews",
            priority=70,
        ),
    )
    ask.decision_id = res.decision_id
    return ask


@executor(ASK_FOR_REVIEW.key)
async def _ask(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        ask = await session.get(ReviewAsk, uuid.UUID(ctx.payload["ask_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if ask is None or business is None:
            raise NotFound("Not found")
        if ask.status == "sent":
            return ExecutionResult(data={"ask_id": str(ask.id), "already": True})
        contact = await session.get(Contact, ask.contact_id)
        link = _settings(business).get("review_link")
        if contact is None or not contact.email or contact.erased_at or not link:
            raise NotFound("Nobody to ask")
        text = ask_words(business, contact)
        await queue_email(
            session,
            to=contact.email,
            subject=f"A quick favour for {business.name}?",
            text=text,
            html=text.replace("\n", "<br>"),
            business_id=business.id,
            agent=True,
        )
        ask.status = "sent"
        await _emit(session, business.id, "gtm.review.asked", "review_ask", ask.id, "sent")
        return ExecutionResult(data={"ask_id": str(ask.id)}, summary="Asked for a review.")


@on("ops.project.completed", "gtm.review_after_project", when=lambda d: bool(d.get("contact_id")))
async def on_project_done(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        business = await session.get(Business, ctx.business_id)
        if business is None:
            return None
        ask = await ask_for_review(session, business, uuid.UUID(ctx.data["contact_id"]), "a project")
        return {"asked": ask is not None}


async def review_score(session: AsyncSession, days: int = 90) -> float | None:
    avg = await session.scalar(
        select(func.avg(Review.rating)).where(Review.reviewed_at >= utcnow() - timedelta(days=days))
    )
    return round(float(avg), 2) if avg is not None else None


# ---------------------------------------------------------------- crisis watch


async def _unhappy(session: AsyncSession, since: datetime, until: datetime) -> dict[str, int]:
    from projectx.modules.gtm.models import InboxItem
    from projectx.modules.ops.models import Ticket

    reviews = await session.scalar(
        select(func.count())
        .select_from(Review)
        .where(Review.rating <= 2, Review.reviewed_at >= since, Review.reviewed_at < until)
    )
    tickets = await session.scalar(
        select(func.count())
        .select_from(Ticket)
        .where(Ticket.sentiment == "negative", Ticket.created_at >= since, Ticket.created_at < until)
    )
    mentions = await session.scalar(
        select(func.count())
        .select_from(InboxItem)
        .where(InboxItem.sentiment < -0.3, InboxItem.created_at >= since, InboxItem.created_at < until)
    )
    return {"reviews": int(reviews or 0), "tickets": int(tickets or 0), "mentions": int(mentions or 0)}


async def watch_crisis(services: Services, business_id: uuid.UUID, now: datetime) -> Crisis | None:
    from projectx.modules.gtm.models import ChannelAccount
    from projectx.spine.incidents import record
    from projectx.spine.notifications.service import notify

    async with services.db.tenant(business_id) as session:
        if await session.scalar(select(Crisis.id).where(Crisis.status == "open")):
            return None
        # What a person already called over is not a new spike: count only what came after it.
        over = await session.scalar(select(func.max(Crisis.resolved_at)))
        today = await _unhappy(session, max(now - timedelta(days=1), over or now - timedelta(days=1)), now)
        before = await _unhappy(session, now - timedelta(days=29), now - timedelta(days=1))
        total = sum(today.values())
        baseline = sum(before.values()) / 28
        if total < CRISIS_MIN or total < CRISIS_FACTOR * max(baseline, 1 / 7):
            return None
        c = Crisis(business_id=business_id, detected_at=now, signals=today, baseline=round(baseline, 2))
        session.add(c)
        await session.flush()
        await _emit(session, business_id, "gtm.crisis.detected", "crisis", c.id, "open")
        await record(
            session,
            business_id,
            kind="crisis",
            module="gtm",
            title=f"Complaints spiked: {total} in a day, against {_usually(baseline)}",
            severity=0.9,
            source=("crisis", str(c.id)),
            occurred_at=now,
        )
        accounts = list((await session.execute(select(ChannelAccount))).scalars())
        await notify(
            session,
            business_id,
            kind="gtm.crisis",
            level="warning",
            title="Complaints are spiking",
            body=_said(today) + (" Scheduled posts are held until you say otherwise." if accounts else ""),
            link="/gtm/crisis",
            subject=("crisis", c.id),
        )
        for a in accounts:
            if (a.settings or {}).get("paused"):
                continue
            await decisions.propose(
                session,
                business_id,
                decisions.Proposal(
                    action_type="gtm.pause_account",
                    title=f"Pause posting on {a.platform} during the complaint spike",
                    payload={"account_id": str(a.id), "reason": "crisis"},
                    why_now="Complaints are well above the usual day.",
                    if_no="Scheduled posts keep going out.",
                    subject=("channel_account", a.id),
                    requested_by="pack:gtm.safety",
                    priority=5,
                ),
            )
            c.paused_accounts += 1
        return c


async def resolve_crisis(session: AsyncSession, business_id: uuid.UUID, crisis_id: uuid.UUID) -> Crisis:
    c = await session.get(Crisis, crisis_id, with_for_update=True)
    if c is None:
        raise NotFound("Not found")
    if c.status != "open":
        raise Conflict("Already resolved")
    c.status, c.resolved_at = "resolved", utcnow()
    await _emit(session, business_id, "gtm.crisis.resolved", "crisis", c.id, "resolved")
    return c


@periodic("gtm.crisis_watch", every=timedelta(hours=1))
async def crisis_watch(services: Services, now: Any) -> None:
    async with services.db.session() as session:
        bids = list((await session.execute(select(Business.id).where(Business.status == "active"))).scalars())
    for bid in bids:
        await watch_crisis(services, bid, now)


async def daily(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is not None:
            await speaking_daily(session, business, today_in(business.timezone))
