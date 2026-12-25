"""What the business sells, as one list (`offers`).

The list is filled by code from what the business already wrote: the services on its published website first, then
the products in its brand book. Nothing is invented: a price is kept exactly as it is shown, and an offer that is
no longer on the site is switched off, not deleted (a quote or a count may still point at it). A person can change
how an offer is bought (ask, book or pay) and where; the name and the price stay what the site says.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.modules.product.models import Offer

BUY = ("ask", "book", "pay")
KINDS = ("service", "product", "plan", "other")
_SLUG = re.compile(r"[^a-z0-9]+")


def offer_key(name: str) -> str:
    """A short, stable name for an offer, safe in an address and as an element id. Names that have no Latin letters
    get a short fingerprint instead, so every language works."""
    slug = _SLUG.sub("-", name.strip().lower()).strip("-")[:60].strip("-")
    return slug or "o-" + hashlib.sha256(name.strip().encode()).hexdigest()[:10]


def offers_in(pages: list[Any]) -> list[dict[str, Any]]:
    """Every service on these pages, in order, once each: where it is and what the site says about it."""
    found: dict[str, dict[str, Any]] = {}
    for page in pages or []:
        for si, section in enumerate(page.get("sections") or []):
            if section.get("type") != "services":
                continue
            for ii, item in enumerate(section.get("items") or []):
                name = str(item.get("title") or "").strip()
                if not name:
                    continue
                key = offer_key(name)
                found.setdefault(
                    key,
                    {
                        "key": key,
                        "name": name[:200],
                        "text": str(item.get("text") or "")[:1500],
                        "price": str(item.get("price") or "")[:60],
                        "page": page.get("slug"),
                        "section": si,
                        "item": ii,
                    },
                )
    return list(found.values())


async def sync(session: AsyncSession, business_id: uuid.UUID, pages: list[Any], brand_products: list[Any]) -> int:
    """Bring the list in line with the published site (and the brand book for anything the site doesn't show).
    Returns how many offers are active afterwards."""
    rows = {o.key: o for o in (await session.execute(select(Offer))).scalars()}
    on_site = offers_in(pages)
    seen: set[str] = set()
    for position, item in enumerate(on_site):
        seen.add(item["key"])
        row = rows.get(item["key"])
        if row is None:
            row = Offer(business_id=business_id, key=item["key"], name=item["name"], source="site", kind="service")
            session.add(row)
            rows[row.key] = row
        if row.source == "person":
            continue  # a person switched it off; it stays off until they switch it back on
        row.name, row.description, row.price_text = item["name"], item["text"], item["price"]
        row.source, row.active, row.position = "site", True, position
    for product in brand_products or []:
        if not isinstance(product, dict):
            continue
        name = str(product.get("name") or product.get("title") or "").strip()[:200]
        if not name or offer_key(name) in seen:
            continue
        key = offer_key(name)
        seen.add(key)
        row = rows.get(key)
        if row is None:
            row = Offer(business_id=business_id, key=key, name=name, source="brand", kind="service")
            session.add(row)
            rows[key] = row
        if row.source == "person":
            continue
        row.description = str(product.get("description") or "")[:1500]
        row.price_text = str(product.get("price") or "")[:60]
        row.source, row.active, row.position = "brand", True, len(seen)
    for key, row in rows.items():
        if key not in seen and row.source != "person":
            row.active = False
    await session.flush()
    return sum(1 for r in rows.values() if r.active)


async def edit(
    session: AsyncSession,
    offer_id: uuid.UUID,
    *,
    buy: str | None,
    buy_url: str | None,
    kind: str | None,
    active: bool | None,
) -> Offer:
    row = await session.get(Offer, offer_id, with_for_update=True)
    if row is None:
        raise NotFound("Offer not found")
    if buy is not None:
        if buy not in BUY:
            raise ValidationFailed("How it is bought is one of: ask, book, pay", extra={"field": "buy"})
        row.buy = buy
    if buy_url is not None:
        url = buy_url.strip()
        if url and not url.startswith("https://"):
            raise ValidationFailed("The address must start with https://", extra={"field": "buy_url"})
        row.buy_url = url[:500] or None
    if kind is not None:
        if kind not in KINDS:
            raise ValidationFailed("The kind is one of: service, product, plan, other", extra={"field": "kind"})
        row.kind = kind
    if active is not None:
        row.active = active
        row.source = "site" if active else "person"  # switched off by a person: the next sync leaves it off
    return row


def view(o: Offer) -> dict[str, Any]:
    return {
        "id": str(o.id),
        "key": o.key,
        "name": o.name,
        "kind": o.kind,
        "description": o.description,
        "price_text": o.price_text,
        "price_minor": o.price_minor,
        "currency": o.currency,
        "buy": o.buy,
        "buy_url": o.buy_url,
        "source": o.source,
        "active": o.active,
    }
