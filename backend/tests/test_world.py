"""What happens outside, and what a business is told about it.

Pure rules first (which work a text is about, prices, names, how much a story weighs), then the readers against
made-up answers in each source's own shape (nothing here goes online), then the whole path: a release that does what
a business sells is told to that business with its own figures, a doubtful one goes to our people first, a lower
price still waits for a yes, and nothing about a business is ever sent out.
"""

# ruff: noqa: RUF001  (real headlines, with the dashes their makers typed)
from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import delete, func, select

from projectx.kernel.errors import ValidationFailed
from projectx.modules.product.models import Offer
from projectx.modules.strategy import outside, sells
from projectx.modules.strategy.engine import knows, opinions, whatifs
from projectx.modules.strategy.models import Opinion, Outside, Watch
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from projectx.spine.safe_fetch import FetchResult
from projectx.spine.tenancy.areas import AREAS
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact, Deal, Pipeline
from projectx.spine.world import collect, figures, sources, work
from projectx.spine.world.models import WorldFigure, WorldItem, WorldReach, WorldSearch, WorldSource
from projectx.spine.world.weigh import Found, asks_for, name_in, price_in, prices_on, weigh
from tests.conftest import new_business
from tests.test_blueprint_gaps import other_user
from tests.test_human_help import _operator, _staff

TODAY = datetime.now(UTC).date()
HN = "https://hn.algolia.com/api/v1/search"
HN_ALL = "https://hn.algolia.com/api/v1/search_by_date"
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"
GITHUB = "https://api.github.com/search/repositories"


