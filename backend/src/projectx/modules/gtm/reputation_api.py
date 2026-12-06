"""PR, reviews, crisis watch, speaking, podcast, events, search/AI visibility and the style guide."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.modules.gtm import media, reputation
from projectx.modules.gtm.brand.service import current_book
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/gtm", tags=["gtm: reputation"])
public_router = APIRouter(prefix="/api/v1/public", tags=["public"])


async def _business(ctx: Any) -> Business:
    business: Business | None = await ctx.session.get(Business, ctx.business_id)
    if business is None:
        raise NotFound("Business not found")
    return business


# ---------------------------------------------------------------- press


class JournalistIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    outlet: str = Field(min_length=1, max_length=200)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    beats: list[str] = Field(default_factory=list, max_length=20)


@router.post("/press/journalists", status_code=201)
async def add_journalist(body: JournalistIn, ctx: EditorDep) -> dict[str, Any]:
    j = reputation.Journalist(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(j)
    await ctx.session.flush()
    return {"id": str(j.id)}


@router.get("/press/journalists")
async def journalists(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(reputation.Journalist).order_by(reputation.Journalist.name))).scalars()
    return {
        "items": [
            {
                "id": str(j.id),
                "name": j.name,
                "outlet": j.outlet,
                "beats": j.beats,
                "last_pitched_at": j.last_pitched_at.isoformat() if j.last_pitched_at else None,
                "do_not_pitch": j.do_not_pitch,
            }
            for j in rows
        ]
    }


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


class TalkStatusIn(BaseModel):
    status: str = Field(pattern="^(idea|applied|accepted|declined|given)$")


@router.post("/speaking/talks/{talk_id}/status")
async def set_talk(talk_id: uuid.UUID, body: TalkStatusIn, ctx: EditorDep) -> dict[str, Any]:
    t = await reputation.talk_status(ctx.session, await _business(ctx), talk_id, body.status)
    return {"id": str(t.id), "status": t.status}


@router.get("/speaking/talks")
async def talks(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(reputation.Talk).order_by(reputation.Talk.cfp_deadline))).scalars()
    return {
        "items": [
            {
                "id": str(t.id),
                "event": t.event,
                "status": t.status,
                "cfp_deadline": t.cfp_deadline.isoformat() if t.cfp_deadline else None,
                "event_date": t.event_date.isoformat() if t.event_date else None,
            }
            for t in rows
        ]
    }


# ---------------------------------------------------------------- reviews


class ReviewIn(BaseModel):
    platform: str = Field(min_length=2, max_length=30)
    external_id: str = Field(min_length=1, max_length=200)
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
async def reviews(ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(select(reputation.Review).order_by(reputation.Review.reviewed_at.desc()))
    ).scalars()
    return {
        "score_90d": await reputation.review_score(ctx.session),
        "items": [
            {
                "id": str(r.id),
                "platform": r.platform,
                "rating": r.rating,
                "text": r.text,
                "author": r.author,
                "reply": r.reply,
                "replied_at": r.replied_at.isoformat() if r.replied_at else None,
            }
            for r in rows
        ],
    }


class AskIn(BaseModel):
    contact_id: uuid.UUID
    reason: str = Field(default="working with us", max_length=60)


@router.post("/reviews/ask")
async def ask_review(body: AskIn, ctx: EditorDep) -> dict[str, Any]:
    ask = await reputation.ask_for_review(ctx.session, await _business(ctx), body.contact_id, body.reason)
    return {"asked": ask is not None, "decision_id": str(ask.decision_id) if ask and ask.decision_id else None}


# ---------------------------------------------------------------- crisis


@router.get("/crises")
async def crises(ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(select(reputation.Crisis).order_by(reputation.Crisis.detected_at.desc()))
    ).scalars()
    return {
        "items": [
            {
                "id": str(c.id),
                "detected_at": c.detected_at.isoformat(),
                "signals": c.signals,
                "baseline": c.baseline,
                "status": c.status,
                "paused_accounts": c.paused_accounts,
            }
            for c in rows
        ]
    }


@router.post("/crises/{crisis_id}/resolve")
async def resolve(crisis_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    c = await reputation.resolve_crisis(ctx.session, ctx.business_id, crisis_id)
    return {"id": str(c.id), "status": c.status}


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


def _episode(e: media.Episode) -> dict[str, Any]:
    return {
        "id": str(e.id),
        "number": e.number,
        "title": e.title,
        "status": e.status,
        "notes": e.notes,
        "chapters": e.chapters,
        "decision_id": str(e.decision_id) if e.decision_id else None,
    }


@router.post("/podcast/episodes/{episode_id}/record")
async def record(episode_id: uuid.UUID, body: RecordIn, ctx: EditorDep) -> dict[str, Any]:
    e = await media.record_episode(ctx.session, await _business(ctx), episode_id, **body.model_dump())
    return _episode(e)


@router.post("/podcast/episodes/{episode_id}/publish")
async def publish(episode_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    e = await ctx.session.get(media.Episode, episode_id, with_for_update=True)
    if e is None:
        raise NotFound("Episode not found")
    await media.propose_publish(ctx.session, await _business(ctx), e)
    return _episode(e)


@router.get("/podcast/episodes")
async def episodes(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(media.Episode).order_by(media.Episode.number.desc()))).scalars()
    return {"items": [_episode(e) for e in rows]}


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
    ev = media.MarketingEvent(business_id=ctx.business_id, **body.model_dump())
    ctx.session.add(ev)
    await ctx.session.flush()
    business = await _business(ctx)
    return {"id": str(ev.id), "signup_path": f"/api/v1/public/events/{business.slug}/{ev.slug}"}


@router.get("/events")
async def events(ctx: BusinessDep) -> dict[str, Any]:
    rows = list(
        (await ctx.session.execute(select(media.MarketingEvent).order_by(media.MarketingEvent.starts_at))).scalars()
    )
    out = []
    for ev in rows:
        regs = list(
            (
                await ctx.session.execute(select(media.Registration).where(media.Registration.event_id == ev.id))
            ).scalars()
        )
        out.append(
            {
                "id": str(ev.id),
                "title": ev.title,
                "starts_at": ev.starts_at.isoformat(),
                "status": ev.status,
                "registered": len(regs),
                "attended": sum(1 for r in regs if r.attended),
            }
        )
    return {"items": out}


class AttendanceIn(BaseModel):
    attended_emails: list[str] = Field(default_factory=list, max_length=5000)
    recording_url: str | None = Field(default=None, pattern=r"^https?://", max_length=500)


@router.post("/events/{event_id}/attendance")
async def attendance(event_id: uuid.UUID, body: AttendanceIn, ctx: EditorDep) -> dict[str, int]:
    return await media.mark_attendance(ctx.session, ctx.business_id, event_id, body.attended_emails, body.recording_url)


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
    return {
        "score": a.score if a else None,
        "checks": a.checks if a else [],
        "at": a.created_at.isoformat() if a else None,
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


@router.get("/brand/style-guide", response_class=PlainTextResponse)
async def style_guide(ctx: BusinessDep) -> str:
    business = await _business(ctx)
    book = await current_book(ctx.session, ctx.business_id)
    if book is None:
        raise NotFound("Approve a brand book first")
    return media.style_guide(business, book)
