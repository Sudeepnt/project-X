"""What happens outside, and what it means for this business.

The shared collection (`spine/world`) knows what came out and which kind of work it does. This file reads what the
business sells (`sells.py`), sets the two side by side inside the business's own records, and says in money what it
could mean and what to charge instead:

- how much of the money won in the last year is that kind of work;
- whether it shows already: the share of such deals won since it came out, next to the half year before;
- what is at stake if some of these customers go to it, and the lowest price that still pays.

The figures are counted from the records or worked out from one stated assumption; no model is asked. An item that is
plainly a new product doing this work is told at once and says it was found by Project X and not checked by a person
yet; a doubtful one goes to our own people first. Nothing here changes a price: the most a person can do from it is
open the usual price card, which asks for a yes, or start a price test.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from math import ceil
from statistics import median
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.money import format_money, per_whole
from projectx.kernel.time import today_in, utcnow, zone
from projectx.modules.strategy import sells as selling
from projectx.modules.strategy import steering
from projectx.modules.strategy.models import Outside, Watch
from projectx.modules.strategy.sells import Sells
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify
from projectx.spine.safe_fetch import fetch_public
from projectx.spine.tenancy.models import Business
from projectx.spine.world import collect, figures, sources, work
from projectx.spine.world.models import WorldItem, WorldReach
from projectx.spine.world.weigh import clean, plain_title, prices_on

if TYPE_CHECKING:
    from projectx.services import Services

AGENT = Actor.agent("strategy.outside")
FRESH_DAYS = 45  # older than this and it is no longer news
WAIT_DAYS = 30  # what nobody checked in this long is let go
NEW_A_DAY = 3  # told at most, for one kind of work: the rest waits for our people
NEWS_WAIT_MIN = 15
QUIET_HOURS = 20  # one notice a day at most, unless a person checked it
MIN_WON = 3  # won deals needed before a share of the money means anything
MIN_CLOSED = 5  # closed deals needed on both sides before "it shows already" means anything
SHOWS = 0.8  # won less than this share as often as before: it shows
BIG_SHARE = 0.25  # this much of the money, and it is a warning
TAKES = (0.10, 0.25, 0.50)  # how many of these customers might go: small, middle, large
UNNAMED_MATTERS = 0.1  # of the money won: more than this, and a share is "at least"
USUAL_TAKE = 0.25
KEEPS = 0.5  # a lower price is taken to keep half of those who would go
MAX_WATCH = 25
ANSWERS = ("watching", "not_us", "acted")


class OutsideTold(EventData):
    outside_id: str
    work: str
    kind: str
    checked: bool


class OutsideAnswered(EventData):
    outside_id: str
    answer: str


register_event("strategy.outside.told", "The business was told about something new outside", OutsideTold)
register_event("strategy.outside.answered", "Someone said what they do about something outside", OutsideAnswered)


# ---------------------------------------------------------------- how much of the business it is


@dataclass
class Closed:
    on: date
    won: bool
    value_minor: int
    over_price: bool


@dataclass
class Money:
    """The closed deals of a business by kind of work, in its own currency."""

    currency: str
    by_work: dict[str, list[Closed]] = field(default_factory=dict)
    everything: list[Closed] = field(default_factory=list)
    unnamed: list[Closed] = field(default_factory=list)  # they don't say what was sold
    rates: dict[str, float] = field(default_factory=dict)

    def share(self, kind: str, today: date) -> tuple[float | None, int, int]:
        """(share of the money won in the last year, that money, how many won deals it is)."""
        year = today - timedelta(days=365)
        won = [d for d in self.everything if d.won and d.on > year and d.value_minor > 0]
        mine = [d for d in self.by_work.get(kind, []) if d.won and d.on > year and d.value_minor > 0]
        total, part = sum(d.value_minor for d in won), sum(d.value_minor for d in mine)
        return (part / total if len(won) >= MIN_WON and total else None), part, len(mine)

    def unsure(self, today: date) -> bool:
        """So much of the money doesn't say what it was for that a share is only the least it can be."""
        year = today - timedelta(days=365)
        won, blank = (sum(d.value_minor for d in x if d.won and d.on > year) for x in (self.everything, self.unnamed))
        return blank > won * UNNAMED_MATTERS

    def home(self, minor: int | None, currency: str | None) -> int | None:
        if minor is None or not currency:
            return None
        if currency == self.currency:
            return minor
        rate = self.rates.get(currency)
        return round(minor / per_whole(currency) * rate * per_whole(self.currency)) if rate else None


