"""Data region: a business is created only in its own region's deployment (otherwise it is told where to go), its
region is fixed, and its data goes only to model providers that may process it in that region."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import update

from projectx.kernel.errors import ValidationFailed
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine import region
from projectx.spine.gateway.contracts import ChatMessage, ModelRequest, ProviderResponse
from projectx.spine.gateway.gateway import ModelGateway
from projectx.spine.gateway.providers import OfflineProvider
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business


def test_rules_for_regions_and_providers(settings: Settings) -> None:
    s = settings.model_copy(
        update={
            "region": "us",
            "region_urls": {"eu": "https://eu.example"},
            "provider_regions": {"anthropic": ["us"], "openai": ["us", "eu"]},
        }
    )
    assert region.known(s) == {"us", "eu"}
    assert region.check_new(s, None) == "us" and region.check_new(s, "US") == "us"
    with pytest.raises(ValidationFailed, match="Unknown region"):
        region.check_new(s, "mars")
    with pytest.raises(region.WrongRegion) as err:
        region.check_new(s, "eu")
    assert err.value.extra == {"region": "eu", "url": "https://eu.example"}
    assert region.provider_allowed(s, "anthropic", "us") and not region.provider_allowed(s, "anthropic", "eu")
    assert region.provider_allowed(s, "openai", "eu") and region.provider_allowed(s, "unlisted", "eu")
    assert region.provider_allowed(s, "offline", "eu") and region.provider_allowed(s, "anthropic", None)


async def test_a_business_is_created_only_in_its_own_region(services: Services, founder: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(services.settings, "region", "us")
    monkeypatch.setattr(services.settings, "region_urls", {"eu": "https://eu.example"})
    ok = await new_business(founder, name="Here Ltd", data_region="us")
    assert ok["data_region"] == "us"
    default = await new_business(founder, name="Default Ltd")
    assert default["data_region"] == "us"  # not asked: this deployment's own region
    elsewhere = await founder.post("/api/v1/businesses", json={"name": "Euro Ltd", "data_region": "eu"})
    assert elsewhere.status_code == 409 and elsewhere.json()["code"] == "wrong_region"
    assert elsewhere.json()["region"] == "eu" and elsewhere.json()["url"] == "https://eu.example"
    nowhere = await founder.post("/api/v1/businesses", json={"name": "Moon Ltd", "data_region": "moon"})
    assert nowhere.status_code == 422
    listing = (await founder.get("/api/v1/businesses")).json()
    items = listing["items"] if isinstance(listing, dict) else listing
    assert not [b for b in items if b["name"] in ("Euro Ltd", "Moon Ltd")]  # nothing was created


class Seen:
    def __init__(self, name: str) -> None:
        self.name, self.models = name, []

    async def complete(self, *, model: str, req: ModelRequest) -> ProviderResponse:
        self.models.append(model)
        return ProviderResponse(text=f"from {self.name}", model=model, input_tokens=10, output_tokens=5)


async def test_data_goes_only_to_providers_allowed_in_its_region(
    settings: Settings, services: Services, founder: Any
) -> None:
    s = settings.model_copy(
        update={
            "region": "us",
            "region_urls": {"eu": "https://eu.example"},
            "llm_small": "usonly:small",
            "llm_mid": "global:mid",
            "llm_frontier": "global:big",
            "provider_regions": {"usonly": ["us"]},
        }
    )
    us, anywhere = Seen("usonly"), Seen("global")
    gw = ModelGateway(s, services.db, providers={"usonly": us, "global": anywhere, "offline": OfflineProvider()})  # type: ignore[dict-item]
    req = ModelRequest(task="t.region", system="s", messages=[ChatMessage("user", "hi")], cache=False)

    business = await new_business(founder, name="Us Co")
    bid = uuid.UUID(business["id"])
    assert (await gw.run(bid, req)).provider == "usonly"  # a US business may use the US-only provider
    async with services.db.session() as session:  # a business in the EU deployment (set directly for the test)
        await session.execute(update(Business).where(Business.id == bid).values(data_region="eu"))
    gw2 = ModelGateway(s, services.db, providers={"usonly": us, "global": anywhere, "offline": OfflineProvider()})  # type: ignore[dict-item]
    out = await gw2.run(bid, req)
    assert out.provider == "global" and us.models == ["small"]  # the US-only provider never saw the EU business
    only_us = settings.model_copy(
        update={
            "region": "us",
            "llm_small": "usonly:small",
            "llm_mid": "usonly:small",
            "llm_frontier": "usonly:small",
            "provider_regions": {"usonly": ["us"]},
        }
    )
    gw3 = ModelGateway(only_us, services.db, providers={"usonly": us, "offline": OfflineProvider()})  # type: ignore[dict-item]
    assert (await gw3.run(bid, req)).provider == "offline"  # nothing allowed left: the in-region fallback answers
    assert us.models == ["small"]

    view = (await founder.get(f"/api/v1/b/{bid}/region")).json()
    assert view["region"] == "eu" and view["can_change"] is False and "offline" in view["providers"]
