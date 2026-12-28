"""Where we look. Every source here is free, needs no key and allows this use; each is one small reader.

To add one (a paid news service once the owner agrees to its cost, a trade site with its own interface): write a
function that takes the search words and returns `Found` things, and `register(Source(...))`. Collecting, weighing,
matching and the screens need no change.

What is sent out: the general words of a search and nothing else. What comes back is text by strangers: it is cut,
cleaned and matched against word lists, never run and never followed.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

import httpx

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.world.weigh import Found, clean

DAYS_BACK = 30


class Quiet(Exception):
    """The source answered, but not with what we asked for (blocked, an error page)."""


class Missing(Quiet):
    """The source works, and doesn't have this."""


class Slower(Quiet):
    """The source asks us to wait before the next question."""


def why(exc: Exception) -> str:
    """What went wrong, for our own people to read: what the source said, or that it couldn't be reached."""
    if isinstance(exc, (Quiet, ValidationFailed)):
        return str(exc)
    return "it could not be reached" if isinstance(exc, (httpx.HTTPError, OSError)) else "its answer could not be read"


@dataclass(frozen=True)
class Source:
    key: str
    name: str  # as people read it
    about: str  # one line for our own people
    gap_s: float  # seconds between two questions, as the source asks
    each: int  # questions in one go; the rest wait for the next
    look: Callable[[httpx.AsyncClient, str], Awaitable[list[Found]]]
    # Everything new there in one question, when the source is small enough for that: it is weighed by us, so nothing
    # is missed for want of the right search words and no words are sent at all.
    all_new: Callable[[httpx.AsyncClient], Awaitable[list[Found]]] | None = None


_SOURCES: dict[str, Source] = {}


def register(s: Source) -> Source:
    if s.key in _SOURCES and _SOURCES[s.key] != s:
        raise ValueError(f"source {s.key!r} registered twice")
    _SOURCES[s.key] = s
    return s


def all_sources() -> list[Source]:
    return list(_SOURCES.values())


def get(key: str) -> Source | None:
    return _SOURCES.get(key)


def web_address(url: Any) -> str:
    """A link people can open, or nothing."""
    text = str(url or "").strip()[:800]
    parts = urlsplit(text)
    return text if parts.scheme in ("http", "https") and parts.hostname and " " not in text else ""


async def _json(http: httpx.AsyncClient, url: str, params: dict[str, Any], **headers: str) -> Any:
    res = await http.get(url, params=params, headers={"Accept": "application/json", **headers}, timeout=20)
    if res.status_code == 429:
        raise Slower("it asks us to come back later")
    if res.status_code == 404:
        raise Missing("it doesn't have that")
    if res.status_code != 200:
        raise Quiet(f"it answered {res.status_code}")
    try:
        return res.json()
    except ValueError as exc:  # a page of words instead of data
        words = clean(res.text, 200)
        slower = re.search(r"\blimit requests\b|\btoo many requests\b", words, re.I)
        raise (Slower if slower else Quiet)(words or "it answered with something else") from exc


def _day(value: Any) -> date | None:
    text = str(value or "")
    for cut, form in ((19, "%Y-%m-%dT%H:%M:%S"), (15, "%Y%m%dT%H%M%S"), (10, "%Y-%m-%d")):
        try:
            return datetime.strptime(text[:cut], form).replace(tzinfo=UTC).date()
        except ValueError:
            continue
    return None


MIN_POINTS = 5  # below this nobody else has looked at it yet


async def _hn(http: httpx.AsyncClient, path: str, params: dict[str, Any]) -> list[Found]:
    since = int((utcnow() - timedelta(days=DAYS_BACK)).timestamp())
    data = await _json(
        http,
        f"https://hn.algolia.com/api/v1/{path}",
        {**params, "numericFilters": f"created_at_i>{since},points>{MIN_POINTS}"},
    )
    out = []
    for h in data.get("hits") or []:
        link = (
            web_address(h.get("url")) or f"https://news.ycombinator.com/item?id={quote(str(h.get('objectID') or ''))}"
        )
        out.append(
            Found(
                title=clean(str(h.get("title") or ""), 300),
                url=link,
                summary=clean(str(h.get("story_text") or ""), 1000),
                published_on=_day(h.get("created_at")),
                votes=int(h.get("points") or 0),
            )
        )
    return out


