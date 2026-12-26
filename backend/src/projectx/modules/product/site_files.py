"""What machines read on a client's website, and the basic accessibility checks.

Search engines, AI assistants and answer engines read a site as well as people do. Each site serves, from its own
address: `robots.txt` (who may read: everyone), `sitemap.xml` (every published page), `llms.txt` (the business and
what it sells, in plain text) and, inside every page, structured data (JSON-LD) for the business and its offers.
All of it is worked out from the published copy only, so a machine never sees a draft.
"""

from __future__ import annotations

import json
from typing import Any
from xml.sax.saxutils import escape

from projectx.modules.product.offers import offers_in


def page_url(base: str, slug: str) -> str:
    return base if slug == "home" else f"{base}/{slug}"


def robots(base: str) -> str:
    return (
        "User-agent: *\nAllow: /\n\n"
        "# Search engines and AI assistants are welcome to read this site.\n"
        "User-agent: GPTBot\nAllow: /\nUser-agent: ClaudeBot\nAllow: /\nUser-agent: PerplexityBot\nAllow: /\n"
        "User-agent: Google-Extended\nAllow: /\n\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )


def sitemap(base: str, pages: list[Any], published_at: str | None) -> str:
    stamp = f"<lastmod>{escape(published_at[:10])}</lastmod>" if published_at else ""
    urls = "".join(
        f"<url><loc>{escape(page_url(base, str(p.get('slug'))))}</loc>{stamp}</url>" for p in pages if p.get("slug")
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    )


def llms_txt(base: str, name: str, description: str, pages: list[Any], settings: dict[str, Any]) -> str:
    lines = [f"# {name}", ""]
    if description.strip():
        lines += [f"> {' '.join(description.split())[:500]}", ""]
    offers = offers_in(pages)
    if offers:
        lines.append("## What we offer")
        for o in offers:
            detail = " ".join(o["text"].split())[:300]
            price = f" Price: {o['price']}." if o["price"] else ""
            lines.append(f"- {o['name']}" + (f": {detail}" if detail else "") + price)
        lines.append("")
    lines.append("## Pages")
    for p in pages:
        lines.append(f"- [{p.get('title')}]({page_url(base, str(p.get('slug')))})")
    contact = next((p for p in pages if p.get("slug") == "contact"), None)
    lines += ["", "## Contact"]
    if contact is not None:
        lines.append(f"- Write to us: {page_url(base, 'contact')}")
    for key, label in (("email", "Email"), ("phone", "Phone"), ("address", "Address")):
        if settings.get(key):
            lines.append(f"- {label}: {' '.join(str(settings[key]).split())[:300]}")
    return "\n".join(lines) + "\n"


def json_ld(base: str, name: str, description: str, pages: list[Any], settings: dict[str, Any]) -> str:
    """Structured data for the business and its offers, safe to print inside a page."""
    data: dict[str, Any] = {"@context": "https://schema.org", "@type": "Organization", "name": name, "url": base}
    if description.strip():
        data["description"] = " ".join(description.split())[:500]
    for ours, theirs in (("address", "address"), ("email", "email"), ("phone", "telephone")):
        if settings.get(ours):
            data[theirs] = " ".join(str(settings[ours]).split())[:300]
    offers = offers_in(pages)
    if offers:
        data["makesOffer"] = [
            {
                "@type": "Offer",
                "name": o["name"],
                "url": page_url(base, str(o["page"])),
                "itemOffered": {
                    "@type": "Service",
                    "name": o["name"],
                    **({"description": " ".join(o["text"].split())[:500]} if o["text"] else {}),
                },
                **(
                    {"priceSpecification": {"@type": "PriceSpecification", "description": o["price"]}}
                    if o["price"]
                    else {}
                ),
            }
            for o in offers
        ]
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


# ---------------------------------------------------------------- accessibility basics


def _rgb(colour: str) -> tuple[float, float, float] | None:
    value = colour.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    if len(value) != 6:
        return None
    try:
        return int(value[0:2], 16) / 255, int(value[2:4], 16) / 255, int(value[4:6], 16) / 255
    except ValueError:
        return None


def _luminance(colour: str) -> float | None:
    rgb = _rgb(colour)
    if rgb is None:
        return None
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float | None:
    """The contrast between two colours, from 1 (the same) to 21 (black on white). None when one can't be read."""
    la, lb = _luminance(a), _luminance(b)
    if la is None or lb is None:
        return None
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def on_colour(background: str) -> str:
    """Black or white, whichever reads better on this colour (used for the words on a button)."""
    return "#ffffff" if (contrast(background, "#ffffff") or 21) >= (contrast(background, "#111111") or 1) else "#111111"


def accessibility(pages: list[Any], accent: str, background: str) -> list[dict[str, str]]:
    """The basics a published site should pass. Each finding is a plain sentence the publish card shows as a
    warning; none of them stops a publish."""
    out: list[dict[str, str]] = []
    ratio = contrast(accent, background)
    if ratio is not None and ratio < 4.5:
        out.append(
            {
                "check": "link_contrast",
                "say": "Links in your main colour are hard to read on this background. "
                "A stronger colour would help people with weak eyesight.",
            }
        )
    slugs = {str(p.get("slug")) for p in pages}
    wants_contact = any(
        s.get("type") == "hero" and s.get("button") for p in pages for s in p.get("sections") or []
    ) or any(s.get("type") == "contact" for p in pages for s in p.get("sections") or [])
    if wants_contact and "contact" not in slugs:
        out.append(
            {
                "check": "contact_page",
                "say": "Your buttons and the contact form lead to a page with the address ending “contact”, "
                "and the site has no such page.",
            }
        )
    for page in pages:
        for section in page.get("sections") or []:
            if section.get("type") in ("features", "services", "proof", "faq") and not section.get("title"):
                out.append(
                    {
                        "check": "section_heading",
                        "say": f"A section on the page “{page.get('title')}” has no heading, so people using a "
                        "screen reader can't jump to it.",
                    }
                )
                break
    return out