@pytest.fixture(autouse=True)
async def _own_world(services: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty world for each test, and news that isn't passed on to every business other tests made."""
    monkeypatch.setattr(collect, "_LISTENERS", [])
    monkeypatch.setattr(services.settings, "world_enabled", True)
    async with services.db.session() as s:
        for model in (WorldItem, WorldSearch, WorldSource, WorldFigure):
            await s.execute(delete(model))


@pytest.fixture
def web() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def b(business: dict[str, Any], path: str = "") -> str:
    return f"/api/v1/b/{business['id']}/strategy/world{path}"


async def sell(services: Services, bid: uuid.UUID, titles: dict[str, int], *, won_days_ago: int = 60) -> None:
    """Won deals by title, how many of each, at 100,000 (minor units) apiece."""
    when = datetime.now(UTC) - timedelta(days=won_days_ago)
    async with services.db.tenant(bid) as s:
        pipeline = (await s.scalars(select(Pipeline))).first()
        assert pipeline is not None
        for title, n in titles.items():
            for i in range(n):
                c = Contact(business_id=bid, stage="customer", source="referral", created_at=when - timedelta(days=9))
                s.add(c)
                await s.flush()
                s.add(
                    Deal(
                        business_id=bid, pipeline_id=pipeline.id, contact_id=c.id, title=f"{title} {i}",
                        stage_key="won", status="won", value_minor=100_000, currency="INR", deal_type="one_time",
                        won_at=when + timedelta(hours=i), created_at=when - timedelta(days=5),
                    )
                )  # fmt: skip


async def price_book(services: Services, bid: uuid.UUID, book: dict[str, int]) -> None:
    async with services.db.tenant(bid) as s:
        business = await s.get(Business, bid)
        assert business is not None
        business.settings = {**(business.settings or {}), "sales": {"price_book": book}}


async def release(services: Services, title: str, **fields: Any) -> uuid.UUID:
    async with services.db.session() as s:
        i = WorldItem(
            key=uuid.uuid4().hex, title=title, name=name_in(title), url=f"https://example.org/{uuid.uuid4().hex}",
            source=fields.pop("source", "hacker_news"), work=fields.pop("work", ["bookkeeping"]),
            strength=fields.pop("strength", "strong"), published_on=fields.pop("published_on", TODAY), **fields,
        )  # fmt: skip
        s.add(i)
        await s.flush()
        return i.id


# ---------------------------------------------------------------- the rules


def test_the_kind_of_work_is_read_from_plain_words() -> None:
    assert work.kinds_in("Monthly bookkeeping for shops") == ["bookkeeping"]
    assert "data_lists" in work.kinds_in("We sell verified B2B company data and lead lists")
    assert work.kinds_in("Verified buyer list, 1,000 companies") == ["data_lists"]
    assert work.kinds_in("Market report") == ["market_research"]
    assert work.kinds_in("AI training data") == []  # not a training course
    assert work.kinds_in("Kitchen fitting") == []
    for w in work.all_work():
        assert w.search, f"{w.key} has nothing to look for"
        for words in w.search:  # what is sent out is general: no names, no figures, short
            assert 1 <= len(words.split()) <= 5 and "@" not in words and not re.search(r"\d\d", words)


def test_a_kind_of_work_is_added_in_one_place() -> None:
    before = len(work.all_work())
    work.register(work.Work("test_kites", "Kite making", ("kite",), ("AI kite design",)))
    try:
        assert len(work.all_work()) == before + 1 and work.kinds_in("Custom kites") == ["test_kites"]
    finally:
        work._WORK.pop("test_kites")


def test_prices_are_read_as_they_are_written() -> None:
    assert price_in("Pro is $20/user/month, billed yearly") == ("$20/user/month", 2000, "USD", "month")
    assert price_in("from ₹1,499 a month") == ("₹1,499 a month", 149_900, "INR", "month")
    assert price_in("It is free for everyone")[:2] == ("Free", 0)
    assert price_in("no price here") == ("", None, None, "")
    assert asks_for("Tinyco raises $20 million for AI bookkeeping")[0] == ""  # money raised isn't its price
    assert asks_for("Won a $500 prize. Plans from $15 a month")[0] == "$15 a month"
    assert asks_for("It finds the companies for $49")[:2] == ("$49", 4900)
    assert prices_on("Basic $9 Plus $19 Basic $9") == ["$9", "$19"]


def test_only_a_new_thing_that_does_the_work_is_plain_enough_to_tell() -> None:
    def w(title: str, source: str = "hacker_news", votes: int = 0, summary: str = "", stories: int = 1) -> str:
        return weigh(Found(title, "https://e.org", summary, votes=votes), source, stories).strength

    assert w("Launch HN: LedgerBot (YC W27) - an AI agent that does your bookkeeping", votes=240) == "strong"
    assert w("Launch HN: LedgerBot (YC W27) - an AI agent that does your bookkeeping", votes=8) == "possible"
    assert w("Show HN: LedgerBot - an AI agent that does your bookkeeping", votes=240) == "possible"  # a hobby, or not?
    assert w("ledgerbot: open source AI bookkeeping", source="github", votes=9000) == "possible"  # stars can be bought
    assert w("Show HN: LedgerBot - AI bookkeeping that works with Claude", votes=9) == "possible"  # not by its maker
    assert w("Intuit launches AI agents for bookkeeping", source="gdelt") == "strong"  # reaches everyone at once
    assert w("Tinyco launches AI bookkeeping tool", source="gdelt") == "possible"
    assert w("Tinyco launches AI bookkeeping tool", source="gdelt", stories=3) == "strong"  # three papers tell of it
    assert w("Why I love bookkeeping", votes=900) == "none"  # nothing new came out
    assert w("New AI model released", votes=900) == "none"  # does none of the work people sell
    assert name_in("Show HN: LedgerBot - an AI agent for books") == "ledgerbot"
    assert name_in("Intuit launches AI agents for bookkeeping") == "intuit"


def test_real_headlines_are_judged_the_way_a_person_would() -> None:
    """Products really shown on Hacker News in December 2026. With the first word lists the ones in the second part were
    taken for paid work, four of them so surely that clients would have been told to lower a price."""
    does = {
        "Show HN: ArchLang – floor plans as code, compiled to SVG/DXF/PDF": "architecture",
        "Show HN: CeDesk – MIT-licensed, self-hosted alternative to Zendesk and Intercom": "customer_support",
        "Show HN: CV Maker – a local-first job search app that works with Claude (MCP)": "cv_writing",
        "Show HN: Self-hosted web scraping engine that bypasses any captcha and challenge": "data_extraction",
        "Show HN: Trained a 2B LLM for multilingual grammar checking": "editing_text",
        "Show HN: Rili – Practice speaking English by calling an AI tutor": "tutoring",
        "Show HN: WiseTom, a personal tutor that helps you learn and remember anything": "tutoring",
        "Show HN: Local Bakery: Local AI video generator for open and cloud AI models": "video",
        "Show HN: Motionscript – open-source motion graphics for humans and AI agents": "video",
    }
    for title, kind in does.items():
        got = weigh(Found(title, "https://e.org", votes=300), "hacker_news")
        assert (got.strength, got.work[0]) == ("possible", kind), title
    for title, votes in (
        ("Show HN: Grad – open-source post-training stack for developers", 234),  # no training course
        ("Show HN: A GUI for polishing the text your coding agent writes", 238),
        ("Show HN: Turning an old iPad into an always-on wall dashboard", 119),
        ("Show HN: Vespin – a Slack style workspace for coding agents", 300),
        ("Show HN: CodeExplorer – Local Rust architecture graph", 300),  # no architect
        ("Show HN: Interactive 3D Engine for Learning", 300),
        ("Show HN: Zr – Ruby compiler written in Ruby", 300),
        ("Ask HN: Which AI tool do you use for bookkeeping?", 900),  # a question
        ("Tell HN: Ten years ago I asked HN for help", 1554),
    ):
        assert weigh(Found(title, "https://e.org", votes=votes), "hacker_news").strength == "none", title
    # the one it was sure of in the two months before, and two that only borrow a known name
    kino = Found("Launch HN: Kino AI (YC S23) – AI media manager and video editor", "https://e.org", votes=112)
    assert (weigh(kino, "hacker_news").strength, weigh(kino, "hacker_news").work) == ("strong", ["video"])
    for title in ("Show HN: Figma Like AI Landing Page Builder", "Google Maps Scraper MCP: web scraping for AI agents"):
        assert weigh(Found(title, "https://e.org", votes=90), "hacker_news").strength != "strong", title
    # pages that buy their stars: never passed on, not even when somebody watches for the very words
    for title in ("ai-video: Uncensored AI video generator", "gen: AI image generator for creating adult-oriented art"):
        found = weigh(Found(title, "https://e.org", votes=5000), "github", stories=5)
        assert found.strength == "none" and found.signals["unfit"], title
    assert weigh(Found("Tutorly launches AI tutor for adult learners", "https://e.org"), "gdelt").strength == "possible"
    # a passing word in the story below is not what the thing does; saying it twice is worth a look
    once = Found(
        "Show HN: My system from scratch", "https://e.org", "I kept a blog on bookkeeping. This AI tool is new"
    )
    assert weigh(once, "hacker_news").strength == "none"
    twice = replace(once, summary="An AI agent for bookkeeping. It learns your bookkeeping from last year")
    assert weigh(twice, "hacker_news").strength == "possible"


def test_the_lowest_price_that_pays_is_plain_arithmetic() -> None:
    """Lose a quarter, or keep half of those by charging less: the two come to the same money at the cut."""
    for take in outside.TAKES:
        cut = outside.lowest_that_pays(take)
        assert (1 - cut) * (1 - take / 2) == pytest.approx(1 - take)
        assert 0 < cut < take  # never deeper than what would be lost anyway
        ours = outside.suggested_cut(take)
        assert (1 - ours) * (1 - take / 2) > 1 - take  # what we suggest leaves them better off, not level
    assert outside.tidy(3_085_700, "INR") == 3_100_000 and outside.tidy(17_143, "USD") == 17_000
    assert outside.tidy(857, "USD") == 850 and outside.tidy(85_714, "INR", up=True) == 86_000  # never under it


# ---------------------------------------------------------------- reading the sources


def hn(*rows: tuple[str, str, int]) -> httpx.Response:
    at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    hits = [
        {"title": t, "url": u, "points": p, "objectID": str(n), "created_at": at} for n, (t, u, p) in enumerate(rows)
    ]
    return httpx.Response(200, json={"hits": hits})


async def test_each_source_is_read_in_its_own_shape(services: Services, web: respx.MockRouter) -> None:
    web.get(HN).mock(return_value=hn(("Show HN: <b>LedgerBot</b> - AI bookkeeping", "https://ledgerbot.example", 90)))
    web.get(GDELT).respond(
        json={"articles": [{"url": "https://paper.example/a", "title": "Intuit unveils AI bookkeeping",
                            "seendate": "20261220T120000Z", "domain": "paper.example", "language": "English"}]}
    )  # fmt: skip
    web.get(GITHUB).respond(
        json={"items": [{"name": "openbooks", "description": "AI agent for bookkeeping", "stargazers_count": 900,
                         "html_url": "https://github.com/x/openbooks", "created_at": "2026-12-01T00:00:00Z"},
                        {"name": "nothing", "description": None, "html_url": "https://github.com/x/n"}]}
    )  # fmt: skip
    got = {s.key: await s.look(services.http, "AI bookkeeping") for s in sources.all_sources()}
    assert got["hacker_news"][0].title == "Show HN: LedgerBot - AI bookkeeping"  # no markup survives
    assert got["hacker_news"][0].votes == 90 and got["hacker_news"][0].published_on is not None
    assert got["gdelt"][0].published_on == date(2026, 12, 20) and got["gdelt"][0].where == "paper.example"
    assert [f.votes for f in got["github"]] == [900]


async def test_a_source_that_says_slow_down_is_noted_and_left_alone(services: Services, web: respx.MockRouter) -> None:
    async with services.db.session() as s:
        await collect.want(s, ["bookkeeping", "translation", "video", "seo"])
    for answer in (
        httpx.Response(200, text="Please limit requests to one every 5 seconds"),
        httpx.Response(429, text="Please limit requests to one every 5 seconds"),
    ):
        asked = web.get(GDELT).mock(return_value=answer)
        before = asked.call_count
        done = await collect.look(services, "gdelt", gap_s=0)
        assert (
            done["kept"] == 0 and done["failed"] and asked.call_count - before == 2
        )  # once more after a wait, then no more
    async with services.db.session() as s:
        row = await s.get(WorldSource, "gdelt")
        assert row is not None and row.failures == 2 and row.problem and row.worked_at is None
    # it was only busy: the wait helps, and the round goes on
    busy = [httpx.Response(429)] + [httpx.Response(200, json={"articles": []})] * 40
    web.get(GDELT).mock(side_effect=busy)
    done = await collect.look(services, "gdelt", gap_s=0)
    assert done["failed"] == 0 and done["asked"] >= 4


async def test_only_a_source_that_answers_is_named_to_the_client(
    services: Services, founder: Any, business: dict[str, Any], web: respx.MockRouter
) -> None:
    assert len((await founder.get(b(business))).json()["sources"]) == 3  # nothing read yet: where we are going to look
    async with services.db.session() as s:
        await collect.want(s, ["bookkeeping"])
    web.get(HN_ALL).mock(return_value=hn())
    web.get(HN).mock(return_value=hn())
    web.get(GDELT).mock(side_effect=httpx.ConnectError("[Errno 104] reset"))
    await collect.look(services, "hacker_news", gap_s=0)
    assert (await collect.look(services, "gdelt", gap_s=0))["failed"]
    assert (await founder.get(b(business))).json()["sources"] == ["Hacker News"]
    async with services.db.session() as s:
        row = await s.get(WorldSource, "gdelt")
        assert row is not None and row.problem == "it could not be reached"  # in words, for our own people


async def test_a_small_source_is_read_whole_and_no_word_of_a_client_is_needed(
    services: Services, web: respx.MockRouter
) -> None:
    async with services.db.session() as s:
        await collect.want(s, ["bookkeeping"], ["leather bags"])
    everything = web.get(HN_ALL).mock(
        return_value=hn(
            ("Show HN: PlanBot - AI floor plans", "https://planbot.example", 30),  # nobody searched for this
            ("Show HN: BagBuilder - design leather bags", "https://bags.example", 12),  # somebody's own words
            ("Show HN: A compiler in Ruby", "https://zr.example", 99),
            ("Show HN: Uncensored leather bags AI", "https://bad.example", 99),
        )
    )
    searched = web.get(HN).mock(return_value=hn())
    assert (await collect.look(services, "hacker_news", gap_s=0))["kept"] == 2
    sent = everything.calls[0].request.url.params
    assert "query" not in sent and "leather" not in str(everything.calls[0].request.url)
    assert searched.calls[0].request.url.params["typoTolerance"] == "false"  # "AI CAD" is not "AI can"
    async with services.db.session() as s:
        kept = {i.name: i for i in await s.scalars(select(WorldItem))}
        assert set(kept) == {"planbot", "bagbuilder"} and kept["planbot"].work == ["architecture"]
        assert kept["bagbuilder"].found_by == ["leather bags"] and kept["bagbuilder"].strength == "possible"


def test_a_feed_is_read_and_a_trick_is_refused() -> None:
    rss = """<?xml version="1.0"?><rss><channel><item><title>New GST rule for small shops</title>
      <link>https://gov.example/1</link><description>&lt;p&gt;From April&lt;/p&gt;</description>
      <pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>AI bookkeeping is here</title>
      <link href="https://maker.example/news"/><updated>2026-12-20T00:00:00Z</updated></entry></feed>"""
    assert sources.read_feed(rss)[0] == Found(
        "New GST rule for small shops", "https://gov.example/1", "From April", date(2026, 12, 21)
    )
    assert sources.read_feed(atom)[0].url == "https://maker.example/news"
    for bad in ('<!DOCTYPE x [<!ENTITY a "b">]><rss/>', "<html><body>hi</body></html>", "not xml"):
        with pytest.raises(sources.Quiet):
            sources.read_feed(bad)


async def test_one_thing_told_by_many_is_kept_once_and_weighs_more(services: Services) -> None:
    async def one(url: str, title: str = "Tinyco launches AI bookkeeping tool") -> None:
        async with services.db.session() as s:
            await collect.keep(s, Found(title, url, published_on=TODAY), "gdelt", "AI bookkeeping")

    await one("https://a.example/story?utm_source=x")
    await one("https://www.a.example/story")  # the same page, written another way
    async with services.db.session() as s:
        rows = list(await s.scalars(select(WorldItem)))
        assert len(rows) == 1 and rows[0].strength == "possible" and rows[0].work == ["bookkeeping"]
    await one("https://b.example/other")  # a second paper
    await one("https://c.example/old", "An old thing")  # about nothing we follow
    async with services.db.session() as s:
        rows = list(await s.scalars(select(WorldItem)))
        assert len(rows) == 1 and rows[0].strength == "strong" and rows[0].signals["stories"] == 2


async def test_public_figures_are_read_with_their_date_and_go_out_of_use_when_old(
    services: Services, web: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    year = TODAY.year - 1
    web.get("https://api.worldbank.org/v2/country/in/indicator/FP.CPI.TOTL.ZG").respond(
        json=[{"page": 1}, [{"date": str(year + 1), "value": None}, {"date": str(year), "value": 4.95}]]
    )
    web.get("https://api.frankfurter.dev/v1/latest").respond(
        json={"base": "USD", "date": TODAY.isoformat(), "rates": {"INR": 84.5}}
    )
    async with services.db.session() as s:
        await figures.want(s, "IN", "INR", {"USD", "INR"})
    assert (await figures.refresh(services))["read"] == 2
    # a currency the bank has no rate for is an answer, not a source that broke
    async with services.db.session() as s:
        await figures.want(s, "IN", "INR", {"AED"})
    web.get("https://api.frankfurter.dev/v1/latest").respond(404, json={"message": "not found"})
    assert await figures.refresh(services) == {"read": 0, "failed": 0}
    async with services.db.session() as s:
        rise = await figures.inflation(s, "IN", TODAY)
        assert rise is not None and rise.value == pytest.approx(0.0495) and rise.as_of == str(year)
        assert (await figures.rates(s, "INR", TODAY))["USD"].value == 84.5
        assert await figures.rates(s, "INR", TODAY + timedelta(days=30)) == {}  # a stale rate isn't used
        assert await figures.inflation(s, "IN", TODAY + timedelta(days=5 * 365)) is None


async def test_nothing_goes_out_when_it_is_switched_off(
    services: Services, web: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services.settings, "world_enabled", False)
    async with services.db.session() as s:
        await collect.want(s, ["bookkeeping"])
    assert (await collect.look(services, "hacker_news", gap_s=0))["status"] == "skipped"
    assert (await figures.refresh(services))["status"] == "skipped"
    assert web.calls.call_count == 0


# ---------------------------------------------------------------- what it means for one business


async def test_a_release_that_does_what_you_sell_is_told_with_your_own_figures(
    services: Services, founder: Any, business: dict[str, Any], web: respx.MockRouter
) -> None:
    """From the search to the client's screen: the whole path."""
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Monthly bookkeeping": 4, "Logo design": 6})
    await price_book(services, bid, {"Monthly bookkeeping": 100_000})
    await outside.look(services, bid)  # nothing outside yet; it says what to look for
    async with services.db.session() as s:
        wanted = {x.words for x in await s.scalars(select(WorldSearch))}
    assert "AI bookkeeping" in wanted and "AI logo design" in wanted
    assert not any(business["name"].lower() in w.lower() for w in wanted)

    web.get(HN_ALL).mock(return_value=hn())
    said = web.get(HN).mock(
        side_effect=lambda r: hn(("Launch HN: LedgerBot - an AI agent that does your bookkeeping for $20 a month",
                                  "https://ledgerbot.example", 240)) if "bookkeeping" in str(r.url) else hn()
    )  # fmt: skip
    assert (await collect.look(services, "hacker_news", gap_s=0))["kept"] == 1
    sent = " ".join(str(c.request.url) + str(c.request.headers) for c in said.calls)
    assert business["name"] not in sent and business["id"] not in sent and "founder" not in sent

    assert (await outside.look(services, bid))["told"] == 1
    body = (await founder.get(b(business))).json()
    [item] = body["items"]
    assert item["work"] == "bookkeeping" and item["checked"] is False and item["url"] == "https://ledgerbot.example"
    e = item["effect"]
    assert e["share"] == 0.4 and e["won_minor"] == 400_000 and e["won_deals"] == 4
    assert "about 4 in 10 of the money you won" in item["means"]
    [line] = e["lines"]
    assert line["now_minor"] == 100_000 and line["suggested_minor"] == 93_000 and line["on_list"]
    assert line["lowest_minor"] == 86_000
    assert "Charge ₹930 instead of ₹1,000 for “Monthly bookkeeping”" in item["do"]
    assert e["measured"] is False and e["shows"] == "too_early" and e["at_least"] is False
    assert item["price_text"] == "$20 a month" and "you could also use it yourself" in item["do"]
    async with services.db.tenant(bid) as s:
        [notice] = list(await s.scalars(select(Notification).where(Notification.kind == "strategy.outside")))
        assert notice.level == "warning" and notice.title.startswith("New outside: ") and item["id"] in notice.link
    assert (await outside.look(services, bid))["told"] == 0  # told once
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(func.count()).select_from(Notification)) == 1


async def test_it_starts_by_itself_from_nothing(
    services: Services, founder: Any, business: dict[str, Any], web: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody presses anything: the daily look finds out what is sold, the sources are read at once, and the news
    comes back to the client."""
    bid = uuid.UUID(business["id"])
    monkeypatch.setattr(outside, "NEWS_WAIT_MIN", 0)
    monkeypatch.setattr(collect, "SOON_S", 1)
    monkeypatch.setattr(sources, "_SOURCES", {s.key: replace(s, gap_s=0) for s in sources.all_sources()})

    async def told(s: Any) -> None:
        await outside.queue_look(s, bid)

    monkeypatch.setattr(collect, "_LISTENERS", [told])
    web.get(HN_ALL).mock(
        return_value=hn(("Launch HN: LedgerBot, an AI agent for bookkeeping", "https://l.example", 240))
    )
    web.get(HN).mock(return_value=hn())
    web.get(GDELT).respond(json={"articles": []})
    web.get(GITHUB).respond(json={"items": []})
    await sell(services, bid, {"Bookkeeping": 4})
    async with services.db.tenant(bid) as s:
        await opinions.queue_look(s, bid, "daily")
    for _ in range(2):  # the look at the client, then the sources and the client again
        await Worker(services).run_until_idle()
        await asyncio.sleep(1.1)
    await Worker(services).run_until_idle()
    [item] = (await founder.get(b(business))).json()["items"]
    assert item["title"] == "LedgerBot, an AI agent for bookkeeping"  # without the site's own habits
    shown = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/opinions")).json()["opinions"]
    assert shown[0]["key"] == "outside"


async def test_it_becomes_an_opinion_and_is_checked_later(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 6, "Logo design": 6})
    await release(services, "Intuit launches AI agents for bookkeeping")
    await outside.look(services, bid)
    assert (await opinions.refresh(services, bid))["status"] == "refreshed"
    shown = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/opinions")).json()["opinions"]
    first = shown[0]
    assert first["key"] == "outside" and first["level"] == "warning" and "5 in 10" in first["say"]
    assert "not checked by a person yet" in first["trust_reason"]
    assert any("assumed" in r for r in first["rests_on"])
    assert first["action"]["record"] == {"kind": "outside", "id": first["action"]["record"]["id"]}
    assert (await opinions.refresh(services, bid))["status"] == "unchanged"

    async with services.db.tenant(bid) as s:  # its day comes: too few deals to tell is said, not hidden
        row = await s.scalar(select(Opinion).where(Opinion.slot == "outside"))
        assert row is not None
        row.check_on = TODAY - timedelta(days=1)
    await opinions.refresh(services, bid)
    async with services.db.tenant(bid) as s:
        row = await s.scalar(select(Opinion).where(Opinion.slot == "outside").order_by(Opinion.created_at))
        assert row is not None and row.outcome == "cannot_tell" and "Too few such deals" in (row.outcome_note or "")

    item = (await founder.get(b(business))).json()["items"][0]
    assert (await founder.post(b(business, f"/{item['id']}/answer"), json={"answer": "not_us"})).status_code == 200
    await opinions.refresh(services, bid)
    async with services.db.tenant(bid) as s:
        now = select(func.count()).select_from(Opinion).where(Opinion.slot == "outside", Opinion.status == "current")
        assert await s.scalar(now) == 0  # answered: it stops being an opinion
    assert (await founder.get(b(business))).json()["items"] == []
    assert (await founder.get(b(business, "/answered"))).json()["items"][0]["answer"] == "not_us"


async def test_a_look_that_was_overtaken_reads_again_instead_of_wiping_the_news(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two looks at the same moment: the first read before the news came, and writes after the second one did."""
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 6})
    build, second = opinions.build, []

    def slow(*args: Any, **kw: Any) -> Any:
        if not second:  # while the first look is counting, the news arrives and a second look finishes
            second.append(1)
            asyncio.run_coroutine_threadsafe(meanwhile(), loop).result(30)
        return build(*args, **kw)

    async def meanwhile() -> None:
        await release(services, "Intuit launches AI agents for bookkeeping")
        await outside.look(services, bid)
        assert (await opinions.refresh(services, bid))["status"] == "refreshed"

    loop = asyncio.get_running_loop()
    monkeypatch.setattr(opinions, "build", slow)
    await opinions.refresh(services, bid)
    shown = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/opinions")).json()["opinions"]
    assert shown[0]["key"] == "outside"


