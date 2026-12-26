"""Three ways to get anything done (free by default, nothing paid without a yes), logos, and websites with
custom domains."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select

from projectx.kernel import keys
from projectx.modules.gtm.growth.public import _form_token
from projectx.modules.product import website as web
from projectx.modules.product.models import Site
from projectx.services import Services
from projectx.spine import ways
from projectx.spine.gateway.contracts import ModelResult
from projectx.spine.jobs.worker import Worker
from projectx.spine.safe_design import UnsafeDesign, clean_css, clean_svg
from projectx.spine.twin.models import Contact
from tests.conftest import new_business


def b(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


def _route_exists(app: Any, method: str, path: str) -> bool:
    for template, ops in app.openapi()["paths"].items():
        if re.match("^" + re.sub(r"\{[^}]+\}", "[^/]+", template) + "$", path) and method.lower() in ops:
            return True
    return False


# ---------------------------------------------------------------- ways


async def test_every_job_has_a_free_default_and_paid_is_only_suggested_when_asked(
    app: Any, founder: Any, business: dict[str, Any]
) -> None:
    body = (await founder.get(b(business, "/ways"))).json()
    assert body["money_style"] == "save" and len(body["items"]) >= 12
    for job in body["items"]:
        assert job["default"] == "free" and job["options"][0]["way"] == "free", job["key"]
        assert job["suggested"] == "free", job["key"]  # save: never suggest paid
        for option in job["options"]:  # every way points at a real endpoint
            method, path = option["start"].split(" ")[:2]
            path = path.replace("{id}", str(uuid.uuid4()))
            assert _route_exists(app, method, b(business, path)), (job["key"], option["start"])
    assert (await founder.put(b(business, "/money-style"), json={"style": "balanced"})).status_code == 200
    balanced = {j["key"]: j["suggested"] for j in (await founder.get(b(business, "/ways"))).json()["items"]}
    assert balanced["website"] == "advanced" and balanced["bookkeeping"] == "free"
    await founder.put(b(business, "/money-style"), json={"style": "best"})
    best = (await founder.get(b(business, "/ways/website"))).json()
    assert best["suggested"] == "advanced" and best["default"] == "free"
    assert not [o for o in best["options"] if o["way"] == "human" and o["suggested"]]  # humans only on ask
    with pytest.raises(Exception, match="Confirm that amount"):
        ways.require_confirmed("advanced", 1.0, (1.0, 4.0))
    ways.require_confirmed("free", None, None)


# ---------------------------------------------------------------- logos and safe drawings


async def test_free_logos_and_drawings_are_cleaned(founder: Any, business: dict[str, Any]) -> None:
    items = (await founder.get(b(business, "/gtm/logos"))).json()["items"]
    assert {i["style"] for i in items} == {"monogram", "badge", "wordmark", "stacked"}
    assert all(i["svg"].startswith("<svg") and i["way"] == "free" for i in items)
    from projectx.modules.gtm.brand.logos import free_logos

    hostile = free_logos("<script>alert(1)</script> Co")[1]["svg"]
    assert "<script" not in hostile
    dirty = (
        '<svg xmlns="http://www.w3.org/2000/svg" onload="steal()"><script>x()</script>'
        '<image href="https://evil.example/t.png"/><rect fill="url(https://evil.example/x)" width="5"/>'
        '<circle r="4" fill="url(#g)"/></svg>'
    )
    clean = clean_svg(dirty)
    assert "onload" not in clean and "script" not in clean and "evil" not in clean and "image" not in clean
    assert "url(#g)" in clean  # same-document references stay
    with pytest.raises(UnsafeDesign):
        clean_svg("<div>not a drawing</div>")
    with pytest.raises(UnsafeDesign):
        clean_css("body{background:url(https://evil.example/x)}")
    assert clean_css(".hero{letter-spacing:-.03em}") == ".hero{letter-spacing:-.03em}"
    no = await founder.post(b(business, "/gtm/logos/advanced"), json={"brief": "a fox, minimal"})
    assert no.status_code == 422 and no.json()["code"] == "confirm_cost"


# ---------------------------------------------------------------- websites


async def _publish(services: Services, founder: Any, business: dict[str, Any], site_id: str) -> None:
    card = (await founder.post(b(business, f"/product/sites/{site_id}/publish"))).json()
    assert card["status"] == "waiting_for_approval", card
    assert (await founder.post(b(business, f"/decisions/{card['decision_id']}/approve"), json={})).status_code == 200
    await Worker(services).run_until_idle()


async def test_the_free_website_from_draft_to_live_through_approval(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    res = await founder.post(b(business, "/product/sites"), json={"theme": "warm"})
    assert res.status_code == 201, res.text
    site = res.json()
    assert [p["slug"] for p in site["pages"]] == ["home", "about", "contact"] and site["way"] == "free"
    assert site["settings"]["logo"].startswith("<svg")
    slug = (await founder.get(f"/api/v1/b/{business['id']}")).json().get("slug") or business["slug"]
    assert (await client.get(f"/s/{slug}")).status_code == 404  # nothing is public before approval
    preview = await client.get(f"/s/{slug}?preview=1")
    assert preview.status_code == 200 and preview.headers["x-robots-tag"] == "noindex"

    bad = await founder.patch(
        b(business, f"/product/sites/{site['id']}"),
        json={"pages": [{"slug": "about", "title": "About", "sections": []}]},
    )
    assert bad.status_code == 422 and "home page" in bad.text
    pages = site["pages"]
    pages[0]["sections"][0]["title"] = "Bookkeeping that closes by the 3rd <b>"
    await founder.patch(b(business, f"/product/sites/{site['id']}"), json={"pages": pages, "theme": "editorial"})
    await _publish(services, founder, business, site["id"])
    live = await client.get(f"/s/{slug}")
    assert live.status_code == 200 and "Bookkeeping that closes by the 3rd &lt;b&gt;" in live.text  # escaped
    assert (await client.get(f"/s/{slug}/about")).status_code == 200

    pages[0]["sections"][0]["title"] = "A later draft"
    await founder.patch(b(business, f"/product/sites/{site['id']}"), json={"pages": pages})
    assert "A later draft" not in (await client.get(f"/s/{slug}")).text  # visitors see what was approved

    # The contact form makes the visitor a lead; bots (honeypot, no token, too fast) are thanked and ignored.
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        site_row = await s.get(Site, uuid.UUID(site["id"]))
        assert site_row is not None
    ts = int(time.time()) - 30
    token = _form_token(keys.signing(services.settings, "form"), site_row.id, ts)
    form = {"name": "Asha", "email": "asha@example.com", "message": "Can you do my books?", "ts": str(ts), "tk": token}
    sent = await client.post(f"/s/{slug}/contact", data=form)
    assert sent.status_code == 200 and "Thank you" in sent.text
    await client.post(f"/s/{slug}/contact", data={**form, "email": "bot@example.com", "website": "spam"})
    await client.post(f"/s/{slug}/contact", data={**form, "email": "bot2@example.com", "tk": "forged"})
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        emails = set((await s.execute(select(Contact.email).where(Contact.source == "website"))).scalars())
    assert emails == {"asha@example.com"}


async def test_the_advanced_way_needs_a_yes_and_its_output_is_checked(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    site = (await founder.post(b(business, "/product/sites"), json={})).json()
    url = b(business, f"/product/sites/{site['id']}/advanced")
    assert (await founder.post(url, json={"brief": "Make it feel premium"})).json()["code"] == "confirm_cost"
    reply = {
        "css": ".hero{background:url(https://tracker.example/p.gif)}",
        "pages": [
            {"slug": "home", "title": "Home", "sections": [{"type": "hero", "title": "Premium books", "text": "t"}]}
        ],
    }

    async def model(business_id: Any, req: Any, **kw: Any) -> ModelResult:
        assert req.hard is True  # the strongest model, only for this
        parsed = web.AdvancedSite.model_validate(reply)
        return ModelResult("", parsed, "anthropic", "claude-opus-5-5", "frontier", 0, False, 0, [])

    monkeypatch.setattr(services.gateway, "run", model)
    refused = await founder.post(url, json={"brief": "Make it feel premium", "confirm_cost_usd": 4})
    assert refused.status_code == 422 and "refused" in refused.text
    reply["css"] = ".s-hero h1{letter-spacing:-.04em}"
    built = await founder.post(url, json={"brief": "Make it feel premium", "confirm_cost_usd": 4})
    assert built.status_code == 200, built.text
    assert built.json()["way"] == "advanced" and built.json()["pages"][0]["sections"][0]["title"] == "Premium books"
    assert built.json()["status"] == "draft"  # still a draft: it goes live only through approval


async def test_the_agency_way_goes_to_the_desk(founder: Any, business: dict[str, Any]) -> None:
    site = (await founder.post(b(business, "/product/sites"), json={})).json()
    res = await founder.post(
        b(business, f"/product/sites/{site['id']}/agency"),
        json={"brief": "A five-page site with a booking form", "budget": "$800"},
    )
    assert res.status_code == 200, res.text
    request = (await founder.get(b(business, f"/desk/requests/{res.json()['desk_request_id']}"))).json()
    assert request["kind"] == "web" and request["tier"] == 3 and "$800" in request["packet"]["facts"]
    assert res.json()["site"]["way"] == "human"


async def test_a_custom_domain_is_verified_by_dns_before_it_serves(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    site = (await founder.post(b(business, "/product/sites"), json={})).json()
    await _publish(services, founder, business, site["id"])
    host = f"www.acme-{uuid.uuid4().hex[:6]}.com"
    added = await founder.post(
        b(business, f"/product/sites/{site['id']}/domains"), json={"hostname": f"https://{host}/"}
    )
    assert added.status_code == 201, added.text
    domain = added.json()
    assert domain["hostname"] == host and domain["status"] == "pending"
    txt = next(r for r in domain["dns_records"] if r["type"] == "TXT")
    assert txt["name"] == f"_projectx-verify.{host}"
    other = await new_business(founder)
    other_site = (await founder.post(b(other, "/product/sites"), json={})).json()
    taken = await founder.post(b(other, f"/product/sites/{other_site['id']}/domains"), json={"hostname": host})
    assert taken.status_code == 409  # one domain, one owner
    assert (await client.get(f"/api/v1/public/sites/tls-allowed?domain={host}")).status_code == 404  # not yet
    assert "s-hero" not in (await client.get("/", headers={"host": host})).text  # unverified: no site

    target = services.settings.sites_cname_target
    with respx.mock(assert_all_called=False) as mock:

        def dns(request: httpx.Request) -> httpx.Response:
            kind = request.url.params["type"]
            data = f'"{txt["value"]}"' if kind == "TXT" else f"{target}."
            return httpx.Response(200, json={"Answer": [{"data": data}]})

        mock.get("https://cloudflare-dns.com/dns-query").mock(side_effect=dns)
        verified = await founder.post(b(business, f"/product/sites/{site['id']}/domains/{domain['id']}/verify"))
    assert verified.json()["status"] == "verified" and verified.json()["primary"] is True, verified.text
    assert (await client.get(f"/api/v1/public/sites/tls-allowed?domain={host}")).status_code == 200
    from projectx.modules.product.website_api import CustomDomainMiddleware

    for m in client._transport.app.user_middleware:  # type: ignore[attr-defined]
        assert m  # middleware is installed on the app
    served = await client.get("/about", headers={"host": host})
    assert served.status_code == 200 and "About" in served.text
    assert 'href="/contact"' in served.text  # links stay on the customer's own domain
    assert CustomDomainMiddleware.TTL > 0


async def test_bad_domains_are_refused(founder: Any, business: dict[str, Any]) -> None:
    site = (await founder.post(b(business, "/product/sites"), json={})).json()
    for bad in ("localhost", "not a domain", "-bad.com", "a.b"):
        res = await founder.post(b(business, f"/product/sites/{site['id']}/domains"), json={"hostname": bad})
        assert res.status_code == 422, bad


def test_every_human_way_is_a_kind_the_desk_offers() -> None:
    from projectx.spine.desk.models import KINDS
    from projectx.spine.ways import JOBS

    for job in JOBS.values():
        human = job.option("human")
        if human is not None and "(kind " in human.start:
            assert human.start.split("(kind ")[1].rstrip(")") in KINDS, job.key
