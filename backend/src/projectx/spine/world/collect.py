"""The jobs that look outside, keep each thing once and weigh it.

Every six hours a schedule queues one job per source. A job asks its source about each search somebody still needs
and that it hasn't asked about today, waits between questions as the source asks, and saves after every answer, so a
job that is cut off loses nothing. A source that fails is left alone until the next round and shown to our people; the
others carry on. When something new was kept, the departments that listen are told (`when_news`).
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx
import structlog
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job, periodic
from projectx.spine.safe_fetch import fetch_public
from projectx.spine.world import sources as src
from projectx.spine.world import work
from projectx.spine.world.models import WorldFeed, WorldItem, WorldSearch, WorldSource
from projectx.spine.world.weigh import Found, Weight, asks_for, weigh

if TYPE_CHECKING:
    from projectx.services import Services

log = structlog.get_logger("world")
WANTED_DAYS = 10  # a search nobody asked for in this long is no longer made
AGAIN_HOURS = 20
MAX_AGE_DAYS = 60  # older news isn't news
SOON_S = 300  # new words are looked for this soon, all that came in meanwhile in one go
JOIN_DAYS = 45  # stories about the same product inside this time are one thing
WAIT_S = 60.0  # when a source asks us to slow down: this long, once, and then not again this round
GIVE_UP_AFTER = 3  # failures in a row before a source is left alone until the next round

Listener = Callable[[AsyncSession], Awaitable[None]]
_LISTENERS: list[Listener] = []


def when_news(fn: Listener) -> Listener:
    """Called once after a round that kept something new."""
    if fn not in _LISTENERS:
        _LISTENERS.append(fn)
    return fn


async def tell_listeners(session: AsyncSession) -> None:
    for fn in _LISTENERS:
        await fn(session)


# ---------------------------------------------------------------- what to look for


async def want(session: AsyncSession, kinds: Iterable[str], own_words: Iterable[str] = ()) -> None:
    """Note that somebody needs these looked for. Only the words are kept, never who. Words nobody asked for before
    are looked for within minutes, so a new client doesn't wait for the next round."""
    rows: list[dict[str, Any]] = [
        {"words": words, "work": w.key} for k in kinds if (w := work.get(k)) is not None for words in w.search
    ]
    rows += [{"words": w[:80], "work": None} for w in own_words]
    now, new = utcnow(), False
    for row in {r["words"]: r for r in rows}.values():
        stmt = insert(WorldSearch).values(**row, wanted_at=now)
        new |= bool(
            await session.scalar(
                stmt.on_conflict_do_update(
                    index_elements=[WorldSearch.words], set_={"wanted_at": now, "updated_at": now}
                ).returning(text("(xmax = 0)"))
            )
        )
    if new:
        slot = int(now.timestamp() // SOON_S) + 1
        for s in src.all_sources():
            await enqueue(
                session,
                "spine.world.look",
                {"source": s.key},
                run_at=datetime.fromtimestamp(slot * SOON_S, UTC),  # at its end, so nothing that came in is missed
                idempotency_key=f"world:{s.key}:new:{slot}",
            )


async def due(session: AsyncSession, source: str, limit: int) -> list[WorldSearch]:
    now = utcnow()
    again = (now - timedelta(hours=AGAIN_HOURS)).isoformat()
    last = WorldSearch.looked[source].astext
    return list(
        await session.scalars(
            select(WorldSearch)
            .where(WorldSearch.wanted_at > now - timedelta(days=WANTED_DAYS), last.is_(None) | (last < again))
            .order_by(last.asc().nullsfirst(), WorldSearch.words)
            .limit(limit)
        )
    )


# ---------------------------------------------------------------- keeping each thing once


def key_of(url: str) -> str:
    """The same page, however its address is written."""
    p = urlsplit(url.strip())
    host = (p.hostname or "").removeprefix("www.")
    query = urlencode(
        sorted((k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "ref", "fbclid")))
    )
    return hashlib.sha256(f"{host}{p.path.rstrip('/')}?{query}".encode()).hexdigest()