async def test_when_it_shows_in_the_deals_the_figure_is_measured_not_assumed(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 8}, won_days_ago=100)
    now = datetime.now(UTC)
    async with services.db.tenant(bid) as s:  # since it came out: 2 won, 6 lost, most on price
        for n, d in enumerate(await s.scalars(select(Deal).order_by(Deal.won_at))):
            clone = Deal(
                business_id=bid, pipeline_id=d.pipeline_id, contact_id=d.contact_id, title="Bookkeeping again",
                stage_key="won" if n < 2 else "lost", status="won" if n < 2 else "lost", value_minor=100_000,
                currency="INR", deal_type="one_time", created_at=now - timedelta(days=20),
                won_at=now - timedelta(days=5) if n < 2 else None, lost_at=None if n < 2 else now - timedelta(days=5),
                lost_reason=None if n < 2 else "found something cheaper",
            )  # fmt: skip
            s.add(clone)
    await release(services, "Intuit launches AI agents for bookkeeping", published_on=TODAY - timedelta(days=15))
    await outside.look(services, bid)
    item = (await founder.get(b(business))).json()["items"][0]
    e = item["effect"]
    assert e["shows"] == "showing" and e["measured"] is True and e["take"] == 0.6  # 100% before, 25% since, capped
    assert e["after"]["over_price"] == 6 and "It may show already" in item["means"]


