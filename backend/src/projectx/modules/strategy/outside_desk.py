"""The world outside, for our own people: what was found, whether it is right, which clients it touches.

They see each item once, with the clients they look after that it touches. Checking one puts it on those clients'
lists as looked at by our team; dropping one takes it off again. They can add something they heard about, and choose
pages with a feed to follow. An item is shared by every client, so its words must never name one.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Forbidden, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.bench.models import Operator, OperatorAssignment
from projectx.spine.identity.models import User
from projectx.spine.mailbox.parse import html_to_text
from projectx.spine.safe_fetch import fetch_public
from projectx.spine.tenancy.models import Business
from projectx.spine.world import collect, figures, sources, work
from projectx.spine.world.models import (
    KINDS,
    WorldFeed,
    WorldFigure,
    WorldItem,
    WorldReach,
    WorldSearch,
    WorldSource,
)
from projectx.spine.world.weigh import Found, clean, name_in, plain_title, price_in, weigh

SHOWN = 60
SHOW = ("new", "checked", "dropped")


def view(i: WorldItem, touches: list[dict[str, str]]) -> dict[str, Any]:
    source = sources.get(i.source)
    return {
        "id": str(i.id),
        "kind": i.kind,
        "title": plain_title(i.title),
        "summary": i.summary,
        "url": sources.web_address(i.url),
        "source": "Added by our team" if i.source == "person" else source.name if source else "A feed we follow",
        "sites": list((i.signals or {}).get("sites") or [])[:6],
        "votes": int((i.signals or {}).get("votes") or 0),
        "published_on": i.published_on.isoformat() if i.published_on else None,
        "seen_at": i.seen_at.isoformat(),
        "work": [{"key": k, "name": work.name_of(k)} for k in i.work],
        "strength": i.strength,
        "price_text": i.price_text,
        "countries": i.countries,
        "status": i.status,
        "note": i.note,
        "checked_at": i.checked_at.isoformat() if i.checked_at else None,
        "touches": touches,
    }


async def round_of(session: AsyncSession, user: User) -> set[uuid.UUID] | None:
    """The clients this person looks after; None for staff, who see every one. Anyone else is turned away."""
    if user.is_staff:
        return None
    op = await session.scalar(select(Operator).where(Operator.user_id == user.id, Operator.status == "active"))
    if op is None:
        raise Forbidden("This is for Project X people")
    return set(
        await session.scalars(select(OperatorAssignment.business_id).where(OperatorAssignment.operator_id == op.id))
    )


async def listing(session: AsyncSession, user: User, show: str, search: str, offset: int) -> dict[str, Any]:
    if show not in SHOW:
        raise ValidationFailed("Show what is new, checked or dropped")
    mine = await round_of(session, user)
    in_round = WorldReach.state != "old" if mine is None else WorldReach.business_id.in_(mine)
    touched = (
        select(func.count())
        .select_from(WorldReach)
        .where(WorldReach.item_id == WorldItem.id, WorldReach.state != "old", in_round)
        .correlate(WorldItem)
        .scalar_subquery()
    )
    want = select(WorldItem).where(WorldItem.status == show, WorldItem.seen_at > utcnow() - timedelta(days=90))
    if term := search.strip()[:80]:
        want = want.where(
            or_(WorldItem.title.icontains(term, autoescape=True), WorldItem.summary.icontains(term, autoescape=True))
        )
    rows = list(
        await session.scalars(
            want.order_by(
                (touched > 0).desc(),
                (WorldItem.strength == "strong").desc(),
                WorldItem.seen_at.desc(),
                WorldItem.id,
            )
            .offset(max(offset, 0))
            .limit(SHOWN + 1)
        )
    )
    page = rows[:SHOWN]
    reach: dict[uuid.UUID, list[dict[str, str]]] = {}
    for item_id, business_id, name, state in (
        await session.execute(
            select(WorldReach.item_id, WorldReach.business_id, Business.name, WorldReach.state)
            .join(Business, Business.id == WorldReach.business_id)
            .where(WorldReach.item_id.in_([i.id for i in page]), WorldReach.state != "old", in_round)
            .where(Business.status == "active")
            .order_by(func.lower(Business.name))
        )
    ).all():
        reach.setdefault(item_id, []).append({"id": str(business_id), "name": name, "state": state})
    counts = await session.execute(
        select(WorldItem.status, func.count())
        .where(WorldItem.seen_at > utcnow() - timedelta(days=90))
        .group_by(WorldItem.status)
    )
    n = {str(k): int(v) for k, v in counts.all()}
    return {
        "items": [view(i, reach.get(i.id, [])) for i in page],
        "more": len(rows) > SHOWN,
        "counts": {k: n.get(k, 0) for k in SHOW},
        "kinds_of_work": [{"key": w.key, "name": w.name} for w in work.all_work()],
    }


# ---------------------------------------------------------------- saying what is right


def _apply(i: WorldItem, body: dict[str, Any]) -> None:
    if (kind := body.get("kind")) is not None:
        if kind not in KINDS:
            raise ValidationFailed("Choose what it is: something new, a price, a rule or news")
        i.kind = kind
    if (title := body.get("title")) is not None:
        i.title = clean(title, 300)
        if len(i.title) < 4:
            raise ValidationFailed("Give it a title people understand")
    if body.get("summary") is not None:
        i.summary = clean(body["summary"], 1000)
    if body.get("note") is not None:
        i.note = clean(body["note"], 600)
    if (kinds := body.get("work")) is not None:
        if any(work.get(k) is None for k in kinds):
            raise ValidationFailed("Pick the kinds of work from the list")
        i.work = list(dict.fromkeys(kinds))[:5]
    if (countries := body.get("countries")) is not None:
        codes = [str(c).strip().upper() for c in countries]
        if any(not re.fullmatch(r"[A-Z]{2}", c) for c in codes):
            raise ValidationFailed("Write countries as two letters, like IN or US")
        i.countries = list(dict.fromkeys(codes))[:60]
    if (price := body.get("price_text")) is not None:
        said = clean(price, 60)
        _, minor, currency, per = price_in(said)
        i.price_text, i.price_minor, i.price_currency, i.price_per = said, minor, currency, per


async def check(session: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID, body: dict[str, Any]) -> WorldItem:
    """One of our people looked at it and it is right: every client it touches may be told."""
    i = await session.get(WorldItem, item_id, with_for_update=True)
    if i is None:
        raise NotFound("That is no longer here")
    _apply(i, body)
    if not i.work:
        raise ValidationFailed("Say which kind of work it does, or nobody can be told")
    i.status, i.checked_by, i.checked_at = "checked", user_id, utcnow()
    i.seen_at = utcnow()
    await session.flush()
    await collect.tell_listeners(session)
    return i


async def drop(session: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID) -> WorldItem:
    i = await session.get(WorldItem, item_id, with_for_update=True)
    if i is None:
        raise NotFound("That is no longer here")
    i.status, i.checked_by, i.checked_at = "dropped", user_id, utcnow()
    await session.flush()
    await collect.tell_listeners(session)
    return i


async def add(session: AsyncSession, user_id: uuid.UUID, body: dict[str, Any]) -> WorldItem:
    """Something our person heard about. It counts as checked: they are the check."""
    url = sources.web_address(body.get("url"))
    if not url:
        raise ValidationFailed("Paste the full address of the page, starting with https://")
    key = collect.key_of(url)
    i = await session.scalar(select(WorldItem).where(WorldItem.key == key).with_for_update())
    if i is None:
        title = clean(str(body.get("title") or ""), 300)
        i = WorldItem(
            key=key,
            title=title,
            name=name_in(title),
            url=url,
            source="person",
            strength="strong",
            signals={"sites": [collect.site_of(url)]},
            published_on=_past(body.get("published_on")),
        )
        session.add(i)
    _apply(i, {**body, "title": body.get("title") or i.title})
    if not i.work:
        raise ValidationFailed("Say which kind of work it does, or nobody can be told")
    i.status, i.checked_by, i.checked_at, i.seen_at = "checked", user_id, utcnow(), utcnow()
    await session.flush()
    await collect.tell_listeners(session)
    return i


def _past(value: Any) -> date | None:
    if not value:
        return None
    day = value if isinstance(value, date) else date.fromisoformat(str(value))
    if day > utcnow().date() + timedelta(days=1):
        raise ValidationFailed("The day it came out can't be in the future")
    return day


async def read_page(url: str) -> dict[str, Any]:
    """Open a link and fill in what can be read from it, for a person to correct."""
    address = url.strip() if "://" in url else f"https://{url.strip()}"
    if not sources.web_address(address):
        raise ValidationFailed("Paste the full address of the page")
    try:
        page = await fetch_public(address)
    except ValidationFailed:
        raise
    except (OSError, httpx.HTTPError) as exc:
        raise ValidationFailed("That page could not be opened. Fill in the rest by hand.") from exc
    except Exception as exc:  # the guarded fetch raises its own network errors
        raise ValidationFailed("That page could not be opened. Fill in the rest by hand.") from exc
    if page.status != 200:
        raise ValidationFailed(f"That page answered {page.status}. Fill in the rest by hand.")
    head = re.search(r"(?is)<title[^>]*>(.*?)</title>", page.text)
    about = re.search(r"""(?is)<meta[^>]+name=["']description["'][^>]+content=["'](.*?)["']""", page.text)
    title = clean(html_to_text(head.group(1)) if head else "", 300)
    summary = clean(html_to_text(about.group(1)) if about else "", 1000)
    text = html_to_text(page.text)
    w = weigh(Found(title, address, summary or text[:1500]), "person")
    return {
        "url": address,
        "title": title,
        "summary": summary,
        "kind": w.kind,
        "work": w.work,
        "price_text": price_in(text)[0],
    }


