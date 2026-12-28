"""Content and growth packs not covered elsewhere (blueprint §6: "podcast production; visibility in search and AI
assistants" under content and media; "events and webinars" under marketing and growth).

- Podcast. Episodes move from planned to recorded to published. Show notes and chapter titles come from the
  transcript in code (no model needed); the free default writes the notes from its first lines and the guest.
  Publishing (public, asks first) adds the episode to the business's RSS feed, which podcast apps read, and turns
  the episode into a content idea for the publisher.
- Events and webinars. A public sign-up page takes registrations (with consent) as contacts; a reminder goes out the
  day before; after the event attendance is marked and everyone who came is moved forward in the funnel, and those
  who registered but missed it get the recording.
- Visibility in search and AI assistants. The published website is checked in code: page titles and descriptions,
  one main heading, enough words, alt text, contact details, and whether the business's name appears. The platform
  serves a sitemap, robots rules that let search and AI crawlers in, an ``llms.txt`` summary for AI assistants and
  Organization structured data. The score and the fix list are kept weekly.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from email.utils import format_datetime
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy import Index, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import utcnow, zone
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact

AGENT = Actor.agent("gtm.media")

PUBLISH_EPISODE = register_action(
    ActionType(
        key="gtm.publish_episode",
        module="gtm",
        pack="gtm.podcast",
        title="Publish a podcast episode",
        yes="Approve and publish",
        description="Add the episode to the public podcast feed.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=True,
        undo="Take the episode off the feed.",
        public=True,
    )
)


class Episode(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_episodes"
    __table_args__ = (Index("uq_gtm_episode_number", "business_id", "number", unique=True),)

    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    guest: Mapped[str] = mapped_column(String(200), default="")
    audio_url: Mapped[str | None] = mapped_column(String(500))
    audio_bytes: Mapped[int | None] = mapped_column(Integer)
    duration_s: Mapped[int | None] = mapped_column(Integer)
    transcript: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    chapters: Mapped[list[Any]] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(10), default="planned")  # planned | recorded | published | pulled
    decision_id: Mapped[uuid.UUID | None]
    published_at: Mapped[datetime | None]


class MarketingEvent(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_events"
    __table_args__ = (Index("uq_gtm_event_slug", "business_id", "slug", unique=True),)

    slug: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10), default="webinar")  # webinar | in_person
    starts_at: Mapped[datetime]
    join_url: Mapped[str] = mapped_column(String(500), default="")
    recording_url: Mapped[str | None] = mapped_column(String(500))
    capacity: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | done
    reminded: Mapped[bool] = mapped_column(default=False)


class Registration(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_registrations"
    __table_args__ = (Index("uq_gtm_registration", "business_id", "event_id", "contact_id", unique=True),)

    event_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID]
    attended: Mapped[bool | None]


class VisibilityAudit(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "gtm_visibility_audits"

    score: Mapped[int] = mapped_column(Integer)
    checks: Mapped[list[Any]] = mapped_column(default=list)


class MediaEvent(EventData):
    ref_id: str
    status: str
    count: int | None = None


for _k, _d in (
    ("gtm.podcast.published", "A podcast episode went on the feed"),
    ("gtm.event.registered", "Someone signed up for an event or webinar"),
    ("gtm.event.attended", "An event finished and attendance was recorded"),
    ("gtm.visibility.audited", "The website was checked for search and AI visibility"),
):
    register_event(_k, _d, MediaEvent)


async def _emit(
    session: AsyncSession,
    business_id: uuid.UUID,
    type_: str,
    kind: str,
    ref: uuid.UUID,
    status: str,
    count: int | None = None,
) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=AGENT,
        subject=(kind, ref),
        data={"ref_id": str(ref), "status": status, "count": count},
    )


# ---------------------------------------------------------------- podcast

TIMESTAMP = re.compile(r"^\[?(\d{1,2}):(\d{2})(?::(\d{2}))?\]?\s+(.*)$")


def notes_from(transcript: str, guest: str, title: str) -> tuple[str, list[dict[str, Any]]]:
    """Show notes and chapters from a transcript with optional [mm:ss] or [hh:mm:ss] marks, in code."""
    lines = [ln.strip() for ln in transcript.splitlines() if ln.strip()]
    chapters: list[dict[str, Any]] = []
    body: list[str] = []
    for ln in lines:
        m = TIMESTAMP.match(ln)
        if m:
            a, b, c, text = m.groups()
            seconds = int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)
            if text.lower().startswith(("chapter", "#")):
                chapters.append({"at": seconds, "title": text.lstrip("#").removeprefix("Chapter").strip(" :-")[:120]})
                continue
            body.append(text)
        else:
            body.append(ln)
    words = " ".join(body).split()
    summary = " ".join(words[:80]) + ("…" if len(words) > 80 else "")
    notes = f"{title}" + (f", with {guest}" if guest else "") + f".\n\n{summary}"
    if chapters:
        notes += "\n\nChapters:\n" + "\n".join(f"{c['at'] // 60:02d}:{c['at'] % 60:02d} {c['title']}" for c in chapters)
    return notes, chapters


async def record_episode(session: AsyncSession, business: Business, episode_id: uuid.UUID, **fields: Any) -> Episode:
    e = await session.get(Episode, episode_id, with_for_update=True)
    if e is None:
        raise NotFound("Episode not found")
    if e.status not in ("planned", "recorded"):
        raise Conflict(f"This episode is {e.status}")
    for k, v in fields.items():
        if v is not None:
            setattr(e, k, v)
    if e.transcript:
        e.notes, e.chapters = notes_from(e.transcript, e.guest, e.title)
    if e.audio_url:
        e.status = "recorded"
    await session.flush()
    return e


async def propose_publish(session: AsyncSession, business: Business, e: Episode) -> uuid.UUID:
    if e.status not in ("recorded", "pulled") or not e.audio_url:  # one taken off the feed can go back on
        raise ValidationFailed("Record the episode (with its audio address) first")
    card = await session.get(Decision, e.decision_id) if e.decision_id else None
    if card is not None and card.status in ("pending", "approved", "executing"):
        return card.id  # already asked: one card, not two
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=PUBLISH_EPISODE.key,
            title=f"Publish episode {e.number}: {e.title}",
            summary=e.notes or "",
            payload={"episode_id": str(e.id)},
            preview={"notes": e.notes},
            why_now="It's recorded and the notes are ready.",
            if_no="It stays off the feed.",
            subject=("episode", e.id),
            requested_by="pack:gtm.podcast",
            priority=50,
        ),
    )
    e.decision_id = res.decision_id
    return res.decision_id  # type: ignore[return-value]


async def put_out(session: AsyncSession, business_id: uuid.UUID, e: Episode) -> None:
    e.status, e.published_at = "published", utcnow()
    await _emit(session, business_id, "gtm.podcast.published", "episode", e.id, "published")


async def take_off(session: AsyncSession, episode_id: uuid.UUID) -> Episode:
    """A person takes an episode off the feed. Nobody has to agree to showing less; it can go out again later."""
    e = await session.get(Episode, episode_id, with_for_update=True)
    if e is None:
        raise NotFound("Episode not found")
    if e.status not in ("published", "pulled"):
        raise Conflict("This episode isn't out")
    e.status = "pulled"
    return e


@executor(PUBLISH_EPISODE.key)
async def _publish(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        e = await session.get(Episode, uuid.UUID(ctx.payload["episode_id"]), with_for_update=True)
        if e is None:
            raise NotFound("Episode not found")
        if e.status == "published":
            return ExecutionResult(data={"episode_id": str(e.id), "already": True})
        await put_out(session, ctx.business_id, e)
        return ExecutionResult(
            data={"episode_id": str(e.id)},
            undo_payload={"episode_id": str(e.id)},
            summary=f"Episode {e.number} is on the feed.",
        )


from projectx.spine.decisions.executors import undoer  # noqa: E402


@undoer(PUBLISH_EPISODE.key)
async def _pull(ctx: ExecutionContext) -> dict[str, Any]:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        e = await session.get(Episode, uuid.UUID((ctx.undo_payload or ctx.payload)["episode_id"]), with_for_update=True)
        if e is not None:
            e.status = "pulled"
        return {"pulled": True}


async def feed(services: Services, slug: str) -> str:
    async with services.db.session() as session:
        business = await session.scalar(select(Business).where(Business.slug == slug))
    if business is None:
        raise NotFound("Not found")
    async with services.db.tenant(business.id) as session:
        eps = list(
            (
                await session.execute(
                    select(Episode).where(Episode.status == "published").order_by(Episode.number.desc())
                )
            ).scalars()
        )
    show = (business.settings or {}).get("podcast") or {}
    items = "".join(
        "<item>"
        f"<title>{escape(e.title)}</title>"
        f'<guid isPermaLink="false">{e.id}</guid>'
        f"<pubDate>{format_datetime(e.published_at or utcnow())}</pubDate>"
        f"<description>{escape(e.notes or '')}</description>"
        f'<enclosure url="{escape(e.audio_url or "")}" length="{e.audio_bytes or 0}" type="audio/mpeg"/>'
        f"<itunes:episode>{e.number}</itunes:episode>"
        + (f"<itunes:duration>{e.duration_s}</itunes:duration>" if e.duration_s else "")
        + "</item>"
        for e in eps
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">'
        "<channel>"
        f"<title>{escape(show.get('title') or business.name)}</title>"
        f"<link>{escape(business.website or '')}</link>"
        f"<description>{escape(show.get('description') or business.description or business.name)}</description>"
        f"<language>{escape(show.get('language') or 'en')}</language>"
        f"{items}</channel></rss>"
    )


# ---------------------------------------------------------------- events and webinars


def when_words(ev: MarketingEvent, timezone: str) -> str:
    """The event's time on the business's own clock, named, since people sign up from anywhere."""
    return f"{ev.starts_at.astimezone(zone(timezone)):%d %b %Y at %H:%M} ({timezone.replace('_', ' ')} time)"


def where_words(ev: MarketingEvent) -> str:
    if not ev.join_url:
        return ""
    return f"Where: {ev.join_url}" if ev.kind == "in_person" else f"Join here: {ev.join_url}"


async def taking_sign_ups(session: AsyncSession, ev: MarketingEvent) -> str:
    """open | full | over: what a person who opens the sign-up page is told."""
    if ev.status != "open" or ev.starts_at < utcnow():
        return "over"
    if ev.capacity is not None:
        taken = await session.scalar(
            select(func.count()).select_from(Registration).where(Registration.event_id == ev.id)
        )
        if (taken or 0) >= ev.capacity:
            return "full"
    return "open"


async def public_event(services: Services, slug: str, event_slug: str) -> dict[str, Any]:
    """What the sign-up page shows. The link to join is only in the email people get after signing up."""
    async with services.db.session() as session:
        business = await session.scalar(select(Business).where(Business.slug == slug))
    if business is None:
        raise NotFound("Not found")
    async with services.db.tenant(business.id) as session:
        ev = await session.scalar(select(MarketingEvent).where(MarketingEvent.slug == event_slug))
        if ev is None:
            raise NotFound("Not found")
        return {
            "from": business.name,
            "title": ev.title,
            "kind": ev.kind,
            "starts_at": ev.starts_at.isoformat(),
            "timezone": business.timezone,
            "place": ev.join_url if ev.kind == "in_person" else "",
            "state": await taking_sign_ups(session, ev),
        }


async def register(
    services: Services, slug: str, event_slug: str, *, name: str, email: str, consent: bool
) -> dict[str, Any]:
    if not consent:
        raise ValidationFailed("Please agree to hear from us about this event")
    async with services.db.session() as session:
        business = await session.scalar(select(Business).where(Business.slug == slug))
    if business is None:
        raise NotFound("Not found")
    bid = business.id
    async with services.db.tenant(bid) as session:
        ev = await session.scalar(select(MarketingEvent).where(MarketingEvent.slug == event_slug))
        state = await taking_sign_ups(session, ev) if ev is not None else "over"
        if ev is None or state == "over":
            raise NotFound("This event isn't taking sign-ups")
        if state == "full":
            raise Conflict("This event is full")
        email = email.strip().lower()
        contact = await session.scalar(select(Contact).where(Contact.email == email))
        if contact is None:
            contact = Contact(business_id=bid, email=email, name=name[:200], stage="lead", source=f"event:{ev.slug}")
            session.add(contact)
            await session.flush()
        exists = await session.scalar(
            select(Registration.id).where(Registration.event_id == ev.id, Registration.contact_id == contact.id)
        )
        if exists is None:
            session.add(Registration(business_id=bid, event_id=ev.id, contact_id=contact.id))
            await session.flush()
            await _emit(session, bid, "gtm.event.registered", "marketing_event", ev.id, "registered")
            text = f"You're registered for {ev.title} on {when_words(ev, business.timezone)}.\n" + (
                f"{where}\n" if (where := where_words(ev)) else ""
            )
            await queue_email(
                session,
                to=email,
                subject=f"You're in: {ev.title}",
                text=text,
                html=text.replace("\n", "<br>"),
                business_id=bid,
            )
        return {"registered": True}


async def remind(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> int:
    n = 0
    timezone = await session.scalar(select(Business.timezone).where(Business.id == business_id)) or "UTC"
    soon = (
        await session.execute(
            select(MarketingEvent)
            .where(
                MarketingEvent.status == "open",
                MarketingEvent.reminded.is_(False),
                MarketingEvent.starts_at <= now + timedelta(days=1),
                MarketingEvent.starts_at > now,
            )
            .with_for_update()
        )
    ).scalars()
    for ev in soon:
        regs = (await session.execute(select(Registration).where(Registration.event_id == ev.id))).scalars()
        for r in regs:
            c = await session.get(Contact, r.contact_id)
            if c and c.email and not c.erased_at:
                text = f"Reminder: {ev.title} starts {when_words(ev, timezone)}." + (
                    f"\n{where}" if (where := where_words(ev)) else ""
                )
                await queue_email(
                    session,
                    to=c.email,
                    subject=f"Tomorrow: {ev.title}",
                    text=text,
                    html=text.replace("\n", "<br>"),
                    business_id=business_id,
                )
                n += 1
        ev.reminded = True
    return n


async def mark_attendance(
    session: AsyncSession,
    business_id: uuid.UUID,
    event_id: uuid.UUID,
    attended_emails: list[str],
    recording_url: str | None,
) -> dict[str, int]:
    ev = await session.get(MarketingEvent, event_id, with_for_update=True)
    if ev is None:
        raise NotFound("Event not found")
    came = {e.strip().lower() for e in attended_emails}
    fresh = bool(recording_url) and recording_url != ev.recording_url  # saving twice never emails twice
    ev.status, ev.recording_url = "done", recording_url or ev.recording_url
    counts = {"attended": 0, "missed": 0}
    for r in (
        await session.execute(select(Registration).where(Registration.event_id == ev.id).with_for_update())
    ).scalars():
        c = await session.get(Contact, r.contact_id)
        r.attended = bool(c and c.email and c.email.lower() in came)
        counts["attended" if r.attended else "missed"] += 1
        if c and r.attended and c.stage == "lead":
            c.stage = "mql"  # they showed up: warmer than a lead
        if c and not r.attended and fresh and c.email and not c.erased_at:
            text = f"Sorry we missed you at {ev.title}. Here's the recording: {ev.recording_url}"
            await queue_email(
                session, to=c.email, subject=f"The recording: {ev.title}", text=text, html=text, business_id=business_id
            )
    await _emit(session, business_id, "gtm.event.attended", "marketing_event", ev.id, "done", counts["attended"])
    return counts


# ---------------------------------------------------------------- search and AI visibility


def _site_text(page: dict[str, Any]) -> str:
    parts = []
    for s in page.get("sections") or []:
        for key in ("title", "text", "subtitle"):
            if isinstance(s.get(key), str):
                parts.append(s[key])
        for item in s.get("items") or []:
            if isinstance(item, dict):
                parts += [str(v) for v in item.values() if isinstance(v, str)]
            elif isinstance(item, str):
                parts.append(item)
    return " ".join(parts)


async def audit(session: AsyncSession, business: Business) -> VisibilityAudit:
    from projectx.modules.product.models import Site

    site = await session.scalar(select(Site).where(Site.status == "published").limit(1))
    checks: list[dict[str, Any]] = []

    def add(key: str, ok: bool, fix: str) -> None:
        checks.append({"check": key, "ok": ok, "fix": None if ok else fix})

    if site is None or not site.published:
        add("published_site", False, "Publish the website so search engines and assistants can read it.")
    else:
        pages = list(site.published.get("pages") or [])
        add("published_site", True, "")
        titles = [str(p.get("title") or "") for p in pages]
        add("page_titles", all(3 <= len(t) <= 60 for t in titles), "Give every page a title of 3 to 60 characters.")
        add("unique_titles", len(set(titles)) == len(titles), "Make every page title different.")
        descriptions = [str(p.get("description") or "") for p in pages]
        add(
            "descriptions",
            all(50 <= len(d) <= 160 for d in descriptions),
            "Write a 50 to 160 character description for every page.",
        )
        heroes = [sum(1 for s in p.get("sections") or [] if s.get("type") == "hero") for p in pages]
        add("one_main_heading", (heroes[0] if heroes else 0) == 1, "Give the home page exactly one main heading.")
        texts = [_site_text(p) for p in pages]
        add(
            "enough_words",
            sum(len(t.split()) for t in texts) >= 300,
            "Write at least 300 words across the site so it can be understood.",
        )
        add(
            "name_on_site",
            any(business.name.lower() in t.lower() for t in texts),
            "Use the business's name in the site's text.",
        )
        images = [i for p in pages for s in p.get("sections") or [] for i in (s.get("images") or [])]
        add("alt_text", all(isinstance(i, dict) and i.get("alt") for i in images), "Describe every image (alt text).")
        contact = site.published.get("settings") or {}
        add(
            "contact_details",
            bool(contact.get("email") or contact.get("phone")),
            "Show an email or phone number so people and assistants can reach you.",
        )
    add(
        "description_set",
        bool(business.description and len(business.description) >= 50),
        "Describe your business in at least 50 characters, so assistants know what you do.",
    )
    score = round(100 * sum(c["ok"] for c in checks) / len(checks))
    row = VisibilityAudit(business_id=business.id, score=score, checks=checks)
    session.add(row)
    await session.flush()
    await _emit(session, business.id, "gtm.visibility.audited", "visibility_audit", row.id, "audited", score)
    return row


async def _site_for(services: Services, slug: str) -> tuple[Business, Any]:
    from projectx.modules.product.models import Site

    async with services.db.session() as session:
        business = await session.scalar(select(Business).where(Business.slug == slug))
    if business is None:
        raise NotFound("Not found")
    async with services.db.tenant(business.id) as session:
        site = await session.scalar(select(Site).where(Site.status == "published").limit(1))
    return business, site


async def sitemap(services: Services, slug: str) -> str:
    business, site = await _site_for(services, slug)
    base = f"{services.settings.base_url}/s/{business.slug}"
    pages = list((site.published or {}).get("pages") or []) if site else []
    urls = "".join(
        f"<url><loc>{escape(base if p.get('slug') == 'home' else base + '/' + str(p.get('slug')))}</loc></url>"
        for p in pages
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'


def robots(base_url: str, slug: str) -> str:
    return (
        "User-agent: *\nAllow: /\n\n"
        "# Search and AI assistants are welcome to read this site.\n"
        "User-agent: GPTBot\nAllow: /\nUser-agent: ClaudeBot\nAllow: /\nUser-agent: PerplexityBot\nAllow: /\n\n"
        f"Sitemap: {base_url}/api/v1/public/visibility/{slug}/sitemap.xml\n"
    )


async def llms_txt(services: Services, slug: str) -> str:
    business, site = await _site_for(services, slug)
    base = f"{services.settings.base_url}/s/{business.slug}"
    pages = list((site.published or {}).get("pages") or []) if site else []
    lines = [f"# {business.name}", "", f"> {(business.description or business.name).strip()[:500]}", ""]
    if business.website:
        lines += [f"Website: {business.website}", ""]
    if pages:
        lines.append("## Pages")
        for p in pages:
            url = base if p.get("slug") == "home" else f"{base}/{p.get('slug')}"
            lines.append(f"- [{p.get('title')}]({url})")
    return "\n".join(lines) + "\n"


async def structured_data(services: Services, slug: str) -> dict[str, Any]:
    business, site = await _site_for(services, slug)
    contact = (site.settings if site else {}) or {}
    data: dict[str, Any] = {"@context": "https://schema.org", "@type": "Organization", "name": business.name}
    if business.website:
        data["url"] = business.website
    if business.description:
        data["description"] = business.description[:500]
    if contact.get("email"):
        data["email"] = contact["email"]
    if contact.get("phone"):
        data["telephone"] = contact["phone"]
    return data


async def daily(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        await remind(session, business_id, utcnow())


async def weekly(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is not None:
            await audit(session, business)


# ---------------------------------------------------------------- style guide


def style_guide(business: Business, book: Any) -> str:
    """The approved brand book as a style guide someone else (a designer, a freelancer) can follow."""
    voice = book.voice or {}
    visual = book.visual or {}
    lines = [f"# {business.name} style guide", "", f"Version {book.version}.", "", book.summary or "", ""]
    if voice:
        lines += ["## Voice", ""]
        if voice.get("tone"):
            lines.append(f"Tone: {', '.join(voice['tone'])}.")
        if voice.get("personality"):
            lines.append(str(voice["personality"]))
        if voice.get("reading_level"):
            lines.append(f"Reading level: {voice['reading_level']}.")
        if voice.get("emoji_policy"):
            lines.append(f"Emoji: {voice['emoji_policy']}.")
        if voice.get("vocabulary_use"):
            lines.append(f"Words we use: {', '.join(voice['vocabulary_use'])}.")
        if voice.get("vocabulary_avoid"):
            lines.append(f"Words we avoid: {', '.join(voice['vocabulary_avoid'])}.")
        for s in voice.get("sample_lines") or []:
            lines.append(f"> {s}")
        lines.append("")
    colors = visual.get("colors") or []
    if colors:
        lines += ["## Colours", ""] + [f"- {c.get('name')}: {c.get('hex')} ({c.get('role')})" for c in colors] + [""]
    for key in ("fonts", "logo_rules", "imagery"):
        if visual.get(key):
            lines += [f"## {key.replace('_', ' ').capitalize()}", "", str(visual[key]), ""]
    if book.do_list:
        lines += ["## Do", ""] + [f"- {x}" for x in book.do_list] + [""]
    if book.dont_list:
        lines += ["## Don't", ""] + [f"- {x}" for x in book.dont_list] + [""]
    if book.banned_words:
        lines += ["## Never write", "", ", ".join(book.banned_words), ""]
    if book.hashtags:
        lines += ["## Hashtags", "", " ".join(book.hashtags), ""]
    return "\n".join(lines).strip() + "\n"
