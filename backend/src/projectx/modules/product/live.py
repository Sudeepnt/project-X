"""The living website: a client's site that notices a visitor, remembers them, and leads them back to what they
looked at, honestly.

How it works, in order:

- The page itself never changes: it is the approved, published page, the same for everyone, and it can be cached.
  A small script from the site's own address makes one small call (`report`), and the answer says what to change
  for this visitor: a line of approved words, the main button, or published content in a different order.
- Memory is one row per browser (`SiteVisitor`), found by the hash of a random token in a first-party cookie. The
  cookie holds nothing else. The row holds pages and offers that exist on the published site, never anything typed.
- Consent sits inside that row, per purpose (remember, personalise, measure, contact), with where the answer came
  from and which notice was shown. `may(visitor, purpose)` is the one question every write and every change asks.
  A browser that sends Global Privacy Control or Do Not Track is not remembered at all.
- What to show is chosen by plain code (`choose`), from the registry in `live_nudges.py`. No model is called while a
  visitor waits. A line that states a fact shows only while the business's own records prove it (`FACTS`).
- Words come from the approved copy (`published["live"]`): they go live through the publish decision and in no
  other way. Switching the living site off is instant; so is switching it back on, because the words were approved.
- When a visitor sends the contact form, the memory joins the contact: the business sees what they looked at, and
  the founder gets counts (`SiteCount` holds numbers only).

Free-form shapes stored here carry `"v": 1`.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
import uuid
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel import keys
from projectx.kernel.errors import RateLimited, ValidationFailed
from projectx.kernel.ids import uuid7
from projectx.kernel.time import utcnow
from projectx.modules.product import live_nudges as reg
from projectx.modules.product.live_nudges import BY_KEY, NOTICE_VERSION, NUDGES, SYSTEM_LINES, Nudge
from projectx.modules.product.models import Site, SiteCount, SiteVisitor
from projectx.modules.product.offers import offers_in
from projectx.spine.bus import BusContext, on
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from projectx.services import Services

COOKIE = "pxs"
REFUSED = "no"  # the cookie's value for a visitor who said no: it names nobody
PURPOSES = ("remember", "personalise", "measure", "contact")
VISIT_GAP = timedelta(minutes=30)
MAX_REPORT_BYTES = 2048
REPORTS_PER_MINUTE = 240  # per address and site
NEW_PER_HOUR = 30  # new memories per address and site
NEW_PER_DAY = 20_000  # new memories per site; past this the site still serves, it just stops remembering new people
COUNTS_KEPT_DAYS = 760
BATCH = 1000
FACT_FRESH = timedelta(days=3)
# Where a visitor must say yes before a site may remember them (the EEA, the United Kingdom and Switzerland). A
# country is added here, in one place; nothing else in the code names a country.
ASK_FIRST = frozenset(
    {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU"}
    | {"MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO", "GB", "CH"}
)
_BOT_UA = re.compile(
    r"bot|crawl|spider|slurp|facebookexternalhit|preview|monitor|curl|wget|python-requests|httpx|headless|lighthouse",
    re.IGNORECASE,
)
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
_CLICK = re.compile(r"[A-Za-z0-9_-]{6,32}")
_SAFE = re.compile(r"[^a-z0-9._-]+")

DEFAULTS: dict[str, Any] = {
    "v": 1,
    "on": False,
    "consent": "auto",  # auto: ask where the law needs a yes, tell elsewhere | always: ask everyone
    "retention_days": 90,
    "holdout_percent": 10,
    "nudges": {},
    "lines": {},
    "facts": {},
}
RETENTION_RANGE = (7, 365)
HOLDOUT_RANGE = (0, 50)


# ---------------------------------------------------------------- settings and words


def config(site_live: dict[str, Any] | None) -> dict[str, Any]:
    return {**DEFAULTS, **(site_live or {})}


def switches(cfg: dict[str, Any]) -> dict[str, bool]:
    chosen = cfg.get("nudges") or {}
    return {n.key: bool(chosen.get(n.key, n.on)) for n in NUDGES}


def draft_lines(cfg: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """The words as the founder last left them: the defaults, with their own edits on top."""
    lines = reg.default_lines()
    for key, variants in (cfg.get("lines") or {}).items():
        if key in lines and variants:
            lines[key] = variants
    return lines


def approved_lines(published: dict[str, Any] | None) -> dict[str, list[dict[str, str]]] | None:
    """The words visitors may see: only what went live through an approved decision."""
    live = (published or {}).get("live")
    if not isinstance(live, dict) or not live.get("lines"):
        return None
    lines: dict[str, list[dict[str, str]]] = live["lines"]
    return lines


def is_live(cfg: dict[str, Any], published: dict[str, Any] | None) -> bool:
    return bool(cfg.get("on")) and approved_lines(published) is not None


def check_lines(lines: Any) -> dict[str, list[dict[str, str]]]:
    """The founder's own wording for the lines, checked. Returns it in the stored shape."""
    if not isinstance(lines, dict):
        raise ValidationFailed("The lines aren't in a shape we can read")
    out: dict[str, list[dict[str, str]]] = {}
    for key, variants in lines.items():
        nudge = BY_KEY.get(str(key))
        if nudge is None or not nudge.has_words:
            raise ValidationFailed(f"There is no line called {str(key)[:40]!r}")
        if not isinstance(variants, list) or not 1 <= len(variants) <= reg.MAX_VARIANTS:
            raise ValidationFailed(f"“{nudge.title}” takes one to {reg.MAX_VARIANTS} wordings")
        kept = []
        for index, variant in enumerate(variants):
            if not isinstance(variant, dict):
                raise ValidationFailed(f"“{nudge.title}”: each wording has a line and a button")
            words, button = str(variant.get("text") or "").strip(), str(variant.get("button") or "").strip()
            reg.check_words(nudge, words, button)
            kept.append({"id": "abc"[index], "text": words, "button": button})
        out[nudge.key] = kept
    return out