async def read_money(session: AsyncSession, business: Business, sells: Sells) -> Money:
    from projectx.spine.twin.models import Deal

    tz, today = zone(business.timezone), today_in(business.timezone)
    rates = {c: float(r.value or 0) for c, r in (await figures.rates(session, business.currency, today)).items()}
    m = Money(business.currency, rates=rates)
    for d in await session.scalars(select(Deal).where(Deal.status.in_(("won", "lost")))):
        at = d.won_at if d.status == "won" else d.lost_at
        if at is None:
            continue
        reason = (d.lost_reason or "").lower() if d.status == "lost" else ""
        rec = Closed(
            at.astimezone(tz).date(),
            d.status == "won",
            m.home(d.value_minor, d.currency) or 0,
            any(w in reason for w in steering.PRICE_WORDS),
        )
        m.everything.append(rec)
        if d.id in sells.unnamed:
            m.unnamed.append(rec)
        for k in sells.deals.get(d.id, ()):
            m.by_work.setdefault(k, []).append(rec)
    return m


def tidy(minor: float, currency: str, *, up: bool = False) -> int:
    """A price as people write one: two figures and a five or a nought. `up` for a lowest price, never under it."""
    whole = minor / per_whole(currency)
    if whole <= 0:
        return 0
    step = 10.0 ** (len(str(int(whole))) - 2) / 2 if whole >= 10 else 0.5
    steps = ceil(round(whole / step, 6)) if up else round(whole / step)
    return round(steps * step * per_whole(currency))


def plain_money(minor: int, currency: str) -> str:
    """₹850, not ₹850.00."""
    return format_money(minor, currency).removesuffix(".00")


def lowest_that_pays(take: float) -> float:
    """The deepest cut that still leaves the business ahead, when it keeps half of the customers who would go:
    (1 - cut) x (1 - half the loss) = 1 - the loss."""
    return 1 - (1 - take) / (1 - take * (1 - KEEPS))


def suggested_cut(take: float) -> float:
    """What we would take off: half of the deepest cut that pays. At the deepest one the business is only as well off
    as if it had done nothing; half way it is clearly ahead, if the lower price keeps those customers."""
    return lowest_that_pays(take) / 2