def site_of(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


async def keep(session: AsyncSession, f: Found, source: str, words: str = "", own: bool = False) -> WorldItem | None:
    """Put one story away. Gives back what matters from now on: a new thing, or a known one that became plain."""
    now = utcnow()
    if not f.title or not f.url or (f.published_on and (now.date() - f.published_on).days > MAX_AGE_DAYS):
        return None
    key = key_of(f.url)
    known = await session.scalar(select(WorldItem).where(WorldItem.key == key).with_for_update())
    w = weigh(f, source)
    if known is None and len(w.name) > 2 and (w.work or own):
        near = select(WorldItem).where(WorldItem.name == w.name, WorldItem.seen_at > now - timedelta(days=JOIN_DAYS))
        known = next(
            (i for i in await session.scalars(near.with_for_update()) if set(i.work) & set(w.work) or own), None
        )
    if known is not None:
        return known if _again(known, f, source, words) else None
    if w.strength == "none":
        if not own or w.signals.get("unfit") or not work.phrase_in(words, f"{f.title}. {f.summary}"):
            return None
        w = Weight(w.kind if w.kind != "release" else "news", w.name, w.work, "possible", w.signals)
    price, minor, currency, per = asks_for(f"{f.title}. {f.summary}")
    item = WorldItem(
        key=key,
        kind=w.kind,
        name=w.name,
        title=f.title,
        summary=f.summary,
        url=f.url,
        source=source,
        published_on=f.published_on,
        work=w.work,
        found_by=[words] if words else [],
        strength=w.strength,
        price_text=price,
        price_minor=minor,
        price_currency=currency,
        price_per=per,
        signals={**w.signals, "sites": [site_of(f.url)]},
    )
    session.add(item)
    await session.flush()
    return item


def _again(item: WorldItem, f: Found, source: str, words: str) -> bool:
    """One more story about something we have: remember it, and weigh the thing again. True when it is plain now."""
    if words and words not in item.found_by:
        item.found_by = [*item.found_by, words][:20]
    sites = list(item.signals.get("sites") or [])
    site = site_of(f.url)
    if site and site not in sites:
        sites = [*sites, site][:20]
    votes = max(int(item.signals.get("votes") or 0), f.votes)
    before = Found(item.title, item.url, item.summary or f.summary, item.published_on, votes, kind=item.kind)
    again = weigh(before, source if f.votes >= votes else item.source, stories=len(sites))
    item.signals = {**item.signals, "sites": sites, "votes": votes, "stories": len(sites)}
    if not item.summary and f.summary:
        item.summary = f.summary
    if not item.price_text:
        said = asks_for(f"{f.title}. {f.summary}")
        item.price_text, item.price_minor, item.price_currency, item.price_per = said
    if again.strength == "strong" and item.strength != "strong":
        item.strength = "strong"
        item.seen_at = utcnow()  # it matters from now on: the businesses it touches look again
        return True
    return False


# ---------------------------------------------------------------- the jobs


async def _note(session: AsyncSession, key: str, *, problem: str = "", kept: int = 0) -> int:
    row = await session.get(WorldSource, key, with_for_update=True)
    if row is None:
        row = WorldSource(key=key, failures=0, kept=0)
        session.add(row)
    now = utcnow()
    row.tried_at, row.kept = now, row.kept + kept
    if problem:
        row.failures, row.problem = row.failures + 1, problem[:300]
    else:
        row.failures, row.problem, row.worked_at = 0, "", now
    await session.flush()
    return row.failures


@periodic("spine.world.schedule", every=timedelta(hours=6))
async def schedule(services: Services, now: datetime) -> None:
    if not services.settings.world_enabled:
        return
    slot = int(now.timestamp() // (6 * 3600))
    async with services.db.session() as session:
        for s in src.all_sources():
            await enqueue(session, "spine.world.look", {"source": s.key}, idempotency_key=f"world:{s.key}:{slot}")
        await enqueue(session, "spine.world.feeds", {}, idempotency_key=f"world:feeds:{slot}")
        await enqueue(session, "spine.world.figures", {}, idempotency_key=f"world:figures:{now.date().isoformat()}")


@job("spine.world.look", max_attempts=2, timeout_s=900, priority=150)
async def look_job(ctx: JobContext) -> dict[str, Any] | None:
    return await look(ctx.services, str(ctx.payload.get("source") or ""))


async def look(services: Services, source: str, *, gap_s: float | None = None) -> dict[str, Any]:
    """One round at one source: everything new there when it can be read in one go, then what is searched for."""
    s = src.get(source)
    if s is None or not services.settings.world_enabled:
        return {"status": "skipped"}
    gap = s.gap_s if gap_s is None else gap_s
    async with services.db.session() as session:
        searches = [(x.words, x.work is None) for x in await due(session, s.key, s.each)]
        theirs = list(await session.scalars(select(WorldSearch.words).where(WorldSearch.work.is_(None))))
    done = {"asked": 0, "kept": 0, "failed": 0}
    waited = False

    async def ask(question: Callable[[], Awaitable[list[Found]]]) -> list[Found] | None:
        """The answer, or None when there was none. One "slow down" is waited out; the second one ends the round."""
        nonlocal waited
        try:
            try:
                found = await question()
            except src.Slower:
                if waited:
                    raise
                waited = True
                await asyncio.sleep(WAIT_S if gap_s is None else gap_s)
                found = await question()
        except (src.Quiet, httpx.HTTPError) as exc:
            done["failed"] = GIVE_UP_AFTER if isinstance(exc, src.Slower) else done["failed"] + 1
            async with services.db.session() as session:
                await _note(session, s.key, problem=src.why(exc))
            return None
        done["asked"] += 1
        return found

    async def put_away(found: list[Found], words: str, own: bool) -> None:
        async with services.db.session() as session:
            new = 0
            for f in found:
                # in a list of everything, somebody's own words are looked for here instead of at the source
                term = words or next((t for t in theirs if work.phrase_in(t, f"{f.title}. {f.summary}")), "")
                new += await keep(session, f, s.key, term, own or bool(term and not words)) is not None
            row = await session.get(WorldSearch, words, with_for_update=True) if words else None
            if row is not None:
                row.looked = {**row.looked, s.key: utcnow().isoformat()}
            await _note(session, s.key, kept=new)
            done["kept"] += new

    everything = s.all_new
    if everything is not None and searches:
        found = await ask(lambda: everything(services.http))
        if found is not None:
            await put_away(found, "", False)
    for n, (words, own) in enumerate(searches):
        if done["failed"] >= GIVE_UP_AFTER:
            break
        if n or everything is not None:
            await asyncio.sleep(gap)
        found = await ask(lambda words=words: s.look(services.http, words))  # type: ignore[misc]
        if found is not None:
            await put_away(found, words, own)
    if done["kept"]:
        async with services.db.session() as session:
            await tell_listeners(session)
    return dict(done)


@job("spine.world.feeds", max_attempts=2, timeout_s=900, priority=150)
async def feeds_job(ctx: JobContext) -> dict[str, Any] | None:
    services = ctx.services
    if not services.settings.world_enabled:
        return {"status": "skipped"}
    async with services.db.session() as session:
        feeds = [f.id for f in await session.scalars(select(WorldFeed).where(WorldFeed.active).order_by(WorldFeed.url))]
    kept = 0
    for feed_id in feeds:
        kept += await read_one(services, feed_id)
    if kept:
        async with services.db.session() as session:
            await tell_listeners(session)
    return {"feeds": len(feeds), "kept": kept}


async def read_one(services: Services, feed_id: Any) -> int:
    async with services.db.session() as session:
        feed = await session.get(WorldFeed, feed_id)
        if feed is None:
            return 0
        url, kind = feed.url, feed.kind
    problem, found = "", []
    try:
        page = await fetch_public(url)
        if page.status != 200:
            raise src.Quiet(f"it answered {page.status}")
        found = src.read_feed(page.text)
    except (src.Quiet, ValidationFailed, OSError, httpx.HTTPError) as exc:
        problem = src.why(exc)
    except Exception as exc:  # the guarded fetch raises its own network errors
        problem = type(exc).__name__
        log.info("feed_failed", feed=str(feed_id), error=problem)
    kept = 0
    async with services.db.session() as session:
        for f in found:
            f.kind = kind if kind == "rule" else ""
            f.where = site_of(url)
            if await keep(session, f, "feed") is not None:
                kept += 1
        feed = await session.get(WorldFeed, feed_id, with_for_update=True)
        if feed is not None:
            feed.read_at, feed.problem = utcnow(), problem[:300]
    return kept