# ---------------------------------------------------------------- consent


def may(visitor: SiteVisitor | None, purpose: str) -> bool:
    """The one question asked before anything is remembered, changed, counted per visitor or joined to a contact.
    No record, no answer or a no all mean no."""
    if visitor is None:
        return False
    answer = ((visitor.consent or {}).get("purposes") or {}).get(purpose)
    return bool(isinstance(answer, dict) and answer.get("ok") is True)


def grant(visitor: SiteVisitor, purposes: Iterable[str], *, source: str, now: datetime, ok: bool = True) -> None:
    """Write an answer into the visitor's record: which purposes, where it came from (banner, notice, form), which
    notice they were shown, when."""
    record = dict(visitor.consent or {})
    answers = dict(record.get("purposes") or {})
    for purpose in purposes:
        answers[purpose] = {"ok": ok, "from": source, "at": now.isoformat(), "notice": NOTICE_VERSION}
    visitor.consent = {"v": 1, "purposes": answers}


def needs_yes(cfg: dict[str, Any], business_country: str | None, visitor_country: str | None) -> bool:
    """Whether this visitor must say yes before the site remembers them. Unknown counts as yes-needed."""
    if cfg.get("consent") == "always":
        return True
    if visitor_country and visitor_country.upper() in ASK_FIRST:
        return True
    if not business_country:
        return True
    return business_country.upper() in ASK_FIRST


# ---------------------------------------------------------------- choosing what this visitor sees (plain code)


@dataclass(frozen=True)
class Seen:
    """What the chooser knows about a visitor. Nothing here names a person."""

    visitor: str  # the row's id, used only to keep a visitor on one wording
    visits: int
    views: int
    interest: str | None  # the key of the offer they looked at most
    enquired: bool
    shown: dict[str, Any] = field(default_factory=dict)
    hidden: frozenset[str] = frozenset()


def _applies(nudge: Nudge, seen: Seen) -> bool:
    returning = seen.visits >= 2
    if nudge.who == "enquired":
        return seen.enquired
    if seen.enquired:
        return nudge.who == "everyone"  # someone who already wrote is not pushed again
    if nudge.who == "returning_interested":
        return returning and seen.interest is not None
    if nudge.who == "returning":
        return returning and seen.interest is None
    if nudge.who == "interested":
        return seen.interest is not None
    return nudge.who == "everyone"


def _within_caps(nudge: Nudge, seen: Seen) -> bool:
    if nudge.key in seen.hidden:
        return False
    record = seen.shown.get(nudge.key) or {}
    if record.get("view") == seen.views:
        return True  # already on this very page view: it stays
    this_visit = record.get("visit") == seen.visits
    if nudge.max_visits and not this_visit and int(record.get("visits", 0)) >= nudge.max_visits:
        return False
    return not (
        nudge.max_views_per_visit and this_visit and int(record.get("in_visit", 0)) >= nudge.max_views_per_visit
    )


def _variant(variants: list[dict[str, str]], nudge: Nudge, seen: Seen) -> dict[str, str]:
    kept = (seen.shown.get(nudge.key) or {}).get("v")
    for variant in variants:
        if variant.get("id") == kept:
            return variant
    pick = int(hashlib.sha256(f"{seen.visitor}:{nudge.key}".encode()).hexdigest()[:8], 16) % len(variants)
    return variants[pick]


def _moves(nudge: Nudge, page: dict[str, Any], offer: dict[str, Any], seen: Seen) -> list[dict[str, str]]:
    from projectx.modules.product.offers import offer_key

    sections = page.get("sections") or []
    kinds = [s.get("type") for s in sections]
    services = next(
        (
            i
            for i, s in enumerate(sections)
            if s.get("type") == "services"
            and any(offer_key(str(it.get("title") or "")) == offer["key"] for it in s.get("items") or [])
        ),
        None,
    )
    if services is None:
        return []
    moves: list[dict[str, str]] = []
    if nudge.key == "offer_first":
        first = offer_key(str((sections[services].get("items") or [{}])[0].get("title") or ""))
        if first != offer["key"]:
            moves.append({"el": f"px-o-{offer['key']}", "to": "first"})
        hero = kinds.index("hero") if "hero" in kinds else None
        if seen.visits >= 2 and hero is not None and services > hero + 1:
            moves.append({"el": f"px-s-{services}", "after": f"px-s-{hero}"})
    elif nudge.key == "proof_up" and "proof" in kinds:
        proof = kinds.index("proof")
        if proof != services + 1:
            moves.append({"el": f"px-s-{proof}", "after": f"px-s-{services}"})
        name = offer["name"].lower()
        for j, item in enumerate(sections[proof].get("items") or []):
            if j and name in f"{item.get('title', '')} {item.get('text', '')}".lower():
                moves.append({"el": f"px-p-{proof}-{j}", "to": "first"})
                break
    return moves