def effect(row: Outside, sells: Sells, money: Money, today: date) -> dict[str, Any]:
    """What it could mean here, in plain figures. Counted from the records, or marked as assumed."""
    kind, cur = row.work, money.currency
    name = work.name_of(kind) if kind else ""
    share, won_minor, won_count = money.share(kind, today) if kind else (None, 0, 0)
    since = row.published_on or row.found_on
    mine = money.by_work.get(kind, [])
    after = [d for d in mine if d.on >= since]
    before = [d for d in mine if since - timedelta(days=182) <= d.on < since]
    shows, take, measured = "too_early", USUAL_TAKE, False
    rate = {k: sum(d.won for d in v) / len(v) if v else None for k, v in (("before", before), ("after", after))}
    if len(after) >= MIN_CLOSED and len(before) >= MIN_CLOSED and rate["before"]:
        fell = float(rate["after"] or 0) / float(rate["before"])
        shows = "showing" if fell < SHOWS else "not_showing"
        if shows == "showing":
            take, measured = min(max(1 - fell, 0.05), 0.6), True
    priced = [d.value_minor for d in mine if d.won and d.value_minor > 0 and d.on > today - timedelta(days=365)]
    typical = round(median(priced)) if len(priced) >= MIN_WON else None
    takes = sorted({*TAKES, round(take, 2)}) if measured else list(TAKES)

    def choice(t: float) -> dict[str, Any]:
        cut = suggested_cut(t)
        return {
            "takes": t,
            "loses_minor": round(won_minor * t) if share is not None else None,
            "cut": round(cut, 3),
            "loses_with_cut_minor": round(won_minor * (1 - (1 - cut) * (1 - t * (1 - KEEPS))))
            if share is not None
            else None,
        }

    cut, deepest = suggested_cut(take), lowest_that_pays(take)
    lines = [
        {
            "name": x.name,
            "now_minor": x.price_minor,
            "suggested_minor": tidy(x.price_minor * (1 - cut), cur),
            "lowest_minor": tidy(x.price_minor * (1 - deepest), cur, up=True),
            "on_list": x.on_list,
        }
        for x in sells.lines.get(kind, [])
        if x.price_minor
    ][:6]
    return {
        "work": kind,
        "work_name": name,
        "currency": cur,
        "share": round(share, 3) if share is not None else None,
        "at_least": share is not None and money.unsure(today),
        "won_minor": won_minor,
        "won_deals": won_count,
        "typical_minor": typical,
        "typical_suggested_minor": tidy(typical * (1 - cut), cur) if typical else None,
        "typical_lowest_minor": tidy(typical * (1 - deepest), cur, up=True) if typical else None,
        "since": since.isoformat(),
        "shows": shows,
        "before": {"closed": len(before), "won": rate["before"], "over_price": sum(d.over_price for d in before)},
        "after": {"closed": len(after), "won": rate["after"], "over_price": sum(d.over_price for d in after)},
        "take": round(take, 3),
        "measured": measured,
        "cut": round(cut, 3),
        "choices": [choice(t) for t in takes],
        "lines": lines,
        "its_price_minor": money.home(row.price_minor, row.price_currency),
        "what": {"rival": {"work": kind, "takes_pct": round(take * 100)}} if kind and share else None,
        "what_with_cut": {
            "rival": {"work": kind, "takes_pct": round(take * KEEPS * 100, 1), "cut_pct": round(cut * 100)}
        }
        if kind and share
        else None,
    }


def in_ten(share: float, at_least: bool = False) -> str:
    n = int(share * 10 + 1e-9) if at_least else round(share * 10)
    if n >= 10:
        return "nearly all"
    if at_least:
        return f"at least {n} in 10" if n >= 1 else "some"
    return f"about {n} in 10" if n >= 1 else "less than 1 in 10"


def who_goes(e: dict[str, Any]) -> str:
    return f"{e['take']:.0%} of these customers go to it" if e["measured"] else "1 in 4 of these customers go to it"


def meaning(row: Outside, e: dict[str, Any]) -> dict[str, str]:
    """The figures as two plain sentences: what it means, and what we would do."""
    cur, name = e["currency"], str(e["work_name"]).lower()
    if not row.work:
        return {"means": "Set it beside your own price for the same thing.", "do": ""}
    means = f"It does {name}, which you sell."
    if e["share"] is not None and e["won_deals"]:
        means = (
            f"It does {name}. That is {in_ten(e['share'], e['at_least'])} of the money you won in the last year "
            f"({plain_money(e['won_minor'], cur)} from {e['won_deals']} deal{'s' * (e['won_deals'] != 1)})."
        )
    elif e["share"] is not None:
        means = f"It does {name}. None of the deals you won in the last year names this work."
    else:
        means += " There are too few won deals on record to say how much of your money it is."
    b, a = e["before"], e["after"]
    if e["shows"] == "showing":
        means += (
            f" It may show already: since then you won {a['won']:.0%} of such deals, {b['won']:.0%} in the half year "
            "before."
        )
    elif e["shows"] == "not_showing":
        means += " It doesn't show in your deals so far."
    if row.kind not in ("release", "price"):
        return {"means": means, "do": ""}
    priced = next((x for x in e["lines"] if x["suggested_minor"] < x["now_minor"]), None)
    now, new, lowest, what = (
        (priced["now_minor"], priced["suggested_minor"], priced["lowest_minor"], f"“{priced['name']}”")
        if priced
        else (e["typical_minor"], e["typical_suggested_minor"], e["typical_lowest_minor"], f"{name} work")
        if e["typical_minor"]
        else (None, None, None, "")
    )
    if now is None or new is None or new >= now:
        return {"means": means, "do": f"Look at what you charge for {name} before a customer asks why it costs more."}
    do = (
        f"Charge {plain_money(new, cur)} instead of {plain_money(now, cur)} for {what} on new offers. "
        f"If {who_goes(e)} and a lower price keeps half of them, you earn more than by leaving the price"
    )
    do += f"; don't go under {plain_money(lowest, cur)}." if lowest and lowest < new else "."
    if row.kind == "release" and row.price_minor is not None:
        its = "It is free" if row.price_minor == 0 else f"Its own price is {row.price_text}"
        do += f" {its}, so you could also use it yourself to do this work for less."
    return {"means": means, "do": do}


