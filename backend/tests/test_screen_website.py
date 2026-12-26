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
