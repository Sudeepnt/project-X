"""What the Website screens lean on: the looks offered before a site exists, and plain answers (never a bare
error) when the AI build or the domain check cannot be carried out."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx

from projectx.modules.product import website as web
from projectx.services import Services
from projectx.spine.gateway.contracts import ModelsExhausted
from projectx.spine.jobs.worker import Worker


def b(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


async def test_the_looks_are_offered_before_there_is_a_website(founder: Any, business: dict[str, Any]) -> None:
    body = (await founder.get(b(business, "/product/sites"))).json()
    assert body["items"] == []
    assert body["themes"] == {key: theme["label"] for key, theme in web.THEMES.items()}
    # Every look offered can be used to make the first site.
    made = await founder.post(b(business, "/product/sites"), json={"theme": list(body["themes"])[-1]})
    assert made.status_code == 201 and made.json()["themes"] == body["themes"]


async def test_an_ai_build_that_fails_says_so_plainly_and_changes_nothing(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    site = (await founder.post(b(business, "/product/sites"), json={})).json()
    url = b(business, f"/product/sites/{site['id']}/advanced")

    async def no_model(business_id: Any, req: Any, **kw: Any) -> Any:
        raise ModelsExhausted("frontier:schema validation failed: 2 errors")

    monkeypatch.setattr(services.gateway, "run", no_model)
    res = await founder.post(url, json={"brief": "Warm, short sentences, prices up front", "confirm_cost_usd": 4})
    assert res.status_code == 502, res.text
    detail = res.json()["detail"]
    assert "Nothing was changed" in detail and "schema" not in detail and "frontier" not in detail
    after = (await founder.get(b(business, f"/product/sites/{site['id']}"))).json()
    assert after["pages"] == site["pages"] and after["way"] == "free" and after["custom_css"] == ""


async def test_a_domain_check_that_cannot_reach_the_lookup_says_try_again(
    founder: Any, business: dict[str, Any]
) -> None:
    site = (await founder.post(b(business, "/product/sites"), json={})).json()
    added = await founder.post(
        b(business, f"/product/sites/{site['id']}/domains"), json={"hostname": "www.pinecrest-cafe.example"}
    )
    assert added.status_code == 201, added.text
    domain = added.json()
    verify = b(business, f"/product/sites/{site['id']}/domains/{domain['id']}/verify")
    txt = next(r for r in domain["dns_records"] if r["type"] == "TXT")

    with respx.mock(assert_all_called=False) as mock:
        mock.get("https://cloudflare-dns.com/dns-query").mock(side_effect=httpx.ConnectError("no route"))
        res = await founder.post(verify)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "pending" and res.json()["last_error"] == web.COULD_NOT_CHECK
    assert res.json()["checked_at"] is not None

    # Once the records are seen the domain connects, and a later failed lookup does not disconnect it.
    with respx.mock(assert_all_called=False) as mock:

        def dns(request: httpx.Request) -> httpx.Response:
            # The proof record is there; no CNAME answer (a root domain that is pointed another way).
            found = [{"data": f'"{txt["value"]}"'}] if request.url.params["type"] == "TXT" else []
            return httpx.Response(200, json={"Answer": found})

        mock.get("https://cloudflare-dns.com/dns-query").mock(side_effect=dns)
        connected = await founder.post(verify)
    assert connected.json()["status"] == "verified" and connected.json()["last_error"] is None, connected.text
    with respx.mock(assert_all_called=False) as mock:
        mock.get("https://cloudflare-dns.com/dns-query").mock(side_effect=httpx.ConnectTimeout("slow"))
        still = await founder.post(verify)
    assert still.status_code == 200 and still.json()["status"] == "verified"
    assert still.json()["last_error"] == web.COULD_NOT_CHECK


async def test_the_free_site_claims_nothing_nobody_said(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    """The first draft is written without a model from what the business told us: no strengths, speeds or promises
    of its own, and never the same sentence twice."""
    drafted = await founder.post(b(business, "/gtm/brand-book/draft"), json={"website": None, "notes": None})
    assert drafted.status_code == 202, drafted.text
    await Worker(services).run_until_idle()
    site = (await founder.post(b(business, "/product/sites"), json={})).json()
    home = next(p for p in site["pages"] if p["slug"] == "home")
    assert [s["type"] for s in home["sections"]] == ["hero", "contact"]
    words = str(site["pages"]).lower()
    for claim in ("within a day", "saves you time", "clearest way", "fast", "honest"):
        assert claim not in words, claim
    hero = home["sections"][0]
    assert hero["title"] and not hero["text"].startswith(hero["title"])


async def test_a_page_that_does_not_exist_is_said_on_the_site_itself(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    site = (await founder.post(b(business, "/product/sites"), json={})).json()
    out = await founder.post(b(business, f"/product/sites/{site['id']}/publish"))
    assert (
        await founder.post(b(business, f"/decisions/{out.json()['decision_id']}/approve"), json={})
    ).status_code == 200
    await Worker(services).run_until_idle()
    gone = await founder.get(f"/s/{business['slug']}/no-such-page")
    assert gone.status_code == 404 and gone.headers["content-type"].startswith("text/html")
    assert "This page is not here" in gone.text and "problems/" not in gone.text
    assert f'href="/s/{business["slug"]}/contact"' in gone.text and gone.headers["cache-control"] == "no-store"
    assert "ld+json" not in gone.text and "canonical" not in gone.text


async def test_the_owner_says_what_they_do_and_sell_and_the_site_shows_it(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    about = "We help runners get back on their feet. Clinic and home visits."
    made = await founder.post(
        b(business, "/product/sites"),
        json={"about": about, "sells": [{"title": "Sports massage", "text": "45 minutes", "price": "$60"}]},
    )
    assert made.status_code == 201, made.text
    home = made.json()["pages"][0]["sections"]
    assert [s["type"] for s in home] == ["hero", "services", "contact"]
    assert home[0]["title"] == "We help runners get back on their feet."
    assert home[0]["text"] == "Clinic and home visits."
    assert home[1]["items"][0]["price"] == "$60"

    # One more, on the draft: it is in the list of what they sell only once it is live.
    more = await founder.post(b(business, "/product/offers"), json={"name": "Running check", "price": "from $90"})
    assert more.status_code == 201, more.text
    again = await founder.post(b(business, "/product/offers"), json={"name": "running check"})
    assert again.status_code == 409
    assert (await founder.get(b(business, "/product/offers"))).json()["items"] == []
    out = await founder.post(b(business, f"/product/sites/{made.json()['id']}/publish"))
    await founder.post(b(business, f"/decisions/{out.json()['decision_id']}/approve"), json={})
    await Worker(services).run_until_idle()
    sold = (await founder.get(b(business, "/product/offers"))).json()["items"]
    assert [(o["name"], o["price_text"]) for o in sold] == [("Sports massage", "$60"), ("Running check", "from $90")]


async def test_what_they_sell_needs_a_website_first(founder: Any, business: dict[str, Any]) -> None:
    res = await founder.post(b(business, "/product/offers"), json={"name": "Running check"})
    assert res.status_code == 422 and "website first" in res.json()["detail"]
