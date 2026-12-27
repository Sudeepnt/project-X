"""The living website: a client's site that notices a visitor, remembers them and leads them back, honestly.

Each test acts as a real browser would: it loads the published page (which is the same for everyone), then makes
the page's one small call with the token the page carried.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from projectx.kernel import keys
from projectx.kernel.time import utcnow
from projectx.modules.gtm.growth.public import _form_token
from projectx.modules.product import live
from projectx.modules.product import live_nudges as reg
from projectx.modules.product.models import Offer, SiteCount, SiteVisitor
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.notifications.models import Notification
from projectx.spine.twin.models import Contact, Touch
from tests.conftest import new_business

BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
PLAN, WHOLESALE, TASTING = "office-coffee-plan", "cafe-wholesale", "tasting-visit"
HOME = [
    {"type": "hero", "title": "Coffee for offices and cafes", "text": "Roasted every week.", "button": "Get in touch"},
    {"type": "features", "title": "Why us", "items": [{"title": "Roasted to order"}]},
    {
        "type": "services",
        "title": "What we offer",
        "items": [
            {"title": "Cafe wholesale", "text": "Two espresso blends.", "price": "From 900 a kilo"},
            {"title": "Office coffee plan", "text": "Fresh beans every two weeks.", "price": "From 4,500 a month"},
            {"title": "Tasting visit", "text": "We bring three blends."},
        ],
    },
    {"type": "faq", "title": "Questions", "items": [{"title": "Do you deliver?", "text": "Yes."}]},
    {
        "type": "proof",
        "title": "What customers say",
        "items": [
            {"title": "Lovely people.", "text": "A cafe owner"},
            {"title": "The office coffee plan saved our mornings.", "text": "An office manager"},
        ],
    },
    {"type": "contact", "title": "Talk to us", "text": "Tell us what you need."},
]
PAGES = [
    {"slug": "home", "title": "Home", "sections": HOME},
    {"slug": "about", "title": "About", "sections": [{"type": "text", "title": "About us", "text": "Since 2019."}]},
    {"slug": "contact", "title": "Contact", "sections": [{"type": "contact", "title": "Get in touch"}]},
]


def b(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


async def _approve(services: Services, founder: Any, business: dict[str, Any], decision_id: str) -> None:
    res = await founder.post(b(business, f"/decisions/{decision_id}/approve"), json={})
    assert res.status_code == 200, res.text
    await Worker(services).run_until_idle()


async def living_site(
    services: Services, founder: Any, business: dict[str, Any], **settings: Any
) -> tuple[dict[str, Any], str]:
    """A published site with the living site switched on and its words approved. Returns (site, address name)."""
    site = (await founder.post(b(business, "/product/sites"), json={"theme": "warm"})).json()
    url = b(business, f"/product/sites/{site['id']}")
    assert (await founder.patch(url, json={"pages": PAGES})).status_code == 200
    card = (await founder.post(f"{url}/publish")).json()
    await _approve(services, founder, business, card["decision_id"])
    turned = await founder.patch(f"{url}/live", json={"on": True, "holdout_percent": 0, **settings})
    assert turned.status_code == 200, turned.text
    body = turned.json()
    assert body["state"] == "waiting_for_words" and body["decision"]["status"] == "waiting_for_approval"
    await _approve(services, founder, business, body["decision"]["decision_id"])
    live.forget_ctx()
    return site, business["slug"]


class Browser:
    """One visitor's browser: its own cookies, a normal user agent, and the page's token for its calls."""

    def __init__(self, app: Any, slug: str, **headers: str) -> None:
        self.slug = slug
        self.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"user-agent": BROWSER, **headers},
        )
        self.t, self.k, self.html = 0, "", ""

    async def open(self, page: str = "") -> httpx.Response:
        res = await self.http.get(f"/s/{self.slug}{'/' + page if page else ''}")
        found = re.search(r'data-t="(\d+)" data-k="(\w+)"', res.text)
        if found:
            self.t, self.k = int(found.group(1)), found.group(2)
        self.html = res.text
        return res

    async def tell(self, do: str, page: str = "home", **body: Any) -> httpx.Response:
        return await self.http.post(
            f"/s/{self.slug}/_live", json={"v": 1, "do": do, "page": page, "t": self.t, "k": self.k, **body}
        )

    async def visit(self, page: str = "", **body: Any) -> dict[str, Any]:
        await self.open(page)
        res = await self.tell("view", page or "home", **body)
        assert res.status_code == 200, res.text
        answer: dict[str, Any] = res.json()
        return answer

    @property
    def cookie(self) -> str | None:
        return self.http.cookies.get(live.COOKIE)

    async def close(self) -> None:
        await self.http.aclose()


async def rows(services: Services, business: dict[str, Any]) -> list[SiteVisitor]:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        found = list((await s.execute(select(SiteVisitor).order_by(SiteVisitor.first_seen_at))).scalars())
        for row in found:
            s.expunge(row)
    return found


async def counts(services: Services, business: dict[str, Any]) -> dict[str, int]:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        found = (await s.execute(select(SiteCount.kind, SiteCount.key, SiteCount.n))).all()
    return {f"{kind}:{key}" if key else kind: n for kind, key, n in found}


async def days_pass(services: Services, business: dict[str, Any], days: int) -> None:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        await s.execute(update(SiteVisitor).values(last_seen_at=utcnow() - timedelta(days=days)))


def slots(answer: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["slot"]: c for c in answer["changes"]}


@pytest.fixture
async def india(founder: Any) -> dict[str, Any]:
    """A business in a country where a site may remember visitors after telling them (no yes needed first)."""
    return await new_business(founder, country="IN")


# ---------------------------------------------------------------- a first visit


async def test_a_first_visit_gets_the_plain_page_and_is_remembered_in_a_row_not_in_the_cookie(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    site, slug = await living_site(services, founder, india)
    visitor = Browser(app, slug)
    page = await visitor.open()
    assert page.status_code == 200 and page.headers["cache-control"] == "public, max-age=60"
    assert "set-cookie" not in page.headers  # the page itself is the same for everyone and can be cached
    assert f'<script src="/s/{slug}/_live.js?v=' in page.text and "<script>" not in page.text  # no inline script
    script = await visitor.http.get(f"/s/{slug}/_live.js")
    assert script.status_code == 200 and "javascript" in script.headers["content-type"]
    assert "innerHTML" not in script.text  # words are written as text, never as markup

    res = await visitor.tell("view")
    answer = res.json()
    assert answer == {"v": 1, "live": True, "remembered": True, "ask": False, "changes": []}  # nothing to change yet
    cookie = res.headers["set-cookie"]
    assert cookie.startswith(f"{live.COOKIE}=") and "HttpOnly" in cookie and f"Path=/s/{slug}" in cookie
    assert "SameSite=lax" in cookie
    token = visitor.cookie
    assert token and len(token) >= 30
    (row,) = await rows(services, india)
    assert row.token_hash == live.token_hash(token) and token not in json.dumps(row.memory)  # only its hash is kept
    assert row.visits == 1 and row.views == 1 and row.memory == {"v": 1, "pages": {"home": 1}}
    assert row.contact_id is None and row.site_id == uuid.UUID(site["id"])
    answers = row.consent["purposes"]
    assert {p: answers[p]["ok"] for p in answers} == {"remember": True, "personalise": True, "measure": True}
    assert answers["remember"]["from"] == "notice" and answers["remember"]["notice"] == reg.NOTICE_VERSION
    assert live.may(row, "remember") and not live.may(row, "contact") and not live.may(None, "remember")
    assert (await counts(services, india)) == {"views": 1, "visitors": 1, "visits": 1, "page:home": 1}
    await visitor.close()


async def test_nothing_about_the_browser_is_stored() -> None:
    held = set(SiteVisitor.__table__.columns.keys())
    assert held == {
        "id",
        "business_id",
        "site_id",
        "token_hash",
        "first_seen_at",
        "last_seen_at",
        "visits",
        "views",
        "lang",
        "memory",
        "consent",
        "plain",
        "contact_id",
        "enquired_at",
    }, "a new column on the visitor row needs a look: no address, no browser string, nothing typed"


# ---------------------------------------------------------------- a return visit changes the page


async def test_looking_at_a_service_and_coming_back_changes_the_page(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    _, slug = await living_site(services, founder, india)
    visitor = Browser(app, slug)
    first_html = (await visitor.open()).text
    await visitor.tell("view")
    # The visitor reads about the office plan: within the same visit the main button and a small line follow.
    seen = (await visitor.tell("seen", offers=[PLAN])).json()
    now = slots(seen)
    assert now["hero_button"]["button"] == "Ask about Office coffee plan"
    assert now["hero_button"]["href"] == f"/s/{slug}/contact?about={PLAN}"
    assert now["bar"]["nudge"] == "next_step" and now["bar"]["text"] == "Interested in Office coffee plan?"
    assert "strip" not in now  # one push at a time
    (row,) = await rows(services, india)
    assert row.memory["offers"][PLAN]["n"] == 1 and row.visits == 1

    await days_pass(services, india, 3)
    back = await visitor.visit()
    changed = slots(back)
    assert changed["strip"]["nudge"] == "welcome_back_offer"
    assert changed["strip"]["text"] == "Welcome back. Still thinking about Office coffee plan?"
    assert changed["strip"]["button"] == "Ask about Office coffee plan"
    assert "bar" not in changed  # the welcome line is the one nudge; the foot line stays away
    moves = [m for c in back["changes"] if c["slot"] == "order" for m in c["moves"]]
    assert {"el": f"px-o-{PLAN}", "to": "first"} in moves  # their service comes first
    assert {"el": "px-s-2", "after": "px-s-0"} in moves  # the services sit right under the headline
    assert {"el": "px-s-4", "after": "px-s-2"} in moves and {"el": "px-p-4-1", "to": "first"} in moves  # proof
    (row,) = await rows(services, india)
    assert row.visits == 2 and row.memory["shown"]["welcome_back_offer"]["n"] == 1
    tally = await counts(services, india)
    assert tally["returning"] == 1 and tally[f"interest:{PLAN}"] == 1 and tally["shown:welcome_back_offer:a"] == 1

    # The page itself did not change: the same HTML for the returning visitor as for anyone (but for the time).
    def stable(html: str) -> str:
        return re.sub(r'(data-t|data-k|name="ts" value|name="tk" value)="\w+"', "", html)

    assert stable(visitor.html) == stable(first_html)
    stranger = Browser(app, slug)
    assert stable((await stranger.open()).text) == stable(first_html)
    assert (await stranger.visit())["changes"] == []  # and a stranger's answer holds nothing of the first visitor

    # Hide means hide, for good.
    await visitor.tell("act", nudge="welcome_back_offer", variant="a", what="hide")
    assert "strip" not in slots(await visitor.visit())
    await visitor.close()
    await stranger.close()


async def test_cards_that_were_only_on_screen_together_are_not_interest_in_any_of_them(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    _, slug = await living_site(services, founder, india)
    visitor = Browser(app, slug)
    await visitor.visit()
    together = (await visitor.tell("seen", offers=[WHOLESALE, PLAN, TASTING])).json()
    assert together["changes"] == []  # a row of three cards on a wide screen: nothing stands out, nothing changes
    await days_pass(services, india, 1)
    assert slots(await visitor.visit())["strip"]["nudge"] == "welcome_back"  # welcomed, but no service is named
    rested = slots((await visitor.tell("seen", read=[TASTING])).json())  # the pointer rested on one card
    assert rested["hero_button"]["button"] == "Ask about Tasting visit"
    on_contact = await visitor.visit("contact", about=WHOLESALE)  # pressing "Ask about this" is clearer still
    assert on_contact["about"]["name"] == "Cafe wholesale"
    assert on_contact["changes"] == []  # already on the contact page: nothing left to lead them to
    assert slots(await visitor.visit())["hero_button"]["button"] == "Ask about Cafe wholesale"
    await visitor.close()


async def test_a_line_is_not_shown_more_often_than_its_limit(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    _, slug = await living_site(services, founder, india)
    visitor = Browser(app, slug)
    await visitor.visit()
    await days_pass(services, india, 1)
    assert slots(await visitor.visit())["strip"]["nudge"] == "welcome_back"
    assert "strip" not in slots(await visitor.visit("about"))  # once per visit for this one
    for _ in range(2):
        await days_pass(services, india, 1)
        assert slots(await visitor.visit())["strip"]["nudge"] == "welcome_back"
    await days_pass(services, india, 1)
    assert "strip" not in slots(await visitor.visit())  # three visits at most
    await visitor.close()


# ---------------------------------------------------------------- consent


async def test_where_a_yes_is_needed_nothing_is_kept_until_the_visitor_says_yes(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    """`business` has no country set: unknown counts as "ask first"."""
    _, slug = await living_site(services, founder, business)
    refuser = Browser(app, slug)
    first = await refuser.visit()
    assert first == {"v": 1, "live": True, "remembered": False, "ask": True, "changes": []}
    assert refuser.cookie is None and await rows(services, business) == []
    assert (await refuser.tell("seen", offers=[PLAN])).json()["changes"] == []  # and nothing is noted either
    no = await refuser.tell("consent", answer="no")
    assert no.json()["remembered"] is False and refuser.cookie == live.REFUSED  # a cookie that names nobody
    again = await refuser.visit()
    assert again["ask"] is False and again["changes"] == [] and await rows(services, business) == []

    agreer = Browser(app, slug)
    assert (await agreer.visit())["ask"] is True
    yes = (await agreer.tell("consent", answer="yes")).json()
    assert yes["remembered"] is True and yes["ask"] is False
    (row,) = await rows(services, business)
    assert row.consent["purposes"]["personalise"]["from"] == "banner"
    tally = await counts(services, business)
    assert tally["asked"] == 2 and tally["yes"] == 1 and tally["no"] == 1 and tally["visitors"] == 1
    # Saying no later takes the memory away again.
    await agreer.tell("consent", answer="no")
    assert await rows(services, business) == [] and agreer.cookie == live.REFUSED
    await refuser.close()
    await agreer.close()


async def test_the_founder_can_make_every_visitor_be_asked_and_a_european_visitor_always_is(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    site, slug = await living_site(services, founder, india)
    from_europe = Browser(app, slug, **{"cf-ipcountry": "DE"})
    assert (await from_europe.visit())["ask"] is True and await rows(services, india) == []
    local = Browser(app, slug)
    assert (await local.visit())["remembered"] is True
    url = b(india, f"/product/sites/{site['id']}/live")
    tightened = (await founder.patch(url, json={"consent": "always"})).json()
    assert tightened["settings"]["asks_first"] is True
    newcomer = Browser(app, slug)
    assert (await newcomer.visit())["ask"] is True
    for browser in (from_europe, local, newcomer):
        await browser.close()


async def test_global_privacy_control_and_do_not_track_mean_no_memory_at_all(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    _, slug = await living_site(services, founder, india)
    for header in ("sec-gpc", "dnt"):
        private = Browser(app, slug, **{header: "1"})
        answer = await private.visit()
        assert answer["remembered"] is False and answer["changes"] == [] and answer["signal"] is True
        assert private.cookie is None
        await private.close()
    assert await rows(services, india) == []
    assert (await counts(services, india)) == {"views": 2}  # a nameless view count, and nothing else

    # Someone remembered earlier who then turns the signal on is forgotten at their next visit.
    visitor = Browser(app, slug)
    await visitor.visit()
    assert len(await rows(services, india)) == 1
    visitor.http.headers["sec-gpc"] = "1"
    res = await visitor.tell("view")
    assert res.json()["remembered"] is False and "Max-Age=0" in res.headers["set-cookie"]
    assert await rows(services, india) == []
    await visitor.close()


async def test_forget_me_works_at_once(app: Any, services: Services, founder: Any, india: dict[str, Any]) -> None:
    _, slug = await living_site(services, founder, india)
    visitor = Browser(app, slug)
    await visitor.visit()
    await visitor.tell("seen", offers=[PLAN, WHOLESALE])
    held = (await visitor.tell("me")).json()["me"]  # the visitor can read exactly what is held
    assert held["pages"] == ["Home"] and held["offers"] == ["Cafe wholesale", "Office coffee plan"]
    assert held["visits"] == 1 and held["wrote"] is None
    gone = (await visitor.tell("forget")).json()
    assert gone["remembered"] is False and gone["forgotten"] is True
    assert await rows(services, india) == [] and visitor.cookie == live.REFUSED
    await days_pass(services, india, 2)
    later = await visitor.visit()
    assert later["remembered"] is False and later["changes"] == [] and await rows(services, india) == []
    assert (await counts(services, india))["forgot"] == 1
    # They can change their mind: "Remember me on this site" is a yes like any other.
    again = (await visitor.tell("consent", answer="yes")).json()
    assert again["remembered"] is True and len(await rows(services, india)) == 1
    await visitor.close()


# ---------------------------------------------------------------- the visitor joins the contact


async def _send_form(visitor: Browser, services: Services, site_id: str, **fields: str) -> httpx.Response:
    ts = int(time.time()) - 30
    token = _form_token(keys.signing(services.settings, "form"), uuid.UUID(site_id), ts)
    form = {"name": "Asha Rao", "email": "asha@pinecrest.example", "message": "A price list please, call 98200 00000"}
    return await visitor.http.post(f"/s/{visitor.slug}/contact", data={**form, "ts": str(ts), "tk": token, **fields})


async def test_sending_the_form_joins_the_visitor_to_the_contact_and_feeds_the_numbers(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    site, slug = await living_site(services, founder, india)
    bid = uuid.UUID(india["id"])
    visitor = Browser(app, slug)
    await visitor.visit(src={"utm_source": "Instagram", "utm_campaign": "spring", "ref": "instagram.com"})
    await visitor.tell("seen", offers=[PLAN, TASTING], clicked=[PLAN])
    await visitor.tell("act", nudge="next_step", variant="a", what="click")
    asking = await visitor.visit("contact", about=PLAN)
    assert asking["about"] == {"key": PLAN, "name": "Office coffee plan", "note": "About: Office coffee plan"}
    assert reg.SYSTEM_LINES["form_note"] in visitor.html  # the form says the visits are kept with the message
    sent = await _send_form(visitor, services, site["id"], about=PLAN)
    assert sent.status_code == 200 and "Thank you" in sent.text and sent.headers["cache-control"] == "no-store"

    async with services.db.tenant(bid) as s:
        contact = await s.scalar(select(Contact).where(Contact.email == "asha@pinecrest.example"))
        assert contact is not None and contact.source == "website"
        assert contact.first_touch["platform"] == "instagram" and contact.first_touch["utm"]["utm_campaign"] == "spring"
        assert contact.attributes["website_about"] == "Office coffee plan" and contact.lead_score >= 20
        touch = await s.scalar(select(Touch).where(Touch.contact_id == contact.id, Touch.kind == "form_submit"))
        assert touch is not None and touch.channel == "website"
        assert touch.data["about"] == PLAN and touch.data["looked_at"] == [PLAN]  # not what was merely on screen
        note = await s.scalar(select(Notification).where(Notification.kind == "website.message"))
        assert note is not None and note.body.startswith("About Office coffee plan. ")
    (row,) = await rows(services, india)
    assert row.contact_id == contact.id and row.enquired_at is not None
    assert row.consent["purposes"]["contact"]["from"] == "form" and live.may(row, "contact")
    assert "asha" not in json.dumps(row.memory).lower() and "98200" not in json.dumps(row.memory)

    # The business sees what this person looked at; and before the form there was no list of people at all.
    base = b(india, f"/product/sites/{site['id']}/live")
    people = (await founder.get(f"{base}/contacts")).json()
    assert [p["contact_id"] for p in people["items"]] == [str(contact.id)] and people["next_cursor"] is None
    assert people["items"][0]["looked_at"] == ["Office coffee plan"]
    looked = (await founder.get(f"{base}/contacts/{contact.id}")).json()
    assert looked["remembered"] is True and looked["visits"] == 1 and looked["browsers"] == 1
    assert looked["offers"][0]["name"] == "Office coffee plan" and looked["offers"][0]["score"] >= 4
    assert [(o["offer"], o["closely"]) for o in looked["offers"]] == [(PLAN, True), (TASTING, False)]
    assert {p["slug"] for p in looked["pages"]} == {"home", "contact"}
    assert looked["came_from"] == {"utm_source": "instagram", "utm_campaign": "spring", "ref": "instagram.com"}
    assert [line["key"] for line in looked["lines_seen"]] == ["ask_about", "next_step"]
    nobody = (await founder.get(f"{base}/contacts/{uuid.uuid4()}")).json()
    assert nobody["remembered"] is False and nobody["say"]

    # The founder's numbers: counts, and which line was followed by the enquiry.
    numbers = (await founder.get(f"{base}/numbers?days=7")).json()
    assert numbers["totals"] == {
        "views": 2,
        "visitors": 1,
        "visits": 1,
        "returning": 0,
        "enquiries": 1,
        "enquiries_from_remembered": 1,
        "enquiries_from_returning": 0,
    }
    assert len(numbers["by_day"]) == 7 and numbers["by_day"][-1]["enquiries"] == 1
    interest = {i["offer"]: i for i in numbers["interests"]}
    assert interest[PLAN] == {
        "offer": PLAN,
        "name": "Office coffee plan",
        "visitors": 1,
        "enquiries": 1,
        "asked_about": 1,
    }
    line = next(row for row in numbers["lines"] if row["key"] == "next_step")
    assert line["shown"] == 1 and line["clicks"] == 1 and line["enquiries_after_seeing"] == 1
    assert line["enquiries_after_click"] == 1 and line["rate"] == 1.0
    assert numbers["compare"]["enough"] is False and "Too early" in numbers["compare"]["say"]
    assert numbers["remembered_now"] == 1 and numbers["known_now"] == 1
    cockpit = (await founder.get(b(india, "/cockpit"))).json()["numbers"]
    assert cockpit["site_visitors_7d"] == 1 and cockpit["site_enquiries_7d"] == 1

    # After writing, the pushing stops: a thank-you instead, and the main button is itself again.
    await days_pass(services, india, 2)
    after = slots(await visitor.visit())
    assert after["strip"]["nudge"] == "thanks" and after["strip"]["button"] == "" and "hero_button" not in after
    # Coming back as a known contact is one touch for the day and a note to the team.
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        visit = await s.scalar(select(Touch).where(Touch.contact_id == contact.id, Touch.kind == "page_view"))
        assert visit is not None and visit.data["visits"] == 2
        back = await s.scalar(select(Notification).where(Notification.kind == "website.return"))
        assert back is not None and "Asha Rao is back" in back.title
        assert back.body == "Visit 2. Looked at Office coffee plan."

    # No personal data in the ledger: not the name, the address, the message, or the browser's token.
    async with services.db.tenant(bid) as s:
        events = (await s.execute(select(LedgerEvent.type, LedgerEvent.data))).all()
    text = json.dumps([[t, d] for t, d in events]).lower()
    assert "product.site.changed" in text
    for secret in ("asha", "pinecrest", "price list", "98200", (visitor.cookie or "x").lower(), row.token_hash):
        assert secret not in text, secret

    # Erasing the contact erases what the website remembered about them.
    erased = await founder.post(
        b(india, "/gtm/compliance/requests"), json={"kind": "erase", "contact_id": str(contact.id)}
    )
    assert erased.status_code < 300, erased.text
    await Worker(services).run_until_idle()
    assert await rows(services, india) == []
    await visitor.close()


async def test_a_form_from_someone_the_site_does_not_remember_still_counts(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    site, slug = await living_site(services, founder, india)
    private = Browser(app, slug, **{"sec-gpc": "1"})
    await private.visit("contact")
    assert (await _send_form(private, services, site["id"], email="quiet@example.com")).status_code == 200
    assert await rows(services, india) == []
    tally = await counts(services, india)
    assert tally["enquiries"] == 1 and "enquiries_remembered" not in tally
    bad = await _send_form(private, services, site["id"], email="not-an-address")
    assert bad.status_code == 422 and "Please give an email address" in bad.text and "<form" in bad.text
    await private.close()


# ---------------------------------------------------------------- machines, floods and bad input


async def test_a_bot_is_ignored_and_a_forged_or_cross_site_call_gets_nothing(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    _, slug = await living_site(services, founder, india)
    for agent in ("Mozilla/5.0 (compatible; Googlebot/2.1)", "curl/8.5", "python-httpx/0.28", ""):
        bot = Browser(app, slug)
        bot.http.headers["user-agent"] = agent
        assert (await bot.open()).status_code == 200  # machines may read the page
        answer = (await bot.tell("view")).json()
        assert answer["live"] is False and answer["changes"] == [] and bot.cookie is None
        await bot.close()
    prefetch = Browser(app, slug, **{"sec-purpose": "prefetch"})
    assert (await prefetch.visit())["live"] is False
    forger = Browser(app, slug)
    await forger.open()
    forger.k = "0" * 24  # not the token the page carried
    assert (await forger.tell("view")).json()["live"] is False
    forger.t, forger.k = int(time.time()) - 200_000, "é" * 24  # an old page, and not even plain letters
    assert (await forger.tell("view")).json()["live"] is False
    elsewhere = Browser(app, slug, origin="https://evil.example")
    await elsewhere.open()
    assert (await elsewhere.tell("view")).status_code == 403
    assert await rows(services, india) == [] and await counts(services, india) == {}
    for browser in (prefetch, forger, elsewhere):
        await browser.close()


async def test_a_huge_or_malformed_report_is_refused_and_junk_is_never_stored(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    _, slug = await living_site(services, founder, india)
    visitor = Browser(app, slug)
    await visitor.open()
    url = f"/s/{slug}/_live"
    huge = await visitor.http.post(url, content=b'{"do":"view","pad":"' + b"x" * 3_000_000 + b'"}')
    assert huge.status_code == 413 and huge.headers["cache-control"] == "private, no-store"
    for bad in (b"not json", b"[]", b'{"do":"dance"}', b'{"do":"seen","offers":"all"}', b'{"do":"view","t":"soon"}'):
        refused = await visitor.http.post(url, content=bad, headers={"content-type": "application/json"})
        assert refused.status_code == 400, bad
    too_many = await visitor.tell("seen", offers=[f"o{i}" for i in range(40)])
    assert too_many.status_code == 400
    assert await rows(services, india) == []

    # A well-formed report full of junk: only names that exist on the published site are kept.
    await visitor.tell("view", "no-such-page", src={"utm_source": "someone@example.com", "pxc": "<script>"})
    await visitor.tell("seen", offers=["someone@example.com", PLAN, "x" * 80], clicked=["<b>"])
    await visitor.tell("act", nudge="made_up", what="click")
    (row,) = await rows(services, india)
    assert set(row.memory) == {"v", "offers", "shown"} and set(row.memory["offers"]) == {PLAN}
    assert set(row.memory["shown"]) <= set(reg.BY_KEY)
    assert "example.com" not in json.dumps(row.memory) and "script" not in json.dumps(row.memory)
    await visitor.close()


async def test_what_is_personal_is_never_cacheable(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    _, slug = await living_site(services, founder, india)
    visitor = Browser(app, slug)
    await visitor.open()
    for res in (
        await visitor.tell("view"),
        await visitor.tell("seen", offers=[PLAN]),
        await visitor.tell("me"),
        await visitor.tell("forget"),
        await visitor.http.post(f"/s/{slug}/_live", content=b"{"),
    ):
        assert res.headers["cache-control"] == "private, no-store" and res.headers["vary"] == "Cookie"
        assert res.headers["x-robots-tag"] == "noindex"
    for path in ("", "/about", "/contact"):
        page = await visitor.http.get(f"/s/{slug}{path}")
        assert page.headers["cache-control"] == "public, max-age=60" and "set-cookie" not in page.headers
    assert "public" in (await visitor.http.get(f"/s/{slug}/_live.js")).headers["cache-control"]
    await visitor.close()


async def test_one_place_cannot_start_endless_memories(
    app: Any, services: Services, founder: Any, india: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, slug = await living_site(services, founder, india)
    monkeypatch.setattr(live, "NEW_PER_HOUR", 3)
    for i in range(5):
        fresh = Browser(app, slug)
        answer = await fresh.visit()
        assert answer["live"] is True and answer["remembered"] is (i < 3)  # then the plain site, still served
        await fresh.close()
    assert len(await rows(services, india)) == 3
    monkeypatch.setattr(live, "REPORTS_PER_MINUTE", 2)
    noisy = Browser(app, slug)
    await noisy.open()
    codes = [(await noisy.tell("me")).status_code for _ in range(4)]
    assert 429 in codes
    await noisy.close()


# ---------------------------------------------------------------- one business never reads another's visitors


async def test_one_business_can_never_read_anothers_visitors(app: Any, services: Services, founder: Any) -> None:
    one, two = await new_business(founder, country="IN"), await new_business(founder, country="IN")
    site_one, slug_one = await living_site(services, founder, one)
    site_two, slug_two = await living_site(services, founder, two)
    a, c = Browser(app, slug_one), Browser(app, slug_two)
    await a.visit()
    await a.tell("seen", offers=[PLAN])
    await c.visit()
    for mine, theirs in ((one, two), (two, one)):
        async with services.db.tenant(uuid.UUID(mine["id"])) as s:  # row-level security, not a WHERE clause
            seen = (await s.execute(select(SiteVisitor.business_id))).scalars().all()
            tallies = (await s.execute(select(SiteCount.business_id))).scalars().all()
            sold = (await s.execute(select(Offer.business_id))).scalars().all()
        assert set(seen) == {uuid.UUID(mine["id"])} and len(seen) == 1
        assert set(tallies) == {uuid.UUID(mine["id"])} and set(sold) == {uuid.UUID(mine["id"])}
        assert uuid.UUID(theirs["id"]) not in {*seen, *tallies, *sold}
    async with services.db.session() as s:  # no business chosen: nothing at all
        assert (await s.execute(select(SiteVisitor.id))).scalars().all() == []
    # One site's cookie means nothing on another site.
    stolen = a.cookie
    assert stolen is not None
    thief = Browser(app, slug_two)
    thief.http.cookies.set(live.COOKIE, stolen, path=f"/s/{slug_two}")
    assert (await thief.visit())["changes"] == []
    assert (await thief.tell("me")).json()["me"]["offers"] == []  # a fresh memory, not the other site's
    # And one business's people cannot ask for another's site.
    other = await founder.get(b(two, f"/product/sites/{site_one['id']}/live/numbers"))
    assert other.status_code == 404
    assert (await founder.get(b(two, f"/product/sites/{site_one['id']}/live"))).status_code == 404
    assert (await founder.delete(b(two, f"/product/sites/{site_one['id']}/live/visitors"))).status_code == 404
    assert site_two["id"] != site_one["id"]
    for browser in (a, c, thief):
        await browser.close()


# ---------------------------------------------------------------- forgetting by time


async def test_old_memories_are_deleted_in_batches_and_counts_past_their_time_too(
    app: Any, services: Services, founder: Any, india: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    site, slug = await living_site(services, founder, india, retention_days=30)
    bid = uuid.UUID(india["id"])
    for _ in range(5):
        old = Browser(app, slug)
        await old.visit()
        await old.close()
    await days_pass(services, india, 45)
    recent = Browser(app, slug)
    await recent.visit()
    async with services.db.tenant(bid) as s:
        s.add(
            SiteCount(
                business_id=bid,
                site_id=uuid.UUID(site["id"]),
                day=(utcnow() - timedelta(days=live.COUNTS_KEPT_DAYS + 5)).date(),
                kind="views",
                key="",
                n=9,
            )
        )
    monkeypatch.setattr(live, "BATCH", 2)  # five old rows take three rounds
    out = await live.forget_old(services, bid)
    assert out == {"visitors": 5, "counts": 1}
    (kept,) = await rows(services, india)
    assert kept.token_hash == live.token_hash(recent.cookie or "")
    assert (await counts(services, india))["visitors"] == 6  # today's counts stay: they never held anyone

    # The daily cycle runs it; a longer keep time keeps longer.
    await days_pass(services, india, 45)
    url = b(india, f"/product/sites/{site['id']}/live")
    assert (await founder.patch(url, json={"retention_days": 90})).json()["settings"]["retention_days"] == 90
    await live.daily(services, bid)
    assert len(await rows(services, india)) == 1
    assert (await founder.patch(url, json={"retention_days": 30})).status_code == 200
    await live.daily(services, bid)
    assert await rows(services, india) == []
    assert (await founder.patch(url, json={"retention_days": 3})).status_code == 422
    # The owner can also forget everyone at once.
    await recent.visit()
    wiped = await founder.delete(f"{url}/visitors")
    assert wiped.status_code == 200 and wiped.json() == {"forgotten": 1} and await rows(services, india) == []
    await recent.close()


# ---------------------------------------------------------------- words: approved, honest, the founder's own


async def test_only_approved_words_reach_a_visitor_and_dishonest_words_are_refused(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    site, slug = await living_site(services, founder, india)
    url = b(india, f"/product/sites/{site['id']}/live")
    for words, why in (
        ({"text": "Hurry, only 3 left of {offer}!", "button": "Ask about {offer}"}, "not allowed"),
        ({"text": "Welcome back. {offer} ends today.", "button": "Ask about {offer}"}, "not allowed"),
        ({"text": "Welcome back. 20% off {offer} for you.", "button": "Ask about {offer}"}, "not allowed"),
        ({"text": "Join 500 happy offices with {offer}.", "button": "Ask about {offer}"}, "can't hold a number"),
        ({"text": "{offer} is from 4,500 a month.", "button": "Ask about {offer}"}, "can't hold a number"),
        ({"text": "Hello {name}, back for {offer}?", "button": "Ask about {offer}"}, "can't be used here"),
        ({"text": "<b>Welcome</b> back to {offer}", "button": "Ask about {offer}"}, "plain words only"),
        ({"text": "", "button": "Ask about {offer}"}, "needs its line"),
        ({"text": "x" * 161, "button": "Ask about {offer}"}, "up to 160"),
    ):
        refused = await founder.patch(url, json={"lines": {"welcome_back_offer": [words]}})
        assert refused.status_code == 422 and why in refused.json()["detail"], refused.text
    typed = await founder.patch(url, json={"lines": {"reply_time": [{"text": "We answer within an hour."}]}})
    assert typed.status_code == 422 and "can't be typed by hand" in typed.json()["detail"]
    assert (await founder.patch(url, json={"lines": {"made_up": [{"text": "x"}]}})).status_code == 422
    assert (await founder.patch(url, json={"nudges": {"countdown": True}})).status_code == 422

    # The founder's own words, in two wordings.
    mine = [
        {"text": "Good to see you again. Shall we talk about {offer}?", "button": "Ask about {offer}"},
        {"text": "Back for {offer}? Tell us about your team.", "button": "Ask about {offer}"},
    ]
    saved = (await founder.patch(url, json={"lines": {"welcome_back_offer": mine}})).json()
    nudge = next(n for n in saved["nudges"] if n["key"] == "welcome_back_offer")
    assert nudge["status"] == "changed_needs_your_yes" and [v["id"] for v in nudge["draft"]] == ["a", "b"]
    assert nudge["approved"][0]["text"] == "Welcome back. Still thinking about {offer}?" and saved["words_changed"]
    assert saved["decision"] is None and saved["pending_decision_id"] is None

    visitor = Browser(app, slug)
    await visitor.visit()
    await visitor.tell("seen", offers=[PLAN])
    await days_pass(services, india, 1)
    before = slots(await visitor.visit())["strip"]
    assert before["text"] == "Welcome back. Still thinking about Office coffee plan?"  # still the approved words

    # The founder can look before asking: the draft words for an example visitor.
    look = (await founder.get(f"{url}/preview?as=returning_interested&offer={PLAN}")).json()
    assert look["who"] == "Someone who came back after reading about a service"
    strip = next(c for c in look["changes"] if c["where"] == "strip")
    assert strip["text"] in {v["text"].replace("{offer}", "Office coffee plan") for v in mine}
    assert (await founder.get(f"{url}/preview?as=new")).json()["say"].startswith("Nothing changes")
    assert (await founder.get(f"{url}/preview?as=nobody")).status_code == 422

    card = (await founder.post(f"{url}/publish")).json()
    assert card["status"] == "waiting_for_approval"
    again = (await founder.post(f"{url}/publish")).json()
    assert again["decision_id"] == card["decision_id"]  # asking twice is one card
    decision = (await founder.get(b(india, f"/decisions/{card['decision_id']}"))).json()
    shown = next(line for line in decision["preview"]["lines"] if line["key"] == "welcome_back_offer")
    assert shown["status"] == "changed" and [w["text"] for w in shown["wordings"]] == [m["text"] for m in mine]
    assert reg.SYSTEM_LINES["notice"] in decision["preview"]["always_says"]
    assert (await founder.get(url)).json()["pending_decision_id"] == card["decision_id"]
    assert "Still thinking" in slots(await visitor.visit("about"))["strip"]["text"]  # waiting is not approved

    # A pages publish approved in between keeps the approved words and does not smuggle the draft ones in.
    pages = json.loads(json.dumps(PAGES))
    pages[0]["sections"][0]["title"] = "Coffee, roasted this week"
    site_url = b(india, f"/product/sites/{site['id']}")
    await founder.patch(site_url, json={"pages": pages})
    pages_card = (await founder.post(f"{site_url}/publish")).json()
    listed = (await founder.get(site_url)).json()
    assert listed["pending_decision_id"] == pages_card["decision_id"] and listed["live"] == {"on": True, "ready": True}
    await _approve(services, founder, india, pages_card["decision_id"])
    live.forget_ctx()
    await days_pass(services, india, 1)
    assert "Still thinking" in slots(await visitor.visit())["strip"]["text"]
    assert "Coffee, roasted this week" in visitor.html

    await _approve(services, founder, india, card["decision_id"])
    live.forget_ctx()
    await days_pass(services, india, 1)
    after = slots(await visitor.visit())["strip"]
    assert after["text"] in {m["text"].replace("{offer}", "Office coffee plan") for m in mine}
    assert "Coffee, roasted this week" in visitor.html  # the words card changed the words only
    kept = after["variant"]
    await days_pass(services, india, 1)
    assert slots(await visitor.visit())["strip"]["variant"] == kept  # a visitor stays on one wording
    state = (await founder.get(url)).json()
    assert state["words_changed"] is False and state["pending_decision_id"] is None and state["state"] == "on"
    assert (await founder.post(f"{url}/publish")).status_code == 422  # nothing new to approve

    # Undo puts the earlier words back, and nothing else.
    assert (await founder.post(b(india, f"/decisions/{card['decision_id']}/undo"))).status_code == 200
    await Worker(services).run_until_idle()
    live.forget_ctx()
    await days_pass(services, india, 1)
    assert "Still thinking" in slots(await visitor.visit())["strip"]["text"]
    assert "Coffee, roasted this week" in visitor.html
    await visitor.close()


async def test_switching_off_is_instant_and_each_nudge_has_its_own_switch(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    site, slug = await living_site(services, founder, india)
    url = b(india, f"/product/sites/{site['id']}/live")
    visitor = Browser(app, slug)
    await visitor.visit()
    await visitor.tell("seen", offers=[PLAN])
    switches = {"next_step": False, "offer_first": False, "proof_up": False}
    off = (await founder.patch(url, json={"nudges": switches})).json()
    assert {n["key"]: n["status"] for n in off["nudges"]}["next_step"] == "off"
    changed = (await visitor.tell("seen", clicked=[WHOLESALE])).json()
    assert set(slots(changed)) == {"hero_button"}
    await days_pass(services, india, 1)
    back = await visitor.visit()
    assert all(c["nudge"] != "offer_first" for c in back["changes"]) and "strip" in slots(back)

    stopped = (await founder.patch(url, json={"on": False})).json()
    assert stopped["state"] == "off" and stopped["on"] is False and stopped["ready"] is True
    page = await visitor.open()
    assert "_live.js" not in page.text and "data-live" not in page.text  # the published page, and nothing more
    assert (await visitor.tell("view")).json() == {
        "v": 1,
        "live": False,
        "remembered": False,
        "ask": False,
        "changes": [],
    }
    on = (await founder.patch(url, json={"on": True})).json()
    assert on["state"] == "on" and on["decision"] is None  # the words were approved before: no new card
    assert (await visitor.visit())["live"] is True
    await visitor.close()


async def test_a_fact_is_shown_only_while_the_records_prove_it(
    app: Any, services: Services, founder: Any, india: dict[str, Any]
) -> None:
    from projectx.modules.ops.models import Ticket

    site, slug = await living_site(services, founder, india)
    bid = uuid.UUID(india["id"])
    url = b(india, f"/product/sites/{site['id']}/live")
    visitor = Browser(app, slug)
    assert "contact" not in slots(await visitor.visit())  # no records, no claim
    fact = next(n for n in (await founder.get(url)).json()["nudges"] if n["key"] == "reply_time")["fact"]
    assert fact["proved"] is False and "don't prove" in fact["say"]

    now = utcnow()
    async with services.db.tenant(bid) as s:
        for i in range(12):
            s.add(
                Ticket(
                    business_id=bid,
                    subject=f"Question {i}",
                    body="?",
                    created_at=now - timedelta(days=2, hours=5),
                    first_response_at=now - timedelta(days=2, hours=5 if i == 0 else 3),
                )
            )
    await live.daily(services, bid)  # the daily job reads the records again
    shown = slots(await visitor.visit())["contact"]
    assert shown["nudge"] == "reply_time" and shown["text"] == "We usually answer within four hours."
    fact = next(n for n in (await founder.get(url)).json()["nudges"] if n["key"] == "reply_time")["fact"]
    assert fact["proved"] is True and fact["value"] == "four hours" and fact["from_records"] == 12

    # Replies get slow: the line comes off by itself.
    async with services.db.tenant(bid) as s:
        await s.execute(update(Ticket).values(first_response_at=None))
    await live.daily(services, bid)
    assert "contact" not in slots(await visitor.visit())
    await visitor.close()


def test_the_chooser_is_plain_code_and_never_shows_more_than_one_push() -> None:
    offers = {PLAN: {"key": PLAN, "name": "Office coffee plan"}}
    lines = reg.default_lines()
    on = {n.key: True for n in reg.NUDGES}
    page = PAGES[0]

    def pick(**seen: Any) -> list[dict[str, Any]]:
        state = live.Seen(**{"visitor": "v", "visits": 1, "views": 1, "interest": None, "enquired": False, **seen})
        return live.choose(
            page=page,
            offers=offers,
            lines=lines,
            on=on,
            facts={},
            seen=state,
            base="",
            business_name="Hillside",
            now=utcnow(),
        )

    assert pick() == []  # a first visit with no interest: the page as published
    for state in ({"visits": 4, "interest": PLAN}, {"interest": PLAN}, {"visits": 2}, {"visits": 3, "enquired": True}):
        chosen = pick(**state)
        pushes = [c for c in chosen if reg.BY_KEY[c["nudge"]].push]
        assert len(pushes) == 1, state
        for change in chosen:  # every word comes from the approved lines and the published names
            assert "{" not in change.get("text", "") + change.get("button", "")
    assert [c["nudge"] for c in pick(visits=3, enquired=True, interest=PLAN)] == ["thanks"]  # no pushing after
    gone = [c["nudge"] for c in pick(visits=2, interest="gone-from-the-site")]
    assert gone == []  # an offer no longer on the site names nothing: no line rather than a half-filled one
    assert all(n.slot in {"strip", "bar", "hero_button", "contact", "order"} for n in reg.NUDGES)
    assert reg.fill("Ask about {offer}", {"offer": None}) == ""  # a line that can't be filled is not shown


# ---------------------------------------------------------------- machines read the site; people with a keyboard too


async def test_machines_can_read_the_site_and_the_page_passes_the_accessibility_basics(
    app: Any, services: Services, client: httpx.AsyncClient, founder: Any, india: dict[str, Any]
) -> None:
    site, slug = await living_site(services, founder, india)
    base = f"{services.settings.base_url}/s/{slug}"
    robots = await client.get(f"/s/{slug}/robots.txt")
    assert robots.status_code == 200 and f"Sitemap: {base}/sitemap.xml" in robots.text and "Allow: /" in robots.text
    sitemap = await client.get(f"/s/{slug}/sitemap.xml")
    assert sitemap.headers["content-type"].startswith("application/xml")
    assert f"<loc>{base}</loc>" in sitemap.text and f"<loc>{base}/about</loc>" in sitemap.text
    llms = (await client.get(f"/s/{slug}/llms.txt")).text
    assert (
        "## What we offer" in llms
        and "- Office coffee plan: Fresh beans every two weeks. Price: From 4,500 a month." in llms
    )
    assert f"- [About]({base}/about)" in llms and f"Write to us: {base}/contact" in llms
    assert (await client.get("/s/no-such-business/robots.txt")).status_code == 404

    html = (await client.get(f"/s/{slug}")).text
    data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))  # type: ignore[union-attr]
    assert data["@type"] == "Organization" and data["url"] == base
    sold = {o["name"]: o for o in data["makesOffer"]}
    assert set(sold) == {"Cafe wholesale", "Office coffee plan", "Tasting visit"}
    assert sold["Office coffee plan"]["priceSpecification"]["description"] == "From 4,500 a month"
    assert "priceSpecification" not in sold["Tasting visit"]  # no price on the site, none invented
    assert f'<link rel="canonical" href="{base}">' in html

    # Accessibility basics: a skip link, a main landmark, a label for every field, a named menu, one main heading.
    assert '<a class="skip" href="#main">Skip to content</a>' in html and '<main id="main">' in html
    assert '<nav aria-label="Pages">' in html and '<html lang="en">' in html
    fields = re.findall(r'<(?:input|textarea) id="([\w-]+)"', html)
    assert len(fields) == 4 and all(f'<label for="{field}">' in html for field in fields)
    assert "placeholder=" not in html and html.count("<h1") == 1
    about = (await client.get(f"/s/{slug}/about")).text
    assert '<h1 class="sr">About</h1>' in about  # a page without a headline still has one for screen readers
    assert f'href="/s/{slug}"' in html and f'href="/s/{slug}/"' not in html  # the home link has no stray slash
    slash = await client.get(f"/s/{slug}/")
    assert slash.status_code == 308 and slash.headers["location"] == f"/s/{slug}"

    # A weak colour or a missing contact page is a warning on the site and on the publish card, not a wall.
    url = b(india, f"/product/sites/{site['id']}")
    pages = [p for p in json.loads(json.dumps(PAGES)) if p["slug"] != "contact"]
    pages[0]["sections"][2]["title"] = ""
    draft = (await founder.patch(url, json={"pages": pages})).json()
    assert len(draft["warnings"]) == 2 and "contact" in draft["warnings"][0] and "no heading" in draft["warnings"][1]
    card = (await founder.post(f"{url}/publish")).json()
    preview = (await founder.get(b(india, f"/decisions/{card['decision_id']}"))).json()["preview"]
    assert preview["warnings"] == draft["warnings"] and preview["url"] == base
    from projectx.modules.product.site_files import accessibility
    from projectx.spine.look import contrast, on_colour

    assert (
        contrast("#000000", "#ffffff") == 21.0
        and on_colour("#ffe066") == "#111111"
        and on_colour("#0b3d91") == "#ffffff"
    )
    assert [w["check"] for w in accessibility(PAGES, "#ffe066", "#ffffff")] == ["link_contrast"]


async def test_what_the_business_sells_is_one_list_filled_from_the_site(
    services: Services, founder: Any, india: dict[str, Any]
) -> None:
    site, _ = await living_site(services, founder, india)
    listed = (await founder.get(b(india, "/product/offers"))).json()
    assert [(o["key"], o["price_text"], o["buy"], o["source"]) for o in listed["items"]] == [
        (WHOLESALE, "From 900 a kilo", "ask", "site"),
        (PLAN, "From 4,500 a month", "ask", "site"),
        (TASTING, "", "ask", "site"),
    ]
    tasting = listed["items"][2]
    booked = await founder.patch(
        b(india, f"/product/offers/{tasting['id']}"), json={"buy": "book", "buy_url": "https://cal.example/hillside"}
    )
    assert booked.status_code == 200 and booked.json()["buy"] == "book"
    assert (
        await founder.patch(b(india, f"/product/offers/{tasting['id']}"), json={"buy": "barter"})
    ).status_code == 422
    bad_url = await founder.patch(b(india, f"/product/offers/{tasting['id']}"), json={"buy_url": "javascript:alert(1)"})
    assert bad_url.status_code == 422

    # A service taken off the site is switched off in the list, not deleted; how it is bought is kept.
    pages = json.loads(json.dumps(PAGES))
    pages[0]["sections"][2]["items"] = pages[0]["sections"][2]["items"][1:]
    url = b(india, f"/product/sites/{site['id']}")
    await founder.patch(url, json={"pages": pages})
    card = (await founder.post(f"{url}/publish")).json()
    await _approve(services, founder, india, card["decision_id"])
    after = {o["key"]: o for o in (await founder.get(b(india, "/product/offers"))).json()["items"]}
    assert after[WHOLESALE]["active"] is False and after[PLAN]["active"] is True
    assert after[TASTING]["buy"] == "book" and after[TASTING]["buy_url"] == "https://cal.example/hillside"
    assert (await founder.post(b(india, "/product/offers/refresh"))).status_code == 200


async def test_the_living_site_needs_a_published_site_and_the_owner_to_switch_it_on(
    services: Services, client: httpx.AsyncClient, founder: Any, india: dict[str, Any]
) -> None:
    site = (await founder.post(b(india, "/product/sites"), json={})).json()
    url = b(india, f"/product/sites/{site['id']}/live")
    state = (await founder.get(url)).json()
    assert state["state"] == "not_published" and state["on"] is False and state["ready"] is False
    assert state["settings"] == {
        "consent": "auto",
        "asks_first": False,
        "consent_say": state["settings"]["consent_say"],
        "retention_days": 90,
        "holdout_percent": 10,
    }
    assert {n["key"] for n in state["nudges"]} == set(reg.BY_KEY) and len(state["always_says"]) == len(reg.SYSTEM_LINES)
    early = await founder.patch(url, json={"on": True})
    assert early.status_code == 422 and "Put your website live first" in early.json()["detail"]
    assert (await founder.post(f"{url}/publish")).status_code == 422
    assert (await client.get(f"/s/{india['slug']}/_live.js")).status_code == 200  # the script is the same for all
    assert (await founder.patch(url, json={"holdout_percent": 80})).status_code == 422
    # The draft preview never carries the living site.
    assert "_live.js" not in (await client.get(f"/s/{india['slug']}?preview=1")).text


def test_sites_can_have_their_own_address_and_default_to_todays() -> None:
    assert Settings(env="test").sites_url == Settings(env="test").base_url
    apart = Settings(env="test", sites_base_url="https://sites.example/")
    assert apart.sites_url == "https://sites.example" and apart.base_url != apart.sites_url


async def test_with_its_own_address_a_site_is_not_served_on_the_cockpits(
    app: Any, services: Services, founder: Any, india: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    site, slug = await living_site(services, founder, india)
    monkeypatch.setattr(services.settings, "sites_base_url", "https://sites.example")
    cockpit = httpx.URL(services.settings.base_url).netloc.decode()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"http://{cockpit}") as on_cockpit:
        moved = await on_cockpit.get(f"/s/{slug}/about?x=1")
        assert moved.status_code == 308 and moved.headers["location"] == f"https://sites.example/s/{slug}/about?x=1"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sites.example") as on_sites:
        page = await on_sites.get(f"/s/{slug}")
        assert page.status_code == 200 and f'<link rel="canonical" href="https://sites.example/s/{slug}">' in page.text
    answer = (await founder.get(b(india, f"/product/sites/{site['id']}"))).json()
    assert answer["live_url"] == f"https://sites.example/s/{slug}"
    assert answer["preview_url"] == f"https://sites.example/s/{slug}?preview=1"