# ---------------------------------------------------------------- what is watched


async def sync_watch(session: AsyncSession, business: Business, sells: Sells) -> list[Watch]:
    """The kinds of work it sells, filled in by themselves; what a person switched off stays off."""
    rows = list(await session.scalars(select(Watch).order_by(Watch.created_at, Watch.id)))
    have = {(w.kind, w.value) for w in rows}
    for k in sells.kinds:
        if ("work", k) not in have:
            row = Watch(business_id=business.id, kind="work", value=k, label=work.name_of(k), origin="auto")
            session.add(row)
            rows.append(row)
    gone = [
        w for w in rows if w.kind == "work" and w.origin == "auto" and w.active and w.value not in sells.kinds and w.id
    ]
    for w in gone:
        await session.delete(w)
        rows.remove(w)
    await session.flush()
    return rows


async def add_watch(session: AsyncSession, business: Business, kind: str, value: str, user_id: uuid.UUID) -> Watch:
    value = clean(value, 500)
    label = value
    if kind == "work":
        if work.get(value) is None:
            raise ValidationFailed("Pick a kind of work from the list")
        label = work.name_of(value)
    elif kind == "words":
        value = label = clean(value, 60).lower()
        if len(value) < 3:
            raise ValidationFailed("Write at least three letters")
        if "@" in value or sum(ch.isdigit() for ch in value) >= 6:
            raise ValidationFailed("These words are sent to public sites: leave out names, addresses and numbers")
    elif kind == "page":
        if "://" not in value:
            value = f"https://{value}"
        if not sources.web_address(value):
            raise ValidationFailed("Paste the full address of the page, starting with https://")
        label = (urlsplit(value).hostname or value).removeprefix("www.")
    else:
        raise ValidationFailed("Watch a kind of work, some words or a page")
    found = await session.scalar(select(Watch).where(Watch.kind == kind, Watch.value == value))
    if found is not None:
        found.active, found.origin = True, "person"
        return found
    if (await session.scalar(select(func.count()).select_from(Watch).where(Watch.kind != "work")) or 0) >= MAX_WATCH:
        raise ValidationFailed(f"You can watch {MAX_WATCH} words and pages. Remove one first.")
    row = Watch(business_id=business.id, kind=kind, value=value, label=label[:120], origin="person", added_by=user_id)
    session.add(row)
    await session.flush()
    return row


async def remove_watch(session: AsyncSession, watch_id: uuid.UUID) -> None:
    row = await session.get(Watch, watch_id)
    if row is None:
        raise NotFound("That is no longer watched")
    if row.kind == "work":
        row.active = False  # kept, so it isn't filled in again by itself
    else:
        await session.delete(row)


# ---------------------------------------------------------------- setting the world beside the business


def _score(i: WorldItem) -> float:
    s = i.signals or {}
    return (
        5.0 * (i.status == "checked")
        + 3.0 * (i.strength == "strong")
        + 2.0 * bool(s.get("big_maker"))
        + min(float(s.get("stories") or 1), 5) * 0.5
        + min(float(s.get("votes") or 0) / 300, 2)
    )


def _place(item: WorldItem) -> str:
    source = sources.get(item.source)
    if item.source == "person":
        return "Our team"
    where = str((item.signals or {}).get("where") or "")
    return where or (source.name if source else "A feed our team follows")