async def test_a_doubtful_one_goes_to_our_people_first(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 3})
    item_id = await release(services, "Tinyco launches AI bookkeeping tool", strength="possible")
    gone_id = await release(services, "Bigco releases AI bookkeeping course", strength="possible")
    assert (await outside.look(services, bid))["told"] == 0
    assert (await founder.get(b(business))).json()["items"] == []

    staff = await _staff(app, services)
    desk = (await staff.get("/api/v1/bench/world")).json()
    assert {i["id"] for i in desk["items"]} == {str(item_id), str(gone_id)} and desk["counts"]["new"] == 2
    assert business["name"] in {t["name"] for t in desk["items"][0]["touches"]}
    ok = await staff.post(
        f"/api/v1/bench/world/items/{item_id}/check",
        json={"note": "Tried it: fine for small shops.", "price_text": "$9 a month"},
    )
    assert ok.status_code == 200, ok.text
    assert (await staff.post(f"/api/v1/bench/world/items/{gone_id}/drop")).status_code == 200
    assert (await outside.look(services, bid))["told"] == 1
    [item] = (await founder.get(b(business))).json()["items"]
    assert item["checked"] is True and item["note"].startswith("Tried it") and item["price_text"] == "$9 a month"

    # taken back after it was told: it leaves the list
    await staff.post(f"/api/v1/bench/world/items/{item_id}/drop")
    await outside.look(services, bid)
    assert (await founder.get(b(business))).json()["items"] == []