def choose(
    *,
    page: dict[str, Any],
    offers: dict[str, dict[str, Any]],
    lines: dict[str, list[dict[str, str]]],
    on: dict[str, bool],
    facts: dict[str, Any],
    seen: Seen,
    base: str,
    business_name: str,
    now: datetime,
) -> list[dict[str, Any]]:
    """What changes on this page for this visitor, as a short list the script applies. Pure: no database, no model.
    At most one push (a line that leads toward getting in touch) is chosen, the highest priority that still may
    show; quiet changes (the main button, the order, a proved fact) come with it."""
    offer = offers.get(seen.interest) if seen.interest else None
    values: dict[str, Any] = {"business": business_name, "offer": offer["name"] if offer else None}
    for name, fact in (facts or {}).items():
        values[name] = fact.get("value") if fresh(fact, now) else None
    changes: list[dict[str, Any]] = []
    pushed = False
    on_contact = page.get("slug") == "contact"
    for nudge in sorted(NUDGES, key=lambda n: -n.priority):
        if not on.get(nudge.key) or not _applies(nudge, seen) or not _within_caps(nudge, seen):
            continue
        if on_contact and nudge.goes_to == "contact":
            continue  # they are already on the contact page: nothing to lead them to
        if nudge.slot == "order":
            moves = _moves(nudge, page, offer, seen) if offer else []
            if moves:
                changes.append({"nudge": nudge.key, "slot": "order", "variant": "", "moves": moves})
            continue
        variants = lines.get(nudge.key)
        if not variants or (nudge.push and pushed):
            continue
        variant = _variant(variants, nudge, seen)
        text, button = reg.fill(variant.get("text", ""), values), reg.fill(variant.get("button", ""), values)
        if (nudge.text and not text) or (nudge.button and not button):
            continue  # a placeholder could not be filled (no offer, or a fact the records don't prove): no line
        href = ""
        if nudge.goes_to == "contact":
            href = f"{base}/contact" + (f"?about={offer['key']}" if offer and "offer" in nudge.placeholders else "")
        changes.append(
            {
                "nudge": nudge.key,
                "slot": nudge.slot,
                "variant": variant.get("id", "a"),
                "text": text,
                "button": button,
                "href": href,
            }
        )
        pushed = pushed or nudge.push
    return changes


def fresh(fact: Any, now: datetime) -> bool:
    if not isinstance(fact, dict) or not fact.get("value") or not fact.get("at"):
        return False
    try:
        return now - datetime.fromisoformat(fact["at"]) <= FACT_FRESH
    except ValueError:
        return False


# ---------------------------------------------------------------- facts: read from records, or not shown