def _copy(row: Outside, i: WorldItem, kind: str) -> None:
    row.kind, row.work, row.title, row.says, row.url = i.kind, kind, plain_title(i.title), i.summary, i.url
    row.source, row.published_on, row.strength = _place(i)[:80], i.published_on, i.strength
    row.price_text, row.price_minor = i.price_text, i.price_minor
    row.price_currency, row.price_per = i.price_currency, i.price_per
    row.checked, row.note = i.status == "checked", i.note


async def _reach(session: AsyncSession, row: Outside) -> None:
    if row.item_id is None:
        return
    state = row.answer or row.state
    stmt = insert(WorldReach).values(item_id=row.item_id, business_id=row.business_id, state=state)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[WorldReach.item_id, WorldReach.business_id], set_={"state": state, "updated_at": utcnow()}
        )
    )


async def match(session: AsyncSession, business: Business, sells: Sells, today: date) -> list[Outside]:
    """Bring this business's list in line with what is known outside. Returns what it has to be told now."""
    now = utcnow()
    watch = await sync_watch(session, business, sells)
    kinds = list(sells.kinds)
    words = [w.value for w in watch if w.kind == "words" and w.active]
    mine = {o.key: o for o in await session.scalars(select(Outside).where(Outside.state != "old").with_for_update())}
    items = list(
        await session.scalars(
            select(WorldItem)
            .where(WorldItem.seen_at > now - timedelta(days=FRESH_DAYS))
            .order_by(WorldItem.seen_at.desc())
            .limit(3000)
        )
    )
    known = {str(i.id) for i in items}
    lost = [o.item_id for o in mine.values() if o.item_id is not None and str(o.item_id) not in known]
    if lost:
        items += list(await session.scalars(select(WorldItem).where(WorldItem.id.in_(lost))))
    ready: dict[str, list[tuple[float, Outside]]] = {}
    for i in items:
        row = mine.get(str(i.id))
        if i.status == "dropped":
            if row is not None and not row.answer:
                row.state = "old"
                await _reach(session, row)
            continue
        here = not i.countries or (business.country or "") in i.countries
        kind = next((k for k in kinds if k in i.work), None)
        said = f"{i.title}. {i.summary}"
        if kind is None:
            term = next((w for w in words if w in i.found_by or work.phrase_in(w, said)), None)
            kind = f"words:{term}"[:100] if term else None
        if row is None:
            if kind is None or not here:
                continue
            row = Outside(business_id=business.id, key=str(i.id), item_id=i.id, found_on=today, state="waiting")
            _copy(row, i, kind)
            session.add(row)
            await session.flush()
            await _reach(session, row)
        else:
            _copy(row, i, kind or row.work)
        if row.state == "waiting":
            if row.checked or row.strength == "strong":
                ready.setdefault(row.work, []).append((_score(i), row))
            elif (today - row.found_on).days > WAIT_DAYS:
                row.state = "old"
                await _reach(session, row)
    told_today = await session.execute(
        select(Outside.work, func.count())
        .where(Outside.told_at > now - timedelta(hours=QUIET_HOURS))
        .group_by(Outside.work)
    )
    already = {str(k): int(n) for k, n in told_today.all()}
    tell: list[Outside] = []
    for kind, rows in ready.items():
        room = max(NEW_A_DAY - already.get(kind, 0), 0)
        for _, row in sorted(rows, key=lambda x: (-x[0], str(x[1].id))):
            if row.checked or room > 0:
                tell.append(row)
                room -= not row.checked
    await session.flush()
    return tell