# ---------------------------------------------------------------- where we look


async def where(session: AsyncSession) -> dict[str, Any]:
    state = {s.key: s for s in await session.scalars(select(WorldSource))}
    now = utcnow()
    wanted = await session.scalar(
        select(func.count())
        .select_from(WorldSearch)
        .where(WorldSearch.wanted_at > now - timedelta(days=collect.WANTED_DAYS))
    )

    def one(key: str, name: str, about: str) -> dict[str, Any]:
        s = state.get(key)
        return {
            "key": key,
            "name": name,
            "about": about,
            "worked_at": s.worked_at.isoformat() if s and s.worked_at else None,
            "state": "waiting" if s is None else "trouble" if s.failures else "ok",
            "problem": s.problem if s and s.failures else "",
            "kept": s.kept if s else 0,
        }

    rows = await session.scalars(select(WorldFigure).where(WorldFigure.value.is_not(None)).order_by(WorldFigure.key))
    return {
        "sources": [one(s.key, s.name, s.about) for s in sources.all_sources()]
        + [one(*f) for f in figures.FIGURE_SOURCES],
        "feeds": [
            {
                "id": str(f.id),
                "name": f.name,
                "url": f.url,
                "kind": f.kind,
                "read_at": f.read_at.isoformat() if f.read_at else None,
                "problem": f.problem,
            }
            for f in await session.scalars(select(WorldFeed).where(WorldFeed.active).order_by(WorldFeed.name))
        ],
        "searches": int(wanted or 0),
        "figures": [{"key": r.key, "value": r.value, "as_of": r.as_of, "source": r.source, "url": r.url} for r in rows],
    }


async def add_feed(session: AsyncSession, user_id: uuid.UUID, url: str, name: str, kind: str) -> WorldFeed:
    address = url.strip() if "://" in url else f"https://{url.strip()}"
    if not sources.web_address(address):
        raise ValidationFailed("Paste the full address of the feed")
    if kind not in KINDS:
        raise ValidationFailed("Choose what the feed brings")
    try:
        page = await fetch_public(address)
        found = sources.read_feed(page.text) if page.status == 200 else None
    except ValidationFailed:
        raise
    except Exception as exc:
        raise ValidationFailed("No feed can be read at that address") from exc
    if found is None:
        raise ValidationFailed(f"That address answered {page.status}")
    row = await session.scalar(select(WorldFeed).where(WorldFeed.url == address))
    if row is None:
        row = WorldFeed(url=address)
        session.add(row)
    row.name, row.kind = clean(name, 120) or collect.site_of(address), kind
    row.active, row.added_by, row.problem = True, user_id, ""
    await session.flush()
    return row


async def stop_feed(session: AsyncSession, feed_id: uuid.UUID) -> None:
    row = await session.get(WorldFeed, feed_id)
    if row is None:
        raise NotFound("That feed is no longer followed")
    row.active = False
