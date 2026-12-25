"""What the founder reads about a living website: counts, never people, until a visitor becomes a contact.

Everything here is read from `SiteCount` (numbers per day: no visitor can be found from them) and, for one
contact, from the visitor rows that joined that contact when they sent their details.
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import utcnow
from projectx.modules.product.live import closely
from projectx.modules.product.live_nudges import BY_KEY
from projectx.modules.product.models import Site, SiteCount, SiteVisitor
from projectx.modules.product.offers import offers_in


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


async def numbers(session: AsyncSession, site: Site, days: int, today: date) -> dict[str, Any]:
    days = max(1, min(days, 400))
    since = today - timedelta(days=days - 1)
    rows = (
        await session.execute(
            select(SiteCount.day, SiteCount.kind, SiteCount.key, SiteCount.n).where(
                SiteCount.site_id == site.id, SiteCount.day >= since
            )
        )
    ).all()
    total: Counter[str] = Counter()
    keyed: dict[str, Counter[str]] = {}
    by_day: dict[date, Counter[str]] = {}
    for day, kind, key, n in rows:
        if key:
            keyed.setdefault(kind, Counter())[key] += n
        else:
            total[kind] += n
            by_day.setdefault(day, Counter())[kind] += n
    published = site.published or {}
    pages = {str(p.get("slug")): str(p.get("title") or p.get("slug")) for p in published.get("pages") or []}
    offers = {o["key"]: o["name"] for o in offers_in(list(published.get("pages") or []))}

    def line(key: str) -> dict[str, Any]:
        nudge_key, _, variant = key.partition(":")
        nudge = BY_KEY.get(nudge_key)
        shown = keyed.get("shown", Counter())[key]
        after = keyed.get("enquiry_after", Counter())[key]
        return {
            "key": nudge_key,
            "variant": variant,
            "title": nudge.title if nudge else nudge_key.replace("_", " ").capitalize(),
            "shown": shown,
            "clicks": keyed.get("click", Counter())[key],
            "hidden": keyed.get("hide", Counter())[key],
            "enquiries_after_seeing": after,
            "enquiries_after_click": keyed.get("enquiry_click", Counter())[key],
            # After someone wrote there is nothing left to compare: the thank-you line has no rate.
            "rate": None if nudge is not None and nudge.who == "enquired" else _rate(after, shown),
        }

    living_visitors = total["visitors"] - total["plain_visitors"]
    living_enquiries = total["enquiries_remembered"] - total["plain_enquiries"]
    enough = living_visitors >= 100 and total["plain_visitors"] >= 100
    remembered = await session.scalar(
        select(func.count()).select_from(SiteVisitor).where(SiteVisitor.site_id == site.id)
    )
    known = await session.scalar(
        select(func.count())
        .select_from(SiteVisitor)
        .where(SiteVisitor.site_id == site.id, SiteVisitor.contact_id.is_not(None))
    )
    return {
        "v": 1,
        "days": days,
        "since": since.isoformat(),
        "until": today.isoformat(),
        "totals": {
            "views": total["views"],
            "visitors": total["visitors"],
            "visits": total["visits"],
            "returning": total["returning"],
            "enquiries": total["enquiries"],
            "enquiries_from_remembered": total["enquiries_remembered"],
            "enquiries_from_returning": total["enquiries_returning"],
        },
        "by_day": [
            {
                "day": (since + timedelta(days=i)).isoformat(),
                **{
                    k: by_day.get(since + timedelta(days=i), Counter())[k]
                    for k in ("views", "visitors", "returning", "enquiries")
                },
            }
            for i in range(days)
        ],
        "pages": [
            {"slug": slug, "title": pages.get(slug, slug), "views": n}
            for slug, n in keyed.get("page", Counter()).most_common(20)
        ],
        "interests": [
            {
                "offer": key,
                "name": offers.get(key, key.replace("-", " ").capitalize()),
                "visitors": n,
                "enquiries": keyed.get("enquiry_interest", Counter())[key],
                "asked_about": keyed.get("enquiry_about", Counter())[key],
            }
            for key, n in keyed.get("interest", Counter()).most_common(20)
        ],
        "lines": sorted(
            (line(key) for key in keyed.get("shown", Counter())), key=lambda r: (-r["shown"], r["key"], r["variant"])
        ),
        "compare": {
            "living": {
                "visitors": living_visitors,
                "enquiries": living_enquiries,
                "rate": _rate(living_enquiries, living_visitors),
            },
            "plain": {
                "visitors": total["plain_visitors"],
                "enquiries": total["plain_enquiries"],
                "rate": _rate(total["plain_enquiries"], total["plain_visitors"]),
            },
            "enough": enough,
            "say": "Enough visits to compare."
            if enough
            else "Too early to say: each side needs at least 100 remembered visitors.",
        },
        "consent": {
            "asked": total["asked"],
            "yes": total["yes"],
            "no": total["no"],
            "forgot": total["forgot"],
        },
        "remembered_now": int(remembered or 0),
        "known_now": int(known or 0),
    }


def looked_at(visitors: list[SiteVisitor], site: Site) -> dict[str, Any]:
    """What one contact looked at, across every browser of theirs the site remembers."""
    published = site.published or {}
    pages = {str(p.get("slug")): str(p.get("title") or p.get("slug")) for p in published.get("pages") or []}
    offers = {o["key"]: o["name"] for o in offers_in(list(published.get("pages") or []))}
    page_views: Counter[str] = Counter()
    interest: dict[str, dict[str, Any]] = {}
    lines: set[str] = set()
    source: dict[str, Any] = {}
    for v in visitors:
        memory = v.memory or {}
        for slug, n in (memory.get("pages") or {}).items():
            page_views[slug] += int(n)
        close = set(closely(memory, offers))
        for key, entry in (memory.get("offers") or {}).items():
            kept = interest.setdefault(key, {"score": 0, "last_at": "", "closely": False})
            kept["score"] += int(entry.get("n", 0))
            kept["last_at"] = max(kept["last_at"], str(entry.get("at", "")))
            kept["closely"] = kept["closely"] or key in close
        lines |= {k for k, r in (memory.get("shown") or {}).items() if isinstance(r, dict) and r.get("n")}
        source = source or {k: v for k, v in (memory.get("source") or {}).items() if k != "pxc"}
    return {
        "browsers": len(visitors),
        "visits": sum(v.visits for v in visitors),
        "views": sum(v.views for v in visitors),
        "first_seen_at": min((v.first_seen_at for v in visitors), default=None),
        "last_seen_at": max((v.last_seen_at for v in visitors), default=None),
        "enquired_at": min((v.enquired_at for v in visitors if v.enquired_at), default=None),
        "pages": [{"slug": s, "title": pages.get(s, s), "views": n} for s, n in page_views.most_common()],
        "offers": [
            {"offer": k, "name": offers.get(k, k.replace("-", " ").capitalize()), **v}
            for k, v in sorted(interest.items(), key=lambda kv: -kv[1]["score"])
        ],
        "lines_seen": [
            {"key": k, "title": BY_KEY[k].title} for k in sorted(lines) if k in BY_KEY and BY_KEY[k].has_words
        ],
        "came_from": source or None,
    }


async def cockpit_numbers(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    since = utcnow().date() - timedelta(days=7)
    rows = (
        await session.execute(
            select(SiteCount.kind, func.sum(SiteCount.n))
            .where(SiteCount.day >= since, SiteCount.key == "", SiteCount.kind.in_(("visitors", "enquiries")))
            .group_by(SiteCount.kind)
        )
    ).all()
    found = {kind: int(n or 0) for kind, n in rows}
    return {"site_visitors_7d": found.get("visitors", 0), "site_enquiries_7d": found.get("enquiries", 0)}