async def test_only_our_own_people_reach_the_desk_and_an_operator_sees_only_their_round(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 3})
    item_id = await release(services, "Intuit launches AI agents for bookkeeping")
    await outside.look(services, bid)
    for path in ("", "/where", f"/businesses/{bid}"):
        assert (await founder.get(f"/api/v1/bench/world{path}")).status_code in (403, 404), path
    assert (await founder.post(f"/api/v1/bench/world/items/{item_id}/drop")).status_code == 403
    staff = await _staff(app, services)
    op = await _operator(app, services, staff)
    seen = (await op.get("/api/v1/bench/world")).json()["items"][0]
    assert seen["touches"] == []  # they don't look after this client, so they don't learn it is one
    assert (await op.get(f"/api/v1/bench/world/businesses/{bid}")).status_code == 404
    one = (await staff.get(f"/api/v1/bench/world/businesses/{bid}")).json()
    assert one["items"][0]["title"].startswith("Intuit") and len(one["departments"]) == len(AREAS)
    other = await other_user(app, "Someone else")
    assert (await other.get(b(business))).status_code == 404


async def test_our_people_add_what_they_heard_and_it_goes_out_as_checked(
    app: Any, services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from projectx.modules.strategy import outside_desk

    page = "<html><head><title>LedgerBot | AI bookkeeping</title>"
    page += "<meta name='description' content='It does the books'></head>"

    async def fetch(url: str, **_: Any) -> FetchResult:
        return FetchResult(url, 200, "text/html", page + "<body><p>Only $15 per month</p></body></html>")

    monkeypatch.setattr(outside_desk, "fetch_public", fetch)
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 3})
    staff = await _staff(app, services)
    read = (await staff.post("/api/v1/bench/world/read", json={"url": "ledgerbot.example"})).json()
    assert read["work"] == ["bookkeeping"] and read["price_text"] == "$15 per month"
    assert read["summary"] == "It does the books" and read["url"] == "https://ledgerbot.example"
    nobody = await staff.post("/api/v1/bench/world/items", json={"url": read["url"], "title": "LedgerBot", "work": []})
    assert nobody.status_code == 422  # with no kind of work, nobody could be told
    added = await staff.post("/api/v1/bench/world/items", json={**read, "note": "New this week."})
    assert added.status_code == 201, added.text
    assert added.json()["source"] == "Added by our team" and added.json()["status"] == "checked"
    await outside.look(services, bid)
    [item] = (await founder.get(b(business))).json()["items"]
    assert item["checked"] and item["source"] == "Our team" and item["note"] == "New this week."


