"""Data region (blueprint §15 "AI and data rules": "keep data in its region").

Each deployment runs in one region (``PX_REGION``, with its own database and storage). A business picks its region
when it is created and keeps it: moving a business between regions is a migration with an export, never a setting.
Three rules follow from that:

- A business can only be created in the deployment of its region. Asked for another region, this deployment answers
  with where to go (``PX_REGION_URLS``), and creates nothing.
- A business's data goes to a model provider only where that provider may process it in the business's region. The
  operator lists limits per provider (``PX_PROVIDER_REGIONS='{"anthropic": ["us"]}'``); a provider that is not listed
  has no limit. Where no allowed provider is left, the offline in-region fallback answers; nothing leaves.
- What is true is shown to the founder: ``GET /region`` says the region and which providers may see its data.

Only structured offers cross regions (the village, between members who each chose to deal); a business's ledger,
records and files stay in its region's database.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from projectx.kernel.errors import Conflict, ValidationFailed

if TYPE_CHECKING:
    from projectx.settings import Settings
    from projectx.spine.tenancy.models import Business


class WrongRegion(Conflict):
    code = "wrong_region"


def known(settings: Settings) -> set[str]:
    return {settings.region, *settings.region_urls}


def check_new(settings: Settings, requested: str | None) -> str:
    """The region to store for a new business, or an error that says where to create it instead."""
    region = (requested or settings.region).strip().lower()
    if region not in known(settings):
        raise ValidationFailed(
            f"Unknown region. Choose one of: {', '.join(sorted(known(settings)))}", extra={"field": "data_region"}
        )
    if region != settings.region:
        url = settings.region_urls.get(region)
        raise WrongRegion(
            f"A business in the {region} region is created in that region's deployment, "
            f"not this one ({settings.region}).",
            extra={"region": region, "url": url},
        )
    return region


def of(business: Business | None, settings: Settings) -> str:
    return (business.data_region if business is not None and business.data_region else settings.region).lower()


def provider_allowed(settings: Settings, provider: str, region: str | None) -> bool:
    """Whether this provider may process a business's data in this region. Not listed means no limit; the offline
    fallback and our own models run here, so they are always fine."""
    if region is None or provider in ("offline", "own"):
        return True
    allowed = settings.provider_regions.get(provider)
    return allowed is None or region.lower() in {r.lower() for r in allowed}


def view(business: Business, settings: Settings, providers: list[str]) -> dict[str, Any]:
    region = of(business, settings)
    return {
        "region": region,
        "deployment_region": settings.region,
        "can_change": False,
        "providers": {p: provider_allowed(settings, p, region) for p in sorted(providers)},
        "note": "A business stays in its region. Moving it is a migration: export, create it in the other region, "
        "import.",
    }