async def _reply_time(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> dict[str, Any] | None:
    """How fast the business answers, from its own support tickets of the last 30 days. Needs at least ten, and at
    least four in five answered within the time named; a ticket never answered counts against it."""
    from projectx.modules.ops.models import Ticket

    since = now - timedelta(days=30)
    rows = (
        await session.execute(select(Ticket.created_at, Ticket.first_response_at).where(Ticket.created_at >= since))
    ).all()
    if len(rows) < 10:
        return None
    for hours, words in ((1, "an hour"), (4, "four hours"), (24, "a day")):
        within = sum(1 for made, answered in rows if answered and answered - made <= timedelta(hours=hours))
        if within / len(rows) >= 0.8:
            return {"value": words, "n": len(rows), "at": now.isoformat()}
    return None


# name -> the function that reads it from records. A nudge whose words state a fact names one of these.
FACTS = {"reply_time": _reply_time}


async def measure_facts(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, read in FACTS.items():
        fact = await read(session, business_id, now)
        if fact is not None:
            out[name] = fact
    return out


# ---------------------------------------------------------------- the site as the visitor path needs it (cached)


@dataclass
class SiteCtx:
    business_id: uuid.UUID
    business_name: str
    slug: str
    tz: str
    country: str | None
    site_id: uuid.UUID
    published: dict[str, Any]
    cfg: dict[str, Any]
    offers: dict[str, dict[str, Any]]
    pages: dict[str, dict[str, Any]]
    read_at: float

    @property
    def live(self) -> bool:
        return is_live(self.cfg, self.published)

    def today(self) -> date:
        try:
            return datetime.now(ZoneInfo(self.tz)).date()
        except Exception:
            return utcnow().date()


CTX_TTL = 15.0
_CTX: dict[str, SiteCtx | None] = {}
_CTX_AT: dict[str, float] = {}


def forget_ctx(slug: str | None = None) -> None:
    """Drop what this process remembers about a site (after a switch or a publish), so the change shows at once
    here; other processes catch up within `CTX_TTL` seconds."""
    if slug is None:
        _CTX.clear()
        _CTX_AT.clear()
    else:
        _CTX.pop(slug, None)
        _CTX_AT.pop(slug, None)


async def site_ctx(services: Services, slug: str) -> SiteCtx | None:
    """The published site behind an address, or None when nothing is live there."""
    at = _CTX_AT.get(slug)
    if at is not None and time.monotonic() - at < CTX_TTL:
        return _CTX.get(slug)
    ctx: SiteCtx | None = None
    async with services.db.session() as session:
        business = await session.scalar(select(Business).where(Business.slug == slug, Business.status == "active"))
    if business is not None:
        async with services.db.tenant(business.id) as session:
            site = await session.scalar(select(Site).order_by(Site.published_at.desc().nulls_last(), Site.created_at))
            if site is not None and site.published:
                pages = list(site.published.get("pages") or [])
                ctx = SiteCtx(
                    business_id=business.id,
                    business_name=str(site.published.get("name") or business.name),
                    slug=business.slug,
                    tz=business.timezone,
                    country=business.country,
                    site_id=site.id,
                    published=site.published,
                    cfg=config(site.live),
                    offers={o["key"]: o for o in offers_in(pages)},
                    pages={str(p.get("slug")): p for p in pages},
                    read_at=time.monotonic(),
                )
    if len(_CTX) > 5000:  # an address is whatever a stranger types; don't let the cache grow without end
        forget_ctx()
    _CTX[slug], _CTX_AT[slug] = ctx, time.monotonic()
    return ctx


def page_token(secret: str, site_id: uuid.UUID, ts: int) -> str:
    """Printed on every page; a report must carry it. So a report can only follow a real page load of this site."""
    return hmac.new(secret.encode(), f"live:{site_id}:{ts}".encode(), hashlib.sha256).hexdigest()[:24]


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- the one small call


Key = Annotated[str, StringConstraints(max_length=80)]


class Report(BaseModel):
    """What the page's script may send. Anything else is dropped; anything longer is refused."""

    model_config = ConfigDict(extra="ignore")

    v: int = 1
    do: Literal["view", "seen", "act", "consent", "forget", "me"]
    page: str = Field(default="home", max_length=41)
    t: int = 0
    k: str = Field(default="", max_length=32)
    offers: list[Key] = Field(default_factory=list, max_length=12)  # cards that were on screen for a while
    read: list[Key] = Field(default_factory=list, max_length=12)  # cards the pointer rested on
    clicked: list[Key] = Field(default_factory=list, max_length=12)  # cards that were clicked or tapped
    nudge: str = Field(default="", max_length=40)
    variant: str = Field(default="", max_length=4)
    what: Literal["", "click", "hide"] = ""
    answer: Literal["", "yes", "no"] = ""
    about: str = Field(default="", max_length=80)
    src: dict[str, str] = Field(default_factory=dict, max_length=6)


def parse_report(raw: bytes) -> Report:
    try:
        return Report.model_validate_json(raw)
    except ValidationError as exc:
        raise ValidationFailed("That report can't be read") from exc


@dataclass(frozen=True)
class Caller:
    """What the request itself says about the browser. None of it is stored."""

    cookie: str | None
    user_agent: str
    address: str | None
    signal: bool  # Global Privacy Control or Do Not Track
    country: str | None
    language: str | None
    prefetch: bool
    base: str  # "" on the client's own domain, "/s/<name>" on ours


@dataclass
class Outcome:
    answer: dict[str, Any]
    set_cookie: str | None = None  # a new value for the cookie (a token, or REFUSED)
    clear_cookie: bool = False
    status: int = 200


def _plain(**extra: Any) -> dict[str, Any]:
    return {"v": 1, "live": False, "remembered": False, "ask": False, "changes": [], **extra}


def _about(ctx: SiteCtx, key: str | None) -> dict[str, Any]:
    """The offer a visitor is asking about, named for the contact form. It comes from the page's own address
    ("?about=…"), so it works for a visitor the site does not remember too."""
    if not key or key not in ctx.offers:
        return {}
    name = ctx.offers[key]["name"]
    return {"about": {"key": key, "name": name, "note": reg.fill(SYSTEM_LINES["about"], {"offer": name})}}


def is_bot(user_agent: str) -> bool:
    return not user_agent or bool(_BOT_UA.search(user_agent))


def _clean(value: Any, limit: int = 60) -> str:
    """A campaign tag or a host name, reduced to plain letters. Anything that looks like an address is dropped
    whole: a memory never holds something that could name a person."""
    text = str(value or "").strip().lower()
    return "" if "@" in text else _SAFE.sub("-", text)[:limit].strip("-")


def _looked(memory: dict[str, Any], offers: dict[str, Any]) -> list[str]:
    """The offers a visitor looked at that are still on the site, the one they cared about most first."""
    looked = {k: v for k, v in (memory.get("offers") or {}).items() if k in offers and isinstance(v, dict)}
    return sorted(looked, key=lambda k: (-int(looked[k].get("n", 0)), k))


async def bump(session: AsyncSession, ctx: SiteCtx, pairs: Iterable[tuple[str, str]]) -> None:
    """Add one to each (kind, key) count for today, in one statement. Numbers only."""
    tally = Counter((kind[:24], key[:120]) for kind, key in pairs)
    if not tally:
        return
    day = ctx.today()
    statement = pg_insert(SiteCount).values(
        [
            {
                "id": uuid7(),
                "business_id": ctx.business_id,
                "site_id": ctx.site_id,
                "day": day,
                "kind": kind,
                "key": key,
                "n": n,
            }
            for (kind, key), n in sorted(tally.items())
        ]
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=["site_id", "day", "kind", "key"], set_={"n": SiteCount.n + statement.excluded.n}
        )
    )


async def _throttled(session: AsyncSession, key: str, limit: int, window: timedelta) -> bool:
    from projectx.spine.identity.security import throttle

    try:
        await throttle(session, key, limit=limit, window=window)
    except RateLimited:
        return True
    return False


def _top_interest(memory: dict[str, Any], offers: dict[str, Any]) -> str | None:
    """The one offer this visitor cares about most, or None when nothing stands out. Three cards that were merely
    on the screen together are not interest in any of them: an offer has to be clearly ahead of the next (it was
    read on its own, rested on, opened or asked about)."""
    looked = _looked(memory, offers)
    if not looked:
        return None
    scores = memory.get("offers") or {}
    if len(looked) > 1 and int(scores[looked[0]].get("n", 0)) == int(scores[looked[1]].get("n", 0)):
        return None
    return looked[0]


def _note_interest(memory: dict[str, Any], key: str, weight: int, now: datetime) -> None:
    looked = dict(memory.get("offers") or {})
    entry = dict(looked.get(key) or {})
    entry["n"], entry["at"] = min(int(entry.get("n", 0)) + weight, 50), now.isoformat()
    looked[key] = entry
    if len(looked) > 8:  # keep the eight they cared about most
        for weakest in sorted(looked, key=lambda k: int(looked[k].get("n", 0)))[: len(looked) - 8]:
            looked.pop(weakest)
    memory["offers"] = looked


def _count_interest(memory: dict[str, Any], offers: dict[str, Any]) -> str | None:
    """The offer that now stands out for this visitor, the first time it does (so it is counted once)."""
    top = _top_interest(memory, offers)
    if top is None or memory["offers"][top].get("c"):
        return None
    memory["offers"] = {**memory["offers"], top: {**memory["offers"][top], "c": 1}}
    return top


def closely(memory: dict[str, Any], offers: dict[str, Any]) -> list[str]:
    """The offers a visitor looked at closely (not the ones that were merely on the screen), most cared-about
    first: what the team is told when the visitor writes."""
    top = _top_interest(memory, offers)
    scores = memory.get("offers") or {}
    return [k for k in _looked(memory, offers) if k == top or int(scores[k].get("n", 0)) >= 2]


def _seen_of(visitor: SiteVisitor, ctx: SiteCtx) -> Seen:
    memory = visitor.memory or {}
    return Seen(
        visitor=str(visitor.id),
        visits=visitor.visits,
        views=visitor.views,
        interest=_top_interest(memory, ctx.offers),
        enquired=visitor.enquired_at is not None,
        shown=dict(memory.get("shown") or {}),
        hidden=frozenset(memory.get("hidden") or []),
    )


def _me(visitor: SiteVisitor, ctx: SiteCtx) -> dict[str, Any]:
    """Exactly what is held about this browser, in the site's own names, for the visitor to read."""
    memory = visitor.memory or {}
    return {
        "pages": [str(ctx.pages[s].get("title") or s) for s in ctx.pages if s in (memory.get("pages") or {})],
        "offers": [ctx.offers[k]["name"] for k in _looked(memory, ctx.offers)],
        "visits": visitor.visits,
        "first": visitor.first_seen_at.isoformat(),
        "last": visitor.last_seen_at.isoformat(),
        "wrote": visitor.enquired_at.isoformat() if visitor.enquired_at else None,
    }


async def report(services: Services, slug: str, raw: bytes, caller: Caller) -> Outcome:
    """The page's one small call: take what the script saw, remember it if we may, and answer what to change."""
    data = parse_report(raw)
    ctx = await site_ctx(services, slug)
    if ctx is None or not ctx.live:
        return Outcome(_plain())
    if is_bot(caller.user_agent) or caller.prefetch:
        return Outcome(_plain())  # machines are welcome to read the page; they are not visitors
    age = time.time() - data.t
    signed = data.k.isascii() and any(
        hmac.compare_digest(data.k, page_token(key, ctx.site_id, data.t))
        for key in keys.checking(services.settings, "site")
    )
    if not signed or not -300 <= age <= 90_000:
        return Outcome(_plain())
    now = utcnow()
    token = caller.cookie if caller.cookie and _TOKEN.match(caller.cookie) else None
    counts: list[tuple[str, str]] = [("views", "")] if data.do == "view" else []
    async with services.db.tenant(ctx.business_id) as session:
        address = _address_key(caller.address, keys.signing(services.settings, "address"))
        if await _throttled(session, f"live:{ctx.site_id}:{address}", REPORTS_PER_MINUTE, timedelta(minutes=1)):
            return Outcome(_plain(), status=429)
        visitor = (
            await session.scalar(
                select(SiteVisitor)
                .where(SiteVisitor.token_hash == token_hash(token), SiteVisitor.site_id == ctx.site_id)
                .with_for_update()
            )
            if token
            else None
        )
        if caller.signal:
            # The browser said "do not remember me": nothing is kept, and anything kept before is deleted.
            if visitor is not None:
                await session.delete(visitor)
            await bump(session, ctx, counts)
            return Outcome(
                {**_plain(live=True), "signal": True, **_about(ctx, data.about)}, clear_cookie=caller.cookie is not None
            )
        if data.do == "forget" or (data.do == "consent" and data.answer == "no"):
            if visitor is not None:
                await session.delete(visitor)
                counts.append(("forgot", ""))
            if data.do == "consent":
                counts.append(("no", ""))
            await bump(session, ctx, counts)
            return Outcome({**_plain(live=True), "forgotten": data.do == "forget"}, set_cookie=REFUSED)
        said_yes = data.do == "consent" and data.answer == "yes"
        if visitor is None:
            ask = needs_yes(ctx.cfg, ctx.country, caller.country)
            refused = caller.cookie == REFUSED
            may_start = said_yes or (data.do == "view" and not ask and not refused)
            if not may_start:
                if ask and not refused and data.do == "view":
                    counts.append(("asked", ""))
                await bump(session, ctx, counts)
                return Outcome({**_plain(live=True), "ask": ask and not refused, **_about(ctx, data.about)})
            started = await _start(session, ctx, caller, address, source="banner" if said_yes else "notice", now=now)
            if started is None:
                await bump(session, ctx, counts)
                return Outcome(_plain(live=True))  # too many new visitors from one place: the plain site
            visitor, token = started
            counts += [("visitors", ""), ("visits", "")]
            if visitor.plain:
                counts.append(("plain_visitors", ""))
            if said_yes:
                counts.append(("yes", ""))
            fresh = True
        else:
            fresh = False
            if said_yes:
                grant(visitor, ("remember", "personalise", "measure"), source="banner", now=now)
                counts.append(("yes", ""))
        memory = dict(visitor.memory or {"v": 1})
        measure = may(visitor, "measure")
        if may(visitor, "remember"):
            if data.do == "view":
                if not fresh:
                    if now - visitor.last_seen_at > VISIT_GAP:
                        visitor.visits += 1
                        if measure:
                            counts += [("visits", ""), ("returning", "")]
                        if visitor.contact_id is not None and may(visitor, "contact"):
                            await enqueue(
                                session,
                                "product.site_visitor_returned",
                                {"visitor_id": str(visitor.id)},
                                business_id=ctx.business_id,
                                idempotency_key=f"site-return:{visitor.contact_id}:{ctx.today().isoformat()}",
                            )
                    visitor.views += 1
                visitor.last_seen_at = now
                if data.page in ctx.pages:
                    pages = dict(memory.get("pages") or {})
                    if data.page in pages or len(pages) < 12:
                        pages[data.page] = min(int(pages.get(data.page, 0)) + 1, 999)
                    memory["pages"] = pages
                    if measure:
                        counts.append(("page", data.page))
                if fresh and data.src:
                    source = {k: _clean(data.src.get(k)) for k in ("utm_source", "utm_campaign", "ref")}
                    click = str(data.src.get("pxc") or "")[:32]
                    source = {k: v for k, v in source.items() if v}
                    if _CLICK.fullmatch(click):
                        source["pxc"] = click
                    if source:
                        memory["source"] = source
            weights = [(k, 1) for k in data.offers] + [(k, 2) for k in data.read] + [(k, 3) for k in data.clicked]
            if data.do in ("view", "consent") and data.about:
                weights.append((data.about, 3))  # they pressed "Ask about this": the clearest sign of interest
            if data.do in ("view", "seen", "consent"):
                for key, weight in weights:
                    if key in ctx.offers:
                        _note_interest(memory, key, weight, now)
                stands_out = _count_interest(memory, ctx.offers) if weights else None
                if stands_out and measure:
                    counts.append(("interest", stands_out))
            if data.do == "act" and data.nudge in BY_KEY:
                shown = dict(memory.get("shown") or {})
                record = dict(shown.get(data.nudge) or {})
                variant = _clean(data.variant, 4) or str(record.get("v") or "a")
                if data.what == "click":
                    record["clicked"] = True
                    memory["last_click"] = f"{data.nudge}:{variant}"
                    if measure:
                        counts.append(("click", f"{data.nudge}:{variant}"))
                elif data.what == "hide":
                    memory["hidden"] = sorted({*(memory.get("hidden") or []), data.nudge})
                    if measure:
                        counts.append(("hide", f"{data.nudge}:{variant}"))
                shown[data.nudge] = record
                memory["shown"] = shown
            memory["v"] = 1
            visitor.memory = memory
        changes: list[dict[str, Any]] = []
        if may(visitor, "personalise") and not visitor.plain and data.page in ctx.pages:
            seen = _seen_of(visitor, ctx)
            changes = choose(
                page=ctx.pages[data.page],
                offers=ctx.offers,
                lines=approved_lines(ctx.published) or {},
                on=switches(ctx.cfg),
                facts=ctx.cfg.get("facts") or {},
                seen=seen,
                base=caller.base,
                business_name=ctx.business_name,
                now=now,
            )
            if data.do not in ("view", "consent"):
                # Content changes places only when a page opens, never under someone who is reading it.
                changes = [c for c in changes if c["slot"] != "order"]
            if may(visitor, "remember") and data.do in ("view", "seen", "act", "consent"):
                counts += _note_shown(visitor, changes, measure)
        answer: dict[str, Any] = {"v": 1, "live": True, "remembered": True, "ask": False, "changes": changes}
        answer |= _about(ctx, data.about)
        if data.do == "me":
            answer["me"] = _me(visitor, ctx)
        await bump(session, ctx, counts)
    return Outcome(answer, set_cookie=token)


def _address_key(address: str | None, secret: str) -> str:
    """A keyed hash of the caller's address, used only as a rate-limit key for a minute or an hour. Never stored
    with a visitor."""
    return hmac.new(secret.encode(), f"live:{address or 'unknown'}".encode(), hashlib.sha256).hexdigest()[:24]


async def _start(
    session: AsyncSession, ctx: SiteCtx, caller: Caller, address: str, *, source: str, now: datetime
) -> tuple[SiteVisitor, str] | None:
    """A new memory and the token its browser keeps, if this place has not started too many already."""
    if await _throttled(session, f"live-new:{ctx.site_id}:{address}", NEW_PER_HOUR, timedelta(hours=1)):
        return None
    today = await session.scalar(
        select(SiteCount.n).where(
            SiteCount.site_id == ctx.site_id,
            SiteCount.day == ctx.today(),
            SiteCount.kind == "visitors",
            SiteCount.key == "",
        )
    )
    if int(today or 0) >= NEW_PER_DAY:
        return None
    token = secrets.token_urlsafe(24)
    share = int(ctx.cfg.get("holdout_percent") or 0)
    visitor = SiteVisitor(
        id=uuid7(),
        business_id=ctx.business_id,
        site_id=ctx.site_id,
        token_hash=token_hash(token),
        first_seen_at=now,
        last_seen_at=now,
        visits=1,
        views=1,
        lang=caller.language,
        memory={"v": 1},
        consent={},
        plain=int(hashlib.sha256(token.encode()).hexdigest()[:8], 16) % 100 < share,
    )
    grant(visitor, ("remember", "personalise", "measure"), source=source, now=now)
    session.add(visitor)
    return visitor, token


def _note_shown(visitor: SiteVisitor, changes: list[dict[str, Any]], measure: bool) -> list[tuple[str, str]]:
    """Remember which lines this visitor was shown (for the caps and to keep them on one wording). The first time
    a visitor sees a line is counted once."""
    if not changes:
        return []
    memory = dict(visitor.memory or {})
    shown = dict(memory.get("shown") or {})
    counts: list[tuple[str, str]] = []
    for change in changes:
        record = dict(shown.get(change["nudge"]) or {})
        if record.get("view") == visitor.views:
            continue
        if not record.get("n") and measure:
            counts.append(("shown", f"{change['nudge']}:{change.get('variant') or ''}".rstrip(":")))
        if record.get("visit") != visitor.visits:
            record["visits"], record["in_visit"] = int(record.get("visits", 0)) + 1, 0
        record["n"] = int(record.get("n", 0)) + 1
        record["in_visit"] = int(record.get("in_visit", 0)) + 1
        record["visit"], record["view"] = visitor.visits, visitor.views
        if change.get("variant"):
            record["v"] = change["variant"]
        shown[change["nudge"]] = record
    memory["shown"] = shown
    visitor.memory = memory
    return counts


# ---------------------------------------------------------------- the contact form: the visitor joins the contact


async def form_visitor(session: AsyncSession, site_id: uuid.UUID, cookie: str | None) -> SiteVisitor | None:
    if not cookie or not _TOKEN.match(cookie):
        return None
    visitor: SiteVisitor | None = await session.scalar(
        select(SiteVisitor)
        .where(SiteVisitor.token_hash == token_hash(cookie), SiteVisitor.site_id == site_id)
        .with_for_update()
    )
    return visitor


async def attribution_for(session: AsyncSession, business_id: uuid.UUID, visitor: SiteVisitor | None) -> Any:
    """Where this visitor first came from (a tracked link, a campaign tag, or just the website), for the contact."""
    from projectx.modules.gtm.crm.lifecycle import Attribution
    from projectx.modules.gtm.growth.links import attribution_for_click

    source = ((visitor.memory or {}).get("source") or {}) if visitor is not None else {}
    if source.get("pxc"):
        found, _ = await attribution_for_click(session, business_id, source["pxc"])
        if found is not None:
            return found
    utm = {k: v for k, v in source.items() if k in ("utm_source", "utm_campaign")}
    return Attribution(platform=source.get("utm_source") or "website", utm=utm)


async def join_contact(
    session: AsyncSession,
    ctx: SiteCtx,
    business: Business,
    visitor: SiteVisitor | None,
    contact: Any,
    *,
    about: str,
    now: datetime,
) -> dict[str, Any]:
    """An enquiry arrived. Count it; and when the sender's browser is remembered, tie that memory to the contact so
    the business sees what they looked at, and credit the line that led here. Returns what to tell the team."""
    from projectx.modules.gtm.crm.lifecycle import Cause, record_touch
    from projectx.spine.ledger.service import Actor

    counts: list[tuple[str, str]] = [("enquiries", "")]
    about = about if about in ctx.offers else ""
    looked: list[str] = []
    visits = 0
    if visitor is not None:
        grant(visitor, ("contact",), source="form", now=now)  # the form says so, next to the Send button
        memory = dict(visitor.memory or {})
        looked = closely(memory, ctx.offers)
        visits = visitor.visits
        visitor.contact_id, visitor.enquired_at, visitor.last_seen_at = contact.id, now, now
        if may(visitor, "measure"):
            counts.append(("enquiries_remembered", ""))
            if visitor.visits >= 2:
                counts.append(("enquiries_returning", ""))
            if visitor.plain:
                counts.append(("plain_enquiries", ""))
            for key, record in (memory.get("shown") or {}).items():
                if key in BY_KEY and BY_KEY[key].key != "thanks" and isinstance(record, dict) and record.get("n"):
                    counts.append(("enquiry_after", f"{key}:{record.get('v') or ''}".rstrip(":")))
            if memory.get("last_click"):
                counts.append(("enquiry_click", str(memory["last_click"])))
            for key in {*looked, *([about] if about else [])}:
                counts.append(("enquiry_interest", key))
    if about:
        counts.append(("enquiry_about", about))
    await record_touch(
        session,
        business,
        contact,
        kind="form_submit",
        channel="website",
        data={"site_id": str(ctx.site_id), "about": about or None, "looked_at": looked, "visits": visits},
        cause=Cause("website_form", ctx.site_id, Actor.public()),
    )
    await bump(session, ctx, counts)
    return {
        "about": ctx.offers[about]["name"] if about else None,
        "looked_at": [ctx.offers[k]["name"] for k in looked],
        "visits": visits,
    }


@job("product.site_visitor_returned", max_attempts=3, timeout_s=60, priority=60)
async def visitor_returned(ctx: JobContext) -> dict[str, Any] | None:
    """Someone who already wrote is back on the site: one touch for the day (it raises their score, which is what
    starts the follow-ups the business set up) and a note to the team. At most once a day per contact."""
    from projectx.modules.gtm.crm.lifecycle import Cause, record_touch
    from projectx.spine.ledger.service import Actor
    from projectx.spine.notifications.service import notify
    from projectx.spine.twin.models import Contact

    business_id = ctx.require_business()
    async with ctx.services.db.tenant(business_id) as session:
        visitor = await session.get(SiteVisitor, uuid.UUID(ctx.payload["visitor_id"]))
        if visitor is None or visitor.contact_id is None or not may(visitor, "contact"):
            return None
        contact = await session.get(Contact, visitor.contact_id)
        business = await session.get(Business, business_id)
        site = await session.get(Site, visitor.site_id)
        if contact is None or contact.erased_at is not None or business is None or site is None:
            return None
        offers = {o["key"]: o["name"] for o in offers_in(list((site.published or {}).get("pages") or []))}
        looked = [offers[k] for k in closely(visitor.memory or {}, offers)]
        await record_touch(
            session,
            business,
            contact,
            kind="page_view",
            channel="website",
            data={"site_id": str(site.id), "visits": visitor.visits, "looked_at": looked},
            cause=Cause("website_visit", site.id, Actor.public()),
        )
        if not contact.next_action:
            contact.next_action = ("Back on your website" + (f", looking at {looked[0]}" if looked else ""))[:300]
        await notify(
            session,
            business_id,
            kind="website.return",
            title=f"{(contact.name or 'Someone who wrote to you')[:80]} is back on your website",
            body=f"Visit {visitor.visits}." + (f" Looked at {', '.join(looked[:3])}." if looked else ""),
            link=f"/gtm/contacts/{contact.id}",
        )
    return {"contact_id": str(contact.id)}


@on("gtm.contact.erased", "product.forget_site_visitor")
async def _contact_erased(ctx: BusContext) -> dict[str, Any] | None:
    """A contact asked to be erased: what the website remembered about their browsers goes too."""
    contact_id = uuid.UUID(str(ctx.data["id"]))
    async with ctx.services.db.tenant(ctx.business_id) as session:
        result = await session.execute(delete(SiteVisitor).where(SiteVisitor.contact_id == contact_id))
    return {"deleted": int(getattr(result, "rowcount", 0) or 0)}


# ---------------------------------------------------------------- forgetting: at once, and by the daily job


async def forget_everyone(session: AsyncSession, site_id: uuid.UUID) -> int:
    result = await session.execute(delete(SiteVisitor).where(SiteVisitor.site_id == site_id))
    return int(getattr(result, "rowcount", 0) or 0)


async def forget_old(services: Services, business_id: uuid.UUID, now: datetime | None = None) -> dict[str, int]:
    """Delete memories not seen for the site's `retention_days`, and counts past their keep time, in small batches
    (each its own transaction, so a big clear-out never holds a long lock)."""
    now = now or utcnow()
    async with services.db.tenant(business_id) as session:
        sites = [(s.id, config(s.live)) for s in (await session.execute(select(Site))).scalars()]
    out = {"visitors": 0, "counts": 0}
    for site_id, cfg in sites:
        days = max(RETENTION_RANGE[0], min(int(cfg.get("retention_days") or 90), RETENTION_RANGE[1]))
        cutoff = now - timedelta(days=days)
        while True:
            async with services.db.tenant(business_id) as session:
                ids = list(
                    (
                        await session.execute(
                            select(SiteVisitor.id)
                            .where(SiteVisitor.site_id == site_id, SiteVisitor.last_seen_at < cutoff)
                            .limit(BATCH)
                        )
                    ).scalars()
                )
                if ids:
                    await session.execute(delete(SiteVisitor).where(SiteVisitor.id.in_(ids)))
            out["visitors"] += len(ids)
            if len(ids) < BATCH:
                break
        old = (now - timedelta(days=COUNTS_KEPT_DAYS)).date()
        while True:
            async with services.db.tenant(business_id) as session:
                ids = list(
                    (
                        await session.execute(
                            select(SiteCount.id).where(SiteCount.site_id == site_id, SiteCount.day < old).limit(BATCH)
                        )
                    ).scalars()
                )
                if ids:
                    await session.execute(delete(SiteCount).where(SiteCount.id.in_(ids)))
            out["counts"] += len(ids)
            if len(ids) < BATCH:
                break
    return out


async def daily(services: Services, business_id: uuid.UUID) -> None:
    """The living site's part of the daily cycle (one small job per business): forget what is past its time, and
    read the facts again so a line that stopped being true comes off the site."""
    await forget_old(services, business_id)
    now = utcnow()
    async with services.db.tenant(business_id) as session:
        rows = (await session.execute(select(Site).where(Site.status == "published"))).scalars()
        sites = [s for s in rows if s.published]
        if not sites:
            return
        facts = await measure_facts(session, business_id, now)
        for site in sites:
            cfg = config(site.live)
            if not cfg.get("on") and not cfg.get("facts"):
                continue
            site.live = {**cfg, "facts": facts}
    forget_ctx()