async def test_a_lower_price_still_waits_for_a_yes(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 4})
    await price_book(services, bid, {"Bookkeeping": 100_000, "Payroll": 50_000})
    await release(services, "Intuit launches AI agents for bookkeeping")
    await outside.look(services, bid)
    item = (await founder.get(b(business))).json()["items"][0]
    url = b(business, f"/{item['id']}/price")
    assert (await founder.post(url, json={"line": "Not on the list", "new_minor": 5})).status_code == 422
    done = (await founder.post(url, json={"line": "Bookkeeping", "new_minor": 85_000})).json()
    async with services.db.tenant(bid) as s:
        card = await s.get(Decision, uuid.UUID(done["decision_id"]))
        assert card is not None and card.status == "pending" and "Intuit" in card.why_now
        assert "anything down to ₹860 earns more than leaving the price" in card.why_now
        business_row = await s.get(Business, bid)
        assert business_row is not None
        assert business_row.settings["sales"]["price_book"]["Bookkeeping"] == 100_000  # nothing changed yet
    assert (await founder.get(b(business))).json()["items"] == []  # answered: something was done about it


async def test_a_business_chooses_what_is_watched(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 3})
    await outside.look(services, bid)
    watch = (await founder.get(b(business))).json()["watch"]
    assert [(w["kind"], w["value"], w["origin"]) for w in watch] == [("work", "bookkeeping", "auto")]
    assert (await founder.delete(b(business, f"/watch/{watch[0]['id']}"))).status_code == 204
    await outside.look(services, bid)
    assert (await founder.get(b(business))).json()["watch"] == []  # switched off stays off

    for bad in ("ab", "asha@example.com", "call 9876543210"):
        assert (await founder.post(b(business, "/watch"), json={"kind": "words", "value": bad})).status_code == 422, bad
    assert (await founder.post(b(business, "/watch"), json={"kind": "work", "value": "nope"})).status_code == 422
    added = await founder.post(b(business, "/watch"), json={"kind": "words", "value": "Kitchen fitting robots"})
    assert added.status_code == 201, added.text
    async with services.db.session() as s:
        found = await collect.keep(
            s, Found("Kitchen fitting robots are here", "https://k.example", votes=9), "hacker_news",
            "kitchen fitting robots", own=True,
        )  # fmt: skip
        assert found is not None and found.strength == "possible"  # someone's own words: a person looks first
    await outside.look(services, bid)
    async with services.db.tenant(bid) as s:
        row = await s.scalar(select(Outside))
        assert row is not None and row.work == "words:kitchen fitting robots" and row.state == "waiting"

    prices = ["Plan $49 a month", "Plan $49 a month", "Plan $39 a month"]

    async def fetch(url: str, **_: Any) -> FetchResult:
        return FetchResult(url, 200, "text/html", f"<html><body><p>{prices.pop(0)}</p></body></html>")

    monkeypatch.setattr(outside, "fetch_public", fetch)
    await founder.post(b(business, "/watch"), json={"kind": "page", "value": "rival.example/pricing"})
    for day in range(3):
        await outside.read_pages(services, bid, TODAY + timedelta(days=day))
        await outside.read_pages(services, bid, TODAY + timedelta(days=day))  # once a day, however often it is asked
    await outside.look(services, bid) if prices else None
    async with services.db.tenant(bid) as s:
        rows = list(await s.scalars(select(Outside).where(Outside.kind == "price")))
        assert len(rows) == 1 and "$39 a month" in rows[0].says and "$49 a month" in rows[0].says
        seen = await s.scalar(select(Watch).where(Watch.kind == "page"))
        assert seen is not None and seen.seen["prices"] == ["$39 a month"]