async def _hacker_news(http: httpx.AsyncClient, words: str) -> list[Found]:
    # without guessing at typing mistakes, which turns "AI CAD" into "AI can"
    return await _hn(http, "search", {"query": words, "tags": "story", "hitsPerPage": 20, "typoTolerance": "false"})


async def _hacker_news_all(http: httpx.AsyncClient) -> list[Found]:
    """Every product shown there in the last month: about five hundred, in one answer."""
    return await _hn(http, "search_by_date", {"tags": "(show_hn,launch_hn)", "hitsPerPage": 1000})


async def _gdelt(http: httpx.AsyncClient, words: str) -> list[Found]:
    data = await _json(
        http,
        "https://api.gdeltproject.org/api/v2/doc/doc",
        {
            "query": f'"{words}" (launches OR launched OR release OR unveils OR introduces) sourcelang:english',
            "mode": "artlist",
            "format": "json",
            "maxrecords": 50,
            "timespan": "2w",
            "sort": "hybridrel",
        },
    )
    return [
        Found(
            title=clean(str(a.get("title") or ""), 300),
            url=web_address(a.get("url")),
            published_on=_day(a.get("seendate")),
            where=clean(str(a.get("domain") or ""), 80),
        )
        for a in data.get("articles") or []
    ]


async def _github(http: httpx.AsyncClient, words: str) -> list[Found]:
    # advertising bought a hundred stars for each of its pages when we looked; fewer than 300 say nothing
    since = (utcnow() - timedelta(days=90)).date().isoformat()
    data = await _json(
        http,
        "https://api.github.com/search/repositories",
        {"q": f"{words} in:name,description created:>{since} stars:>300", "sort": "stars", "per_page": 15},
        **{"X-GitHub-Api-Version": "2022-11-28"},
    )
    return [
        Found(
            title=clean(f"{r.get('name') or ''}: {r.get('description') or ''}", 300),
            url=web_address(r.get("html_url")),
            summary=clean(str(r.get("description") or ""), 1000),
            published_on=_day(r.get("created_at")),
            votes=int(r.get("stargazers_count") or 0),
        )
        for r in data.get("items") or []
        if r.get("description")
    ]


register(
    Source(
        "hacker_news", "Hacker News", "New products and the talk about them", 1.0, 80, _hacker_news, _hacker_news_all
    )
)
register(Source("gdelt", "World news (GDELT)", "News in thousands of papers and sites", 6.0, 30, _gdelt))
register(Source("github", "GitHub", "New free software people are picking up", 7.0, 30, _github))


# ---------------------------------------------------------------- feeds our people follow

_TAG = re.compile(r"^\{[^}]*\}")


def read_feed(xml: str) -> list[Found]:
    """An RSS or Atom feed. A feed with a document type is refused: that is where XML tricks live."""
    head = xml[:2000].lower()
    if "<!doctype" in head or "<!entity" in xml.lower():
        raise Quiet("it isn't a plain feed")
    try:
        root = ElementTree.fromstring(xml.strip().encode())  # noqa: S314  (no document type, checked above)
    except ElementTree.ParseError as exc:
        raise Quiet("it isn't a feed") from exc
    out: list[Found] = []
    for node in root.iter():
        if _TAG.sub("", node.tag) not in ("item", "entry"):
            continue
        got: dict[str, str] = {}
        for child in node:
            tag = _TAG.sub("", child.tag).lower()
            value = child.get("href") or "" if tag == "link" and child.get("href") else child.text or ""
            got.setdefault(tag, value)
        when = got.get("pubdate") or got.get("published") or got.get("updated") or got.get("date") or ""
        link = web_address(got.get("link"))
        if not link or not got.get("title"):
            continue
        out.append(
            Found(
                title=clean(got["title"], 300),
                url=link,
                summary=clean(got.get("description") or got.get("summary") or got.get("content") or "", 1000),
                published_on=_feed_day(when),
            )
        )
        if len(out) >= 60:
            break
    if not out and _TAG.sub("", root.tag).lower() not in ("rss", "feed", "rdf"):
        raise Quiet("it isn't a feed")
    return out


def _feed_day(when: str) -> date | None:
    from email.utils import parsedate_to_datetime

    try:
        return parsedate_to_datetime(when).date()
    except (TypeError, ValueError, IndexError):
        return _day(when)
