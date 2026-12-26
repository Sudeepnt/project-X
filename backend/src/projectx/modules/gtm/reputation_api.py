"""PR, reviews, crisis watch, speaking, podcast, events, search/AI visibility and the style guide."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.errors import Conflict, NotFound
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.modules.gtm import (
    media,
    reputation,
    reputation_by_hand,  # noqa: F401  (listens for work a person did by hand)
)
from projectx.modules.gtm import reputation_views as views
from projectx.modules.gtm.brand.service import current_book
from projectx.spine.decisions.models import Decision
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact

router = APIRouter(prefix="/api/v1/b/{business_id}/gtm", tags=["gtm: reputation"])
public_router = APIRouter(prefix="/api/v1/public", tags=["public"])


async def _business(ctx: Any) -> Business:
    business: Business | None = await ctx.session.get(Business, ctx.business_id)
    if business is None:
        raise NotFound("Business not found")
    return business


# ---------------------------------------------------------------- what the rest leans on


class FounderIn(BaseModel):
    name: str = Field(default="", max_length=120)
    role: str = Field(default="", max_length=120)
    story: str = Field(default="", max_length=1500)
    topics: list[str] = Field(default_factory=list, max_length=12)


class ShowIn(BaseModel):
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=1000)
    language: str = Field(default="en", pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$", max_length=20)


class ReputationSettingsIn(BaseModel):
    review_link: str | None = Field(default=None, pattern=r"^$|^https?://[^\s]+$", max_length=500)
    founder: FounderIn | None = None
    podcast: ShowIn | None = None


def _settings_view(business: Business) -> dict[str, Any]:
    own = dict((business.settings or {}).get("reputation") or {})
    show = dict((business.settings or {}).get("podcast") or {})
    return {
        "review_link": own.get("review_link") or "",
        "founder": FounderIn.model_validate(own.get("founder") or {}).model_dump(),
        "podcast": ShowIn.model_validate(show).model_dump(),
    }


@router.get("/reputation/settings")
async def reputation_settings(ctx: BusinessDep) -> dict[str, Any]:
    """The review page customers are sent to, who speaks for the business, and the podcast's name."""
    return _settings_view(await _business(ctx))


@router.patch("/reputation/settings")
async def set_reputation_settings(body: ReputationSettingsIn, ctx: EditorDep) -> dict[str, Any]:
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    if business is None:
        raise NotFound("Business not found")
    settings = dict(business.settings or {})
    own = dict(settings.get("reputation") or {})
    if body.review_link is not None:
        own["review_link"] = body.review_link
    if body.founder is not None:
        own["founder"] = body.founder.model_dump()
    settings["reputation"] = own
    if body.podcast is not None:
        settings["podcast"] = {**(settings.get("podcast") or {}), **body.podcast.model_dump()}
    business.settings = settings
    return _settings_view(business)