async def tell(session: AsyncSession, business: Business, rows: list[Outside], sells: Sells, today: date) -> None:
    """Tell the business: into its list, with the figures as they stand, and one notice for the lot."""
    if not rows:
        return
    now = utcnow()
    recent = await session.scalar(select(func.max(Outside.told_at)))
    money = await read_money(session, business, sells)
    weight: list[tuple[float, Outside, dict[str, Any]]] = []
    for row in rows:
        e = effect(row, sells, money, today)
        row.state, row.told_at, row.effect = "told", now, e
        await _reach(session, row)
        weight.append(((e["share"] or 0) + 0.3 * row.checked + 0.2 * (row.kind in ("release", "price")), row, e))
        await append(
            session,
            business_id=business.id,
            type="strategy.outside.told",
            actor=AGENT,
            subject=("outside", row.id),
            data={"outside_id": str(row.id), "work": row.work[:100], "kind": row.kind, "checked": row.checked},
        )
    if recent is not None and now - recent < timedelta(hours=QUIET_HOURS) and not any(r.checked for r in rows):
        return
    _, best, e = max(weight, key=lambda x: x[0])
    said = meaning(best, e)
    more = f" And {len(rows) - 1} more that touch{'es' * (len(rows) == 2)} what you do." if len(rows) > 1 else ""
    await notify(
        session,
        business.id,
        kind="strategy.outside",
        level="warning" if (e["share"] or 0) >= BIG_SHARE and best.kind in ("release", "price") else "info",
        title=f"New outside: {best.title}"[:200],
        body=f"{said['means']} {said['do']}{more}".strip(),
        link=f"/what-if?tab=world&item={best.id}",
    )


# ---------------------------------------------------------------- pages someone watches


async def read_pages(services: Services, business_id: uuid.UUID, today: date) -> int:
    """Look at each watched page once a day and note when a price on it changed."""
    async with services.db.tenant(business_id) as session:
        pages = [
            (w.id, w.value)
            for w in await session.scalars(select(Watch).where(Watch.kind == "page", Watch.active).order_by(Watch.id))
            if (w.seen or {}).get("read_on") != today.isoformat()
        ]
    changed = 0
    for watch_id, url in pages[:MAX_WATCH]:
        problem, prices = "", []
        try:
            page = await fetch_public(url)
            if page.status != 200:
                problem = f"The page answered {page.status}"
            else:
                from projectx.spine.mailbox.parse import html_to_text

                prices = prices_on(html_to_text(page.text))
                problem = "" if prices else "No price can be read on this page"
        except (ValidationFailed, OSError, httpx.HTTPError) as exc:
            problem = str(exc)[:200] or "The page could not be opened"
        except Exception as exc:  # the guarded fetch raises its own network errors
            problem = f"The page could not be opened ({type(exc).__name__})"
        async with services.db.tenant(business_id) as session:
            w = await session.get(Watch, watch_id, with_for_update=True)
            if w is None:
                continue
            before = list((w.seen or {}).get("prices") or [])
            if problem:
                w.seen = {**(w.seen or {}), "read_on": today.isoformat(), "problem": problem}
                continue
            w.seen = {"prices": prices, "read_on": today.isoformat(), "problem": ""}
            new = [p for p in prices if p not in before]
            old = [p for p in before if p not in prices]
            if not before or not (new or old):
                continue
            changed += 1
            mark = hashlib.sha256("|".join(prices).encode()).hexdigest()[:16]
            row = Outside(
                business_id=business_id,
                key=f"page:{w.id}:{mark}",
                watch_id=w.id,
                kind="price",
                work="",
                title=f"{w.label} changed a price on the page you watch"[:300],
                says=" ".join(
                    x
                    for x in (
                        f"New on the page: {', '.join(new[:6])}." if new else "",
                        f"No longer there: {', '.join(old[:6])}." if old else "",
                    )
                    if x
                )[:1000],
                url=url[:800],
                source=w.label[:80],
                found_on=today,
                strength="strong",
                state="waiting",
            )
            known = await session.scalar(select(Outside.id).where(Outside.key == row.key))
            if known is None:
                session.add(row)
    return changed


# ---------------------------------------------------------------- the job


async def look(services: Services, business_id: uuid.UUID) -> dict[str, Any]:
    """One look at the world for one business: what it sells, what is new about that, and what it has to know."""
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None or business.status != "active":
            return {"status": "skipped"}
        today = today_in(business.timezone)
    if services.settings.world_enabled:
        await read_pages(services, business_id, today)
    async with services.db.tenant(business_id) as session:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"outside:{business_id}"}
        )
        business = await session.get(Business, business_id)
        assert business is not None
        sold = await selling.read(session, business)
        rows = await match(session, business, sold, today)
        pages = select(Outside).where(Outside.item_id.is_(None), Outside.state == "waiting")
        rows += list(await session.scalars(pages.order_by(Outside.created_at)))
        await tell(session, business, rows, sold, today)
        words = await session.scalars(select(Watch.value).where(Watch.kind == "words", Watch.active))
        await collect.want(session, sold.kinds, list(words))
        await figures.want(session, business.country, business.currency, await _currencies(session) | {"USD"})
        return {"status": "ok", "kinds": len(sold.kinds), "told": len(rows)}


