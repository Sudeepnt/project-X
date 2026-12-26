"""How reviews, press, talks, the podcast and events look to a screen: each record with where its card stands."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import utcnow
from projectx.modules.gtm import media, reputation
from projectx.modules.gtm.reputation import Crisis, Journalist, Pitch, Review, ReviewAsk, Story, Talk
from projectx.spine.decisions.models import Decision
from projectx.spine.twin.models import Contact

ON_ITS_WAY = ("approved", "executing")


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


async def cards(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, Decision]:
    wanted = [i for i in ids if i]
    if not wanted:
        return {}
    rows = (await session.execute(select(Decision).where(Decision.id.in_(wanted)))).scalars()
    return {d.id: d for d in rows}


# ---------------------------------------------------------------- reviews


def _answer_state(r: Review, card: Decision | None) -> str:
    """answered | to_paste (approved; a person has to put it on the site) | waiting | by_hand (draft only:
    a person posts it and says so) | sending | failed | unanswered"""
    if r.replied_at:
        return "answered"
    if r.reply:
        return "to_paste"
    if card is not None and card.status == "pending":
        return "by_hand" if card.kind == "manual_task" else "waiting"
    if card is not None and card.status in ON_ITS_WAY:
        return "sending"
    return "failed" if card is not None and card.status == "failed" else "unanswered"


def review_view(r: Review, card: Decision | None) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "platform": r.platform,
        "rating": r.rating,
        "text": r.text,
        "author": r.author,
        "url": r.url or None,
        "reviewed_at": _iso(r.reviewed_at),
        "reply": r.reply,
        "replied_at": _iso(r.replied_at),
        "answer": _answer_state(r, card),
        "draft": str(card.payload.get("text") or "") if card is not None and not r.reply else None,
        "decision_id": str(r.decision_id) if r.decision_id else None,
    }


def needs_you() -> ColumnElement[bool]:
    """Reviews with something left to do: an answer to say yes to, or one to paste."""
    asked = select(Decision.id).where(
        Decision.id == Review.decision_id, Decision.status.in_(("pending", "failed", *ON_ITS_WAY))
    )
    return and_(Review.replied_at.is_(None), or_(Review.reply.is_not(None), asked.exists()))


async def review_numbers(session: AsyncSession) -> dict[str, Any]:
    since = utcnow() - timedelta(days=90)
    rows = await session.execute(
        select(Review.rating, func.count()).where(Review.reviewed_at >= since).group_by(Review.rating)
    )
    stars = {int(k): int(n) for k, n in rows.all()}
    return {
        "days": 90,
        "average": await reputation.review_score(session),
        "count": sum(stars.values()),
        "unhappy": sum(n for k, n in stars.items() if k <= 2),
        "by_stars": [{"stars": k, "count": stars.get(k, 0)} for k in (5, 4, 3, 2, 1)],
        "need_you": int(await session.scalar(select(func.count()).select_from(Review).where(needs_you())) or 0),
        "all": int(await session.scalar(select(func.count()).select_from(Review)) or 0),
    }


async def asked_view(session: AsyncSession, rows: list[ReviewAsk]) -> list[dict[str, Any]]:
    held = await cards(session, (a.decision_id for a in rows))
    who = {
        c.id: c
        for c in (await session.execute(select(Contact).where(Contact.id.in_([a.contact_id for a in rows])))).scalars()
    }
    out = []
    for a in rows:
        c, card = who.get(a.contact_id), held.get(a.decision_id) if a.decision_id else None
        out.append(
            {
                "id": str(a.id),
                "contact_id": str(a.contact_id),
                "name": (c.name or c.email) if c is not None and not c.erased_at else None,
                "reason": a.reason,
                "status": "sent" if a.status == "sent" else (card.status if card is not None else a.status),
                "decision_id": str(a.decision_id) if a.decision_id else None,
                "asked_at": _iso(a.created_at),
            }
        )
    return out


# ---------------------------------------------------------------- press


def journalist_view(j: Journalist) -> dict[str, Any]:
    return {
        "id": str(j.id),
        "name": j.name,
        "outlet": j.outlet,
        "email": j.email,
        "beats": j.beats,
        "last_pitched_at": _iso(j.last_pitched_at),
        "do_not_pitch": j.do_not_pitch,
    }


def _pitch_state(p: Pitch, card: Decision | None) -> str:
    if p.status != "draft" or card is None:
        return p.status
    return "by_hand" if card.status == "pending" and card.kind == "manual_task" else card.status


async def stories_view(session: AsyncSession, stories: list[Story]) -> list[dict[str, Any]]:
    pitches = list(
        (
            await session.execute(
                select(Pitch).where(Pitch.story_id.in_([s.id for s in stories])).order_by(Pitch.created_at)
            )
        ).scalars()
    )
    people = {
        j.id: j
        for j in (
            await session.execute(select(Journalist).where(Journalist.id.in_({p.journalist_id for p in pitches})))
        ).scalars()
    }
    held = await cards(session, (p.decision_id for p in pitches))

    def pitch(p: Pitch) -> dict[str, Any]:
        j, card = people.get(p.journalist_id), held.get(p.decision_id) if p.decision_id else None
        return {
            "id": str(p.id),
            "journalist_id": str(p.journalist_id),
            "journalist": j.name if j else None,
            "outlet": j.outlet if j else None,
            "email": j.email if j else None,
            "body": p.body,
            # sent | covered | by_hand (draft only: a person sends it) | or where its card stands (pending, ...)
            "status": _pitch_state(p, card),
            "decision_id": str(p.decision_id) if p.decision_id else None,
        }

    return [
        {
            "id": str(s.id),
            "headline": s.headline,
            "angle": s.angle,
            "keywords": s.keywords,
            "created_at": _iso(s.created_at),
            "pitches": [pitch(p) for p in pitches if p.story_id == s.id],
        }
        for s in stories
    ]


def talk_view(t: Talk) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "event": t.event,
        "url": t.url or None,
        "status": t.status,
        "cfp_deadline": t.cfp_deadline.isoformat() if t.cfp_deadline else None,
        "event_date": t.event_date.isoformat() if t.event_date else None,
    }


# ---------------------------------------------------------------- complaints


def crisis_view(c: Crisis) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "detected_at": c.detected_at.isoformat(),
        "signals": c.signals,
        "baseline": c.baseline,
        "status": c.status,
        "resolved_at": _iso(c.resolved_at),
        "paused_accounts": c.paused_accounts,
    }


# ---------------------------------------------------------------- podcast and events


def episode_view(e: media.Episode, card: Decision | None = None) -> dict[str, Any]:
    return {
        "id": str(e.id),
        "number": e.number,
        "title": e.title,
        "guest": e.guest,
        "status": e.status,
        "audio_url": e.audio_url,
        "duration_s": e.duration_s,
        "transcript": e.transcript,
        "notes": e.notes,
        "chapters": e.chapters,
        "published_at": _iso(e.published_at),
        "decision_id": str(e.decision_id) if e.decision_id else None,
        "decision_status": card.status if card is not None else None,
    }


def event_view(ev: media.MarketingEvent, signup_url: str, registered: int, attended: int) -> dict[str, Any]:
    return {
        "id": str(ev.id),
        "title": ev.title,
        "kind": ev.kind,
        "starts_at": ev.starts_at.isoformat(),
        "status": ev.status,
        "where": ev.join_url or None,
        "recording_url": ev.recording_url,
        "capacity": ev.capacity,
        "signup_url": signup_url,
        "registered": registered,
        "attended": attended,
    }


async def guests_view(session: AsyncSession, event_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(media.Registration, Contact)
        .join(Contact, Contact.id == media.Registration.contact_id)
        .where(media.Registration.event_id == event_id, Contact.erased_at.is_(None))
        .order_by(media.Registration.created_at)
    )
    return [
        {"contact_id": str(c.id), "name": c.name, "email": c.email, "attended": r.attended, "at": _iso(r.created_at)}
        for r, c in rows.all()
    ]


# ---------------------------------------------------------------- a link carries only an id


async def kind_of(session: AsyncSession, record_id: uuid.UUID) -> tuple[str, uuid.UUID] | None:
    """What an id names, so a link in a notification or a decision opens the right thing."""
    for kind, model in (
        ("review", Review),
        ("crisis", Crisis),
        ("talk", Talk),
        ("episode", media.Episode),
        ("marketing_event", media.MarketingEvent),
        ("story", Story),
        ("journalist", Journalist),
        ("coverage", reputation.Coverage),
    ):
        if await session.get(model, record_id) is not None:
            return kind, record_id
    p = await session.get(Pitch, record_id)
    return ("story", p.story_id) if p is not None else None