@router.get("/reputation/find/{record_id}")
async def find_record(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """A link carries only an id: say what it is, so the screen can open the right thing."""
    found = await views.kind_of(ctx.session, record_id)
    if found is None:
        raise NotFound("Nothing here has that address")
    return {"kind": found[0], "id": str(found[1])}


# ---------------------------------------------------------------- press


class JournalistIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    outlet: str = Field(min_length=1, max_length=200)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    beats: list[str] = Field(default_factory=list, max_length=20)


@router.post("/press/journalists", status_code=201)
async def add_journalist(body: JournalistIn, ctx: EditorDep) -> dict[str, Any]:
    await _new_address(ctx, body.email)
    j = reputation.Journalist(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(j)
    await ctx.session.flush()
    return {"id": str(j.id)}


@router.get("/press/journalists")
async def journalists(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(reputation.Journalist).order_by(reputation.Journalist.name))).scalars()
    return {"items": [views.journalist_view(j) for j in rows]}


async def _new_address(ctx: Any, email: str, keep: uuid.UUID | None = None) -> None:
    """One person once, or a story would reach them twice."""
    same = select(reputation.Journalist.id).where(func.lower(reputation.Journalist.email) == email.lower())
    if keep:
        same = same.where(reputation.Journalist.id != keep)
    if await ctx.session.scalar(same.limit(1)):
        raise Conflict("Someone with this email address is already on your list")


class JournalistPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    outlet: str | None = Field(default=None, min_length=1, max_length=200)
    email: str | None = Field(default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    beats: list[str] | None = Field(default=None, max_length=20)
    do_not_pitch: bool | None = None


@router.patch("/press/journalists/{journalist_id}")
async def edit_journalist(journalist_id: uuid.UUID, body: JournalistPatch, ctx: EditorDep) -> dict[str, Any]:
    j = await ctx.session.get(reputation.Journalist, journalist_id, with_for_update=True)
    if j is None:
        raise NotFound("Journalist not found")
    if body.email:
        await _new_address(ctx, body.email, keep=j.id)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(j, key, value)
    return views.journalist_view(j)


@router.delete("/press/journalists/{journalist_id}", status_code=204)
async def remove_journalist(journalist_id: uuid.UUID, ctx: EditorDep) -> None:
    j = await ctx.session.get(reputation.Journalist, journalist_id, with_for_update=True)
    if j is None:
        raise NotFound("Journalist not found")
    pitched = select(reputation.Pitch.id).where(reputation.Pitch.journalist_id == j.id)
    if await ctx.session.scalar(pitched.limit(1)):
        raise Conflict("A story was offered to them, so they stay on your list. You can leave them alone instead.")
    await ctx.session.delete(j)


class StoryIn(BaseModel):
    headline: str = Field(min_length=5, max_length=300)
    angle: str = Field(min_length=10, max_length=4000)
    keywords: list[str] = Field(default_factory=list, max_length=20)


@router.post("/press/stories", status_code=201)
async def add_story(body: StoryIn, ctx: EditorDep) -> dict[str, Any]:
    business = await _business(ctx)
    s = reputation.Story(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(s)
    await ctx.session.flush()
    pitches = await reputation.pitch_story(ctx.session, business, s)
    return {
        "id": str(s.id),
        "pitches": [
            {"id": str(p.id), "journalist_id": str(p.journalist_id), "decision_id": str(p.decision_id)} for p in pitches
        ],
    }


@router.get("/press/stories")
async def stories(ctx: BusinessDep) -> dict[str, Any]:
    """Every story with who it was offered to and where each email stands."""
    rows = list(
        (await ctx.session.execute(select(reputation.Story).order_by(reputation.Story.created_at.desc()))).scalars()
    )
    return {"items": await views.stories_view(ctx.session, rows)}


@router.post("/press/stories/{story_id}/pitch")
async def pitch_again(story_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """Look again for journalists who fit, after adding some; nobody gets the same story twice."""
    s = await ctx.session.get(reputation.Story, story_id, with_for_update=True)
    if s is None:
        raise NotFound("Story not found")
    made = await reputation.pitch_story(ctx.session, await _business(ctx), s)
    return {**(await views.stories_view(ctx.session, [s]))[0], "added": len(made)}


class CoverageIn(BaseModel):
    outlet: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(pattern=r"^https?://", max_length=500)
    published_on: date
    pitch_id: uuid.UUID | None = None


@router.post("/press/coverage", status_code=201)
async def add_coverage(body: CoverageIn, ctx: EditorDep) -> dict[str, Any]:
    c = await reputation.log_coverage(ctx.session, await _business(ctx), **body.model_dump())
    return {"id": str(c.id), "ref": c.ref, "tracking_source": f"coverage:{c.ref}"}


@router.get("/press/coverage")
async def coverage(ctx: BusinessDep) -> dict[str, Any]:
    rows = list(
        (
            await ctx.session.execute(select(reputation.Coverage).order_by(reputation.Coverage.published_on.desc()))
        ).scalars()
    )
    return {
        "items": [
            {
                "id": str(c.id),
                "outlet": c.outlet,
                "title": c.title,
                "url": c.url,
                "published_on": c.published_on.isoformat(),
                "enquiries": await reputation.coverage_enquiries(ctx.session, c),
            }
            for c in rows
        ]
    }


# ---------------------------------------------------------------- speaking


@router.get("/speaking/bios")
async def get_bios(ctx: BusinessDep) -> dict[str, str]:
    return reputation.bios(await _business(ctx))


class TalkIn(BaseModel):
    event: str = Field(min_length=2, max_length=200)
    url: str = Field(default="", max_length=500)
    cfp_deadline: date | None = None
    event_date: date | None = None


@router.post("/speaking/talks", status_code=201)
async def add_talk(body: TalkIn, ctx: EditorDep) -> dict[str, Any]:
    t = reputation.Talk(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(t)
    await ctx.session.flush()
    return {"id": str(t.id)}


@router.patch("/speaking/talks/{talk_id}")
async def edit_talk(talk_id: uuid.UUID, body: TalkIn, ctx: EditorDep) -> dict[str, Any]:
    t = await reputation.edit_talk(ctx.session, await _business(ctx), talk_id, **body.model_dump())
    return views.talk_view(t)


@router.delete("/speaking/talks/{talk_id}", status_code=204)
async def remove_talk(talk_id: uuid.UUID, ctx: EditorDep) -> None:
    await reputation.remove_talk(ctx.session, talk_id)


class TalkStatusIn(BaseModel):
    status: str = Field(pattern="^(idea|applied|accepted|declined|given)$")
    event_date: date | None = None  # often only known once they say yes


@router.post("/speaking/talks/{talk_id}/status")
async def set_talk(talk_id: uuid.UUID, body: TalkStatusIn, ctx: EditorDep) -> dict[str, Any]:
    t = await reputation.talk_status(ctx.session, await _business(ctx), talk_id, body.status, body.event_date)
    return views.talk_view(t)


@router.get("/speaking/talks")
async def talks(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(reputation.Talk).order_by(reputation.Talk.cfp_deadline))).scalars()
    return {"items": [views.talk_view(t) for t in rows]}


# ---------------------------------------------------------------- reviews


class ReviewIn(BaseModel):
    platform: str = Field(min_length=2, max_length=30)
    external_id: str | None = Field(default=None, min_length=1, max_length=200)  # none: typed in by a person
    rating: int = Field(ge=1, le=5)
    text: str = Field(default="", max_length=5000)
    author: str = Field(default="", max_length=200)
    url: str = Field(default="", max_length=500)
    reviewed_at: datetime | None = None


@router.post("/reviews", status_code=201)
async def add_review(body: ReviewIn, ctx: EditorDep) -> dict[str, Any]:
    r, new = await reputation.add_review(ctx.session, await _business(ctx), **body.model_dump())
    return {"id": str(r.id), "new": new, "decision_id": str(r.decision_id) if r.decision_id else None}


@router.get("/reviews")
async def reviews(
    ctx: BusinessDep,
    show: Literal["all", "need_you", "unhappy"] = "all",
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    n = clamp_limit(limit)
    r = reputation.Review
    stmt = select(r)
    if show == "need_you":
        stmt = stmt.where(views.needs_you())
    elif show == "unhappy":
        stmt = stmt.where(r.rating <= 2)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where((r.reviewed_at < ts) | ((r.reviewed_at == ts) & (r.id < last_id)))
    rows = list((await ctx.session.execute(stmt.order_by(r.reviewed_at.desc(), r.id.desc()).limit(n + 1))).scalars())
    held = await views.cards(ctx.session, (x.decision_id for x in rows[:n]))
    numbers = await views.review_numbers(ctx.session)
    return {
        "score_90d": numbers["average"],
        "numbers": numbers,
        "items": [views.review_view(x, held.get(x.decision_id) if x.decision_id else None) for x in rows[:n]],
        "next_cursor": encode_cursor(rows[n - 1].reviewed_at, rows[n - 1].id) if len(rows) > n else None,
    }


@router.get("/reviews/asks")
async def review_asks(ctx: BusinessDep, cursor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """Who was asked for a review, and where each request stands."""
    n = clamp_limit(limit)
    a = reputation.ReviewAsk
    stmt = select(a)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where((a.created_at < ts) | ((a.created_at == ts) & (a.id < last_id)))
    rows = list((await ctx.session.execute(stmt.order_by(a.created_at.desc(), a.id.desc()).limit(n + 1))).scalars())
    return {
        "items": await views.asked_view(ctx.session, rows[:n]),
        "next_cursor": encode_cursor(rows[n - 1].created_at, rows[n - 1].id) if len(rows) > n else None,
    }


async def _review(ctx: Any, r: reputation.Review) -> dict[str, Any]:
    card = await ctx.session.get(Decision, r.decision_id) if r.decision_id else None
    return views.review_view(r, card)


@router.get("/reviews/{review_id}")
async def one_review(review_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    r = await ctx.session.get(reputation.Review, review_id)
    if r is None:
        raise NotFound("Review not found")
    return await _review(ctx, r)


class AnswerIn(BaseModel):
    text: str | None = Field(default=None, min_length=2, max_length=2000)  # none: draft one


@router.post("/reviews/{review_id}/answer")
async def answer_review(review_id: uuid.UUID, body: AnswerIn, ctx: EditorDep) -> dict[str, Any]:
    """Put a new answer on a card after the first one was turned down. Nothing is posted without a yes."""
    return await _review(ctx, await reputation.answer_review(ctx.session, await _business(ctx), review_id, body.text))


@router.post("/reviews/{review_id}/pasted")
async def answer_pasted(review_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """The approved answer is now on the review site: a person put it there."""
    return await _review(ctx, await reputation.answer_pasted(ctx.session, ctx.business_id, review_id))


class AskIn(BaseModel):
    contact_id: uuid.UUID
    reason: str = Field(default="working with us", max_length=60)


@router.post("/reviews/ask")
async def ask_review(body: AskIn, ctx: EditorDep) -> dict[str, Any]:
    business = await _business(ctx)
    contact = await ctx.session.get(Contact, body.contact_id)
    why_not = await reputation.why_not_ask(ctx.session, business, contact)
    ask = await reputation.ask_for_review(ctx.session, business, body.contact_id, body.reason)
    return {
        "asked": ask is not None,
        "why_not": why_not if ask is None else None,
        "decision_id": str(ask.decision_id) if ask and ask.decision_id else None,
    }


# ---------------------------------------------------------------- crisis


@router.get("/crises")
async def crises(ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(select(reputation.Crisis).order_by(reputation.Crisis.detected_at.desc()))
    ).scalars()
    return {"items": [views.crisis_view(c) for c in rows]}


@router.post("/crises/{crisis_id}/resolve")
async def resolve(crisis_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    return views.crisis_view(await reputation.resolve_crisis(ctx.session, ctx.business_id, crisis_id))


# ---------------------------------------------------------------- podcast


class EpisodeIn(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    guest: str = Field(default="", max_length=200)


@router.post("/podcast/episodes", status_code=201)
async def plan_episode(body: EpisodeIn, ctx: EditorDep) -> dict[str, Any]:
    n = int(await ctx.session.scalar(select(func.coalesce(func.max(media.Episode.number), 0))) or 0) + 1
    e = media.Episode(business_id=ctx.business_id, number=n, **body.model_dump())
    ctx.session.add(e)
    await ctx.session.flush()
    return {"id": str(e.id), "number": n}


class RecordIn(BaseModel):
    audio_url: str | None = Field(default=None, pattern=r"^https://", max_length=500)
    audio_bytes: int | None = Field(default=None, ge=0)
    duration_s: int | None = Field(default=None, ge=0)
    transcript: str | None = Field(default=None, max_length=500_000)


async def _episode(ctx: Any, e: media.Episode) -> dict[str, Any]:
    return views.episode_view(e, await ctx.session.get(Decision, e.decision_id) if e.decision_id else None)


@router.post("/podcast/episodes/{episode_id}/record")
async def record(episode_id: uuid.UUID, body: RecordIn, ctx: EditorDep) -> dict[str, Any]:
    e = await media.record_episode(ctx.session, await _business(ctx), episode_id, **body.model_dump())
    return await _episode(ctx, e)


@router.post("/podcast/episodes/{episode_id}/publish")
async def publish(episode_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    e = await ctx.session.get(media.Episode, episode_id, with_for_update=True)
    if e is None:
        raise NotFound("Episode not found")
    await media.propose_publish(ctx.session, await _business(ctx), e)
    return await _episode(ctx, e)


@router.post("/podcast/episodes/{episode_id}/take-off")
async def take_off(episode_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """Off the feed again. Putting it back needs a yes, like the first time."""
    return await _episode(ctx, await media.take_off(ctx.session, episode_id))


@router.get("/podcast/episodes")
async def episodes(ctx: BusinessDep) -> dict[str, Any]:
    rows = list((await ctx.session.execute(select(media.Episode).order_by(media.Episode.number.desc()))).scalars())
    held = await views.cards(ctx.session, (e.decision_id for e in rows))
    slug = (await _business(ctx)).slug
    return {
        "feed_url": f"{ctx.services.settings.base_url}/api/v1/public/podcast/{slug}/feed.xml",
        "items": [views.episode_view(e, held.get(e.decision_id) if e.decision_id else None) for e in rows],
    }


@public_router.get("/podcast/{slug}/feed.xml", include_in_schema=False)
async def podcast_feed(slug: str, request: Request) -> Response:
    return Response(await media.feed(request.app.state.services, slug), media_type="application/rss+xml")


# ---------------------------------------------------------------- events


class EventIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]{3,80}$")
    title: str = Field(min_length=3, max_length=200)
    kind: str = Field(default="webinar", pattern="^(webinar|in_person)$")
    starts_at: datetime
    join_url: str = Field(default="", max_length=500)
    capacity: int | None = Field(default=None, ge=1)


@router.post("/events", status_code=201)
async def add_event(body: EventIn, ctx: EditorDep) -> dict[str, Any]:
    taken = select(media.MarketingEvent.id).where(media.MarketingEvent.slug == body.slug)
    if await ctx.session.scalar(taken):
        raise Conflict("Another event already has this address. Give this one a slightly different name.")
    ev = media.MarketingEvent(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(ev)
    await ctx.session.flush()
    business = await _business(ctx)
    return {
        **views.event_view(ev, _signup_url(ctx, business, ev), 0, 0),
        "signup_path": f"/api/v1/public/events/{business.slug}/{ev.slug}",
    }


def _signup_url(ctx: Any, business: Business, ev: media.MarketingEvent) -> str:
    """The page to share: anyone can sign up there without an account."""
    return f"{ctx.services.settings.web_url}/event/{business.slug}/{ev.slug}"


async def _turnout(ctx: Any, only: uuid.UUID | None = None) -> dict[uuid.UUID, tuple[int, int]]:
    reg = media.Registration
    stmt = select(reg.event_id, func.count(), func.count().filter(reg.attended.is_(True))).group_by(reg.event_id)
    if only:
        stmt = stmt.where(reg.event_id == only)
    return {event_id: (int(signed), int(came)) for event_id, signed, came in (await ctx.session.execute(stmt)).all()}


@router.get("/events")
async def events(ctx: BusinessDep) -> dict[str, Any]:
    rows = list(
        (await ctx.session.execute(select(media.MarketingEvent).order_by(media.MarketingEvent.starts_at))).scalars()
    )
    business, turnout = await _business(ctx), await _turnout(ctx)
    return {"items": [views.event_view(ev, _signup_url(ctx, business, ev), *turnout.get(ev.id, (0, 0))) for ev in rows]}


@router.get("/events/{event_id}")
async def one_event(event_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """One event with everyone who signed up."""
    ev = await ctx.session.get(media.MarketingEvent, event_id)
    if ev is None:
        raise NotFound("Event not found")
    return await _event(ctx, ev)


async def _event(ctx: Any, ev: media.MarketingEvent) -> dict[str, Any]:
    turnout = (await _turnout(ctx, ev.id)).get(ev.id, (0, 0))
    view = views.event_view(ev, _signup_url(ctx, await _business(ctx), ev), *turnout)
    return {**view, "guests": await views.guests_view(ctx.session, ev.id)}


class EventPatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    starts_at: datetime | None = None
    join_url: str | None = Field(default=None, max_length=500)
    capacity: int | None = Field(default=None, ge=1)


@router.patch("/events/{event_id}")
async def edit_event(event_id: uuid.UUID, body: EventPatch, ctx: EditorDep) -> dict[str, Any]:
    """Change an event that hasn't been closed. The reminder the day before carries the new details."""
    ev = await ctx.session.get(media.MarketingEvent, event_id, with_for_update=True)
    if ev is None:
        raise NotFound("Event not found")
    if ev.status != "open":
        raise Conflict("This event is over, so it can't be changed")
    data = body.model_dump(exclude_unset=True)
    if data.get("starts_at") and data["starts_at"] != ev.starts_at:
        if data["starts_at"] < utcnow():
            raise Conflict("Pick a time that is still to come")
        ev.reminded = False
    for key, value in data.items():
        if value is not None or key == "capacity":
            setattr(ev, key, value)
    return await _event(ctx, ev)


@router.delete("/events/{event_id}", status_code=204)
async def remove_event(event_id: uuid.UUID, ctx: EditorDep) -> None:
    """Only one nobody signed up for: people who did are owed a word from the business first."""
    ev = await ctx.session.get(media.MarketingEvent, event_id, with_for_update=True)
    if ev is None:
        raise NotFound("Event not found")
    signed = select(media.Registration.id).where(media.Registration.event_id == ev.id)
    if await ctx.session.scalar(signed.limit(1)):
        raise Conflict("People have signed up for this event, so it stays. Tell them about the change yourself.")
    await ctx.session.delete(ev)


class AttendanceIn(BaseModel):
    attended_emails: list[str] = Field(default_factory=list, max_length=5000)
    recording_url: str | None = Field(default=None, pattern=r"^https?://", max_length=500)


@router.post("/events/{event_id}/attendance")
async def attendance(event_id: uuid.UUID, body: AttendanceIn, ctx: EditorDep) -> dict[str, int]:
    return await media.mark_attendance(ctx.session, ctx.business_id, event_id, body.attended_emails, body.recording_url)


@public_router.get("/events/{slug}/{event_slug}")
async def public_event(slug: str, event_slug: str, request: Request) -> dict[str, Any]:
    """What the sign-up page shows to someone who isn't signed in."""
    return await media.public_event(request.app.state.services, slug, event_slug)


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    consent: bool = False


@public_router.post("/events/{slug}/{event_slug}")
async def register(slug: str, event_slug: str, body: RegisterIn, request: Request) -> dict[str, Any]:
    return await media.register(
        request.app.state.services, slug, event_slug, name=body.name, email=body.email, consent=body.consent
    )


# ---------------------------------------------------------------- visibility and style guide


@router.post("/visibility/audit")
async def run_audit(ctx: EditorDep) -> dict[str, Any]:
    a = await media.audit(ctx.session, await _business(ctx))
    return {"score": a.score, "checks": a.checks}


@router.get("/visibility")
async def visibility(ctx: BusinessDep) -> dict[str, Any]:
    a = await ctx.session.scalar(
        select(media.VisibilityAudit).order_by(media.VisibilityAudit.created_at.desc()).limit(1)
    )
    public = f"{ctx.services.settings.base_url}/api/v1/public/visibility/{(await _business(ctx)).slug}"
    return {
        "score": a.score if a else None,
        "checks": a.checks if a else [],
        "at": a.created_at.isoformat() if a else None,
        # What search engines and AI assistants are handed, to look at.
        "files": {
            "pages": f"{public}/sitemap.xml",
            "rules": f"{public}/robots.txt",
            "summary": f"{public}/llms.txt",
            "facts": f"{public}/organization.json",
        },
    }


@public_router.get("/visibility/{slug}/sitemap.xml", include_in_schema=False)
async def sitemap(slug: str, request: Request) -> Response:
    return Response(await media.sitemap(request.app.state.services, slug), media_type="application/xml")


@public_router.get("/visibility/{slug}/robots.txt", include_in_schema=False)
async def robots(slug: str, request: Request) -> PlainTextResponse:
    services = request.app.state.services
    return PlainTextResponse(media.robots(services.settings.base_url, slug))


@public_router.get("/visibility/{slug}/llms.txt", include_in_schema=False)
async def llms(slug: str, request: Request) -> PlainTextResponse:
    return PlainTextResponse(await media.llms_txt(request.app.state.services, slug))


@public_router.get("/visibility/{slug}/organization.json", include_in_schema=False)
async def org(slug: str, request: Request) -> dict[str, Any]:
    return await media.structured_data(request.app.state.services, slug)


@router.get("/brand/style-guide", response_model=None)
async def style_guide(
    ctx: BusinessDep, as_: Annotated[Literal["text", "json"], Query(alias="as")] = "text"
) -> PlainTextResponse | dict[str, Any]:
    """How the brand sounds and looks, to hand to a designer or a writer. Text by default; ?as=json for a screen."""
    business = await _business(ctx)
    book = await current_book(ctx.session, ctx.business_id)
    if book is None:
        raise NotFound("Approve a brand book first")
    text = media.style_guide(business, book)
    return {"version": book.version, "text": text} if as_ == "json" else PlainTextResponse(text)