async def _currencies(session: AsyncSession) -> set[str]:
    from projectx.modules.finance.models import Bill, Invoice
    from projectx.spine.twin.models import Deal

    out: set[str] = set()
    for model in (Deal, Invoice, Bill):
        out |= {str(c).upper() for c in await session.scalars(select(model.currency).distinct()) if c}
    return out


@job("strategy.outside.look", max_attempts=3, timeout_s=300, priority=120)
async def look_job(ctx: JobContext) -> dict[str, Any] | None:
    from projectx.modules.strategy.engine import opinions

    business_id = ctx.require_business()
    out = await look(ctx.services, business_id)
    if out.get("told"):
        async with ctx.services.db.tenant(business_id) as session:
            await opinions.queue_look(session, business_id, "outside")
    return out


async def queue_look(session: AsyncSession, business_id: uuid.UUID, *, soon: bool = False) -> None:
    """Someone asked: now. Something new came in: once the other sources have had their turn, so a round at all of
    them makes one look."""
    now = utcnow()
    bucket = int(now.timestamp() // (20 if soon else 3 * 3600))
    await enqueue(
        session,
        "strategy.outside.look",
        {},
        business_id=business_id,
        run_at=None if soon else now + timedelta(minutes=NEWS_WAIT_MIN),
        idempotency_key=f"outside:{business_id}:{'now' if soon else 'news'}:{bucket}",
    )


@collect.when_news
async def on_news(session: AsyncSession) -> None:
    """Something new outside: every active business has a look. A look is a few small reads."""
    for business_id in await session.scalars(select(Business.id).where(Business.status == "active")):
        await queue_look(session, business_id)


# ---------------------------------------------------------------- what the screens read and do


def view(row: Outside, e: dict[str, Any]) -> dict[str, Any]:
    said = meaning(row, e)
    return {
        "id": str(row.id),
        "kind": row.kind,
        "work": row.work,
        "work_name": work.name_of(row.work) if row.work else "",
        "title": row.title,
        "says": row.says,
        "url": sources.web_address(row.url),
        "source": row.source,
        "published_on": row.published_on.isoformat() if row.published_on else None,
        "found_on": row.found_on.isoformat(),
        "price_text": row.price_text,
        "checked": row.checked,
        "note": row.note,
        "state": row.state,
        "answer": row.answer,
        "told_at": row.told_at.isoformat() if row.told_at else None,
        "means": said["means"],
        "do": said["do"],
        "effect": e,
    }


def _weight(row: Outside, e: dict[str, Any], today: date) -> float:
    age = (today - row.found_on).days
    return (
        2.0 * (e["share"] or 0)
        + (1.0 if e["shows"] == "showing" else 0)
        + 0.5 * row.checked
        + 0.4 * (row.kind in ("release", "price"))
        - age / 30
    )


async def listing(session: AsyncSession, business: Business, *, answered: bool = False) -> list[dict[str, Any]]:
    """What the business was told and hasn't answered, what matters most first; or what it has answered."""
    today = today_in(business.timezone)
    want = select(Outside).where(Outside.state == ("answered" if answered else "told"))
    rows = list(await session.scalars(want.order_by(Outside.told_at.desc()).limit(100)))
    if not rows:
        return []
    sold = await selling.read(session, business)
    money = await read_money(session, business, sold)
    seen = [(r, effect(r, sold, money, today)) for r in rows]
    if not answered:
        seen.sort(key=lambda x: -_weight(x[0], x[1], today))
    return [view(r, e) for r, e in seen]


async def answer(
    session: AsyncSession, business: Business, outside_id: uuid.UUID, said: str, user_id: uuid.UUID | None
) -> Outside:
    if said not in ANSWERS:
        raise ValidationFailed("Say that you watch it, that it isn't about you, or what you did")
    row = await session.get(Outside, outside_id, with_for_update=True)
    if row is None or row.state not in ("told", "answered"):
        raise NotFound("That is no longer on your list")
    row.state, row.answer, row.answered_at, row.answered_by = "answered", said, utcnow(), user_id
    await session.flush()
    await _reach(session, row)
    await append(
        session,
        business_id=business.id,
        type="strategy.outside.answered",
        actor=Actor.user(user_id) if user_id else AGENT,
        subject=("outside", row.id),
        data={"outside_id": str(row.id), "answer": said},
    )
    return row


async def new_price(
    session: AsyncSession,
    business: Business,
    outside_id: uuid.UUID,
    line: str,
    new_minor: int,
    *,
    test: bool,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    """A lower price for one line because of this: on half of the new offers first, or as the usual price card,
    which waits for a yes."""
    row = await session.get(Outside, outside_id)
    if row is None or row.state not in ("told", "answered"):
        raise NotFound("That is no longer on your list")
    if new_minor <= 0:
        raise ValidationFailed("The new price must be more than nothing")
    out: dict[str, Any] = {"test_id": None, "decision_id": None}
    if test:
        out["test_id"] = str((await steering.start_test(session, business, line, new_minor, 10)).id)
    else:
        sold = await selling.read(session, business)
        e = effect(row, sold, await read_money(session, business, sold), today_in(business.timezone))
        name = str(e["work_name"]).lower()
        why = f"New outside: “{row.title[:160]}”." + (f" It does {name}." if name else "")
        lowest = next((x["lowest_minor"] for x in e["lines"] if x["name"] == line), None)
        if lowest:
            why += (
                f" If {who_goes(e)} and a lower price keeps half of them, anything down to "
                f"{plain_money(lowest, business.currency)} earns more than leaving the price."
            )
        out["decision_id"] = str(await steering.propose_change(session, business, line, new_minor, why=why))
    await answer(session, business, outside_id, "acted", user_id)
    return out


# ---------------------------------------------------------------- the simulation's own opinion about it


async def strongest(session: AsyncSession, business: Business, sells: Sells) -> tuple[Outside, dict[str, Any]] | None:
    """What was told, isn't answered and matters most today, if it matters enough for an opinion."""
    today = today_in(business.timezone)
    fresh = select(Outside).where(
        Outside.state == "told",
        Outside.kind.in_(("release", "price")),
        Outside.work != "",
        Outside.found_on > today - timedelta(days=FRESH_DAYS),
    )
    rows = list(await session.scalars(fresh.order_by(Outside.told_at.desc()).limit(60)))
    if not rows:
        return None
    money = await read_money(session, business, sells)
    seen = [(r, effect(r, sells, money, today)) for r in rows]
    best = max(seen, key=lambda x: (_weight(x[0], x[1], today), str(x[0].id)))
    return best if best[1]["share"] is None or best[1]["share"] > 0 else None


async def judge(session: AsyncSession, business: Business, claim: dict[str, Any]) -> tuple[str, str]:
    """The opinion said some customers might go to it. Did fewer such deals get won?"""
    sold = await selling.read(session, business)
    deals = (await read_money(session, business, sold)).by_work.get(str(claim.get("work")), [])
    since, until = date.fromisoformat(claim["from"]), date.fromisoformat(claim["to"])
    before = [d for d in deals if since - timedelta(days=182) <= d.on < since]
    after = [d for d in deals if since <= d.on < until]
    if len(before) < MIN_CLOSED or len(after) < MIN_CLOSED:
        return "cannot_tell", "Too few such deals closed on either side to see a difference."
    was, now = (sum(d.won for d in x) / len(x) for x in (before, after))
    said = f"It said some of these customers might go to it; you won {now:.0%} of such deals, {was:.0%} before."
    return ("held" if now < was * SHOWS else "missed"), said


async def when_told(session: AsyncSession) -> datetime | None:
    return await session.scalar(select(func.max(Outside.told_at)))