async def test_a_flood_is_held_back(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    await sell(services, bid, {"Bookkeeping": 3})
    for n in range(8):
        await release(services, f"Maker{n} launches AI agents for bookkeeping", signals={"votes": 100 * n})
    assert (await outside.look(services, bid))["told"] == outside.NEW_A_DAY
    assert (await outside.look(services, bid))["told"] == 0
    async with services.db.tenant(bid) as s:
        told = [o.title for o in await s.scalars(select(Outside).where(Outside.state == "told"))]
    assert sorted(told) == [f"Maker{n} launches AI agents for bookkeeping" for n in (5, 6, 7)]  # the most noticed


async def test_news_for_one_country_stays_there(services: Services, founder: Any) -> None:
    here = await new_business(founder, country="IN")
    away = await new_business(founder, country="US")
    for biz in (here, away):
        await sell(services, uuid.UUID(biz["id"]), {"Bookkeeping": 3})
    await release(services, "New rule for bookkeeping in India", kind="rule", status="checked", countries=["IN"])
    assert (await outside.look(services, uuid.UUID(here["id"])))["told"] == 1
    assert (await outside.look(services, uuid.UUID(away["id"])))["told"] == 0


async def test_a_sale_that_says_nothing_is_not_counted_as_this_work_by_guess(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    """Sold: lists (which a new tool makes) and kites (which nobody we know of does)."""
    bid = uuid.UUID(business["id"])
    await price_book(services, bid, {"Buyer list": 100_000, "Kite": 100_000})
    await sell(services, bid, {"Buyer list": 4, "Kite": 4, "Order": 2})
    await release(services, "Leadloom launches AI for buyer lists", work=["data_lists"])
    await outside.look(services, bid)
    [item] = (await founder.get(b(business))).json()["items"]
    assert item["effect"]["won_deals"] == 4 and item["effect"]["share"] == 0.4 and item["effect"]["at_least"] is True
    assert "at least 4 in 10 of the money you won" in item["means"]


async def test_what_a_business_sells_also_comes_from_its_website(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        about = "We translate your letters"
        s.add(
            Offer(business_id=bid, key="care", name="Care plan", description=about, currency="INR", price_minor=500_000)
        )
        await s.flush()
        row = await s.get(Business, bid)
        assert row is not None
        sold = await sells.read(s, row)
    assert sold.kinds == ["translation"]
    assert sold.lines[sold.kinds[0]][0].price_minor == 500_000


async def test_news_reaches_every_business_once(
    services: Services, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.session() as s:
        await outside.queue_look(s, bid)
        await outside.queue_look(s, bid)
        mine = Job.business_id == bid, Job.kind == "strategy.outside.look"
        assert await s.scalar(select(func.count()).select_from(Job).where(*mine)) == 1
        await s.execute(delete(Job).where(*mine))


# ---------------------------------------------------------------- the simulation knows about it


async def test_a_new_tool_taking_customers_can_be_asked_in_words_and_with_a_button(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from tests.test_sim_engine_api import seed_sales

    bid = uuid.UUID(business["id"])
    await seed_sales(services, bid, goal=False)
    url = f"/api/v1/b/{bid}/strategy/engine/questions"

    async def ask(**body: Any) -> dict[str, Any]:
        first = (await founder.post(url, json=body)).json()
        await Worker(services).run_until_idle()
        out: dict[str, Any] = (await founder.get(f"{url}/{first['id']}")).json()
        return out

    said = await ask(text="What if a new AI tool takes 1 in 4 of our customers?")
    assert said["status"] == "answered", said
    assert "a new tool or rival takes 25% of your customers" in said["understood"]
    assert said["answer"]["trust"] != "high" and "your own guess" in said["answer"]["trust_reasons"][0]
    typical = said["answer"]["compared"]["typical"]["revenue"]
    assert typical["after"] == pytest.approx(typical["before"] * 0.75, rel=0.12)
    unknown = await ask(what={"rival": {"work": "bookkeeping", "takes_pct": 25}})
    assert unknown["status"] == "cannot" and "bookkeeping" in unknown["reply"]  # none of these deals name it


def test_the_ways_people_say_it() -> None:
    for text, want in {
        "What if a new AI tool takes 1 in 4 of our customers?": 25,
        "what if chatgpt takes half our clients": 50,
        "What if we lose 30% of our customers to a rival?": 30,
        "what if a competitor steals a quarter of our business": 25,
    }.items():
        got = whatifs._rival_rules(text, {})
        assert got is not None and got["takes_pct"] == pytest.approx(want), text
        assert whatifs.grounded(got["takes_pct"], text), text
    assert whatifs._rival_rules("What if we raise prices 10%?", {}) is None


def test_every_department_says_what_the_simulation_reads_from_it() -> None:
    """A department added next year can't be forgotten: this fails until it is in `engine/knows.py`."""
    assert knows.areas_known() == set(AREAS)
    for area, entries in knows._KNOWN.items():
        assert any(k.facts for k in entries), area
        assert all(f.what and f.how and not f.how.endswith(".") for k in entries for f in k.facts)


async def test_the_departments_say_how_fresh_they_are(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    empty = (await founder.get(b(business, "/knows"))).json()["departments"]
    assert [d["area"] for d in empty] == list(AREAS)
    sales = next(d for d in empty if d["area"] == "gtm")
    assert sales["state"] == "none" and all(f["add"] for f in sales["facts"] if f["use"] == "counted")
    await sell(services, bid, {"Bookkeeping": 3})
    sales = next(d for d in (await founder.get(b(business, "/knows"))).json()["departments"] if d["area"] == "gtm")
    assert sales["state"] == "current" and sales["latest"] == TODAY.isoformat()
    deals = next(f for f in sales["facts"] if f["what"] == "Deals")
    assert deals["count"] == 3 and deals["use"] == "counted" and deals["add"] == ""


async def test_the_shared_tables_hold_nothing_about_a_business(services: Services, business: dict[str, Any]) -> None:
    """`world_reach` is readable without a business: ids and a state, never words or figures."""
    assert set(WorldReach.__table__.columns.keys()) == {"item_id", "business_id", "state", "created_at", "updated_at"}
    for model in (WorldItem, WorldSearch, WorldSource, WorldFigure):
        assert "business_id" not in model.__table__.columns
    with pytest.raises(ValidationFailed):
        async with services.db.tenant(uuid.UUID(business["id"])) as s:
            row = await s.get(Business, uuid.UUID(business["id"]))
            assert row is not None
            await outside.add_watch(s, row, "words", "me@example.com", uuid.uuid4())


async def test_the_practice_client_who_sells_data_has_a_new_tool_to_look_at_and_is_made_once(
    services: Services, app: Any
) -> None:
    from projectx.seed_data_client import MADE_UP, SELLER, seed

    password = await seed(services)
    assert password is not None and await seed(services) is None  # a second run changes nothing
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        res = await c.post("/api/v1/auth/login", json={"email": SELLER, "password": password})
        assert res.status_code == 200, res.text
        page = (await c.get(b(res.json()["businesses"][0]))).json()
    first = page["items"][0]
    assert first["title"].startswith("Leadloom") and MADE_UP in first["says"]
    assert first["means"] and "Charge" in first["do"], first  # what to charge instead, from its own deals
    assert len(page["items"]) == 1  # the other two wait for one of our people
