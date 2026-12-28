"""What this business sells, as kinds of work, read from its own records and nowhere else.

The names of what it sells (its website's offers, its price list, its brand book) and what its deals and their offers
say are matched against the word lists in `spine/world/work.py`. The result is a short list of keys such as
"bookkeeping": enough to know which news matters here, and to tell which deals are that work. No words of the
business leave this file.
"""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.strategy.models import Watch
from projectx.spine.tenancy.models import Business
from projectx.spine.world import work

FROM_DEALS = 3  # this many deals about a kind of work, and the business sells it whatever its website says
MAX_KINDS = 12


@dataclass(frozen=True)
class Line:
    """One thing on offer."""

    name: str
    price_minor: int | None = None  # in the business's own currency
    price_text: str = ""
    on_list: bool = False  # on the price list: its price can be changed with a yes


@dataclass
class Sells:
    lines: dict[str, list[Line]] = field(default_factory=dict)  # kind of work -> what is offered of it
    deals: dict[uuid.UUID, tuple[str, ...]] = field(default_factory=dict)  # deal -> kinds of work
    kinds: list[str] = field(default_factory=list)  # most sold first
    everything: list[Line] = field(default_factory=list)
    unnamed: set[uuid.UUID] = field(default_factory=set)  # deals that don't say what was sold


async def _lines(session: AsyncSession, business: Business) -> list[tuple[Line, str]]:
    """Everything on offer, once per name, with the words that describe it."""
    from projectx.modules.gtm.models.brand import BrandBook
    from projectx.modules.product.models import Offer

    out: dict[str, tuple[Line, str]] = {}
    book = ((business.settings or {}).get("sales") or {}).get("price_book") or {}
    for name, minor in book.items():
        out[str(name).strip().lower()] = (Line(str(name)[:300], int(minor), "", True), str(name))
    for o in await session.scalars(select(Offer).where(Offer.active).order_by(Offer.position).limit(200)):
        key = o.name.strip().lower()
        price = o.price_minor if o.currency == business.currency else None
        if key in out:
            line, words = out[key]
            out[key] = (line, f"{words} {o.description}")
        else:
            out[key] = (Line(o.name, price, o.price_text), f"{o.name}. {o.description}")
    brand = await session.scalar(
        select(BrandBook).where(BrandBook.status == "approved").order_by(BrandBook.version.desc()).limit(1)
    )
    products = (brand.offer or {}).get("products") if brand is not None else None
    for p in products or []:
        name = str((p.get("name") or p.get("title") or "") if isinstance(p, dict) else p).strip()
        if name and name.lower() not in out:
            more = str(p.get("description") or "") if isinstance(p, dict) else ""
            out[name.lower()] = (Line(name[:300], None, str(p.get("price") or "")[:60] if isinstance(p, dict) else ""),
                                 f"{name}. {more}")  # fmt: skip
    return list(out.values())


def _kinds(name: str, words: str) -> list[str]:
    """The name decides; the description is only asked when the name says nothing."""
    return work.kinds_in(name)[:2] or work.kinds_in(words)[:1]


async def read(session: AsyncSession, business: Business) -> Sells:
    from projectx.modules.finance.models import Invoice
    from projectx.modules.finance.selling import Quote
    from projectx.spine.twin.models import Deal

    s = Sells()
    for line, words in await _lines(session, business):
        s.everything.append(line)
        for k in _kinds(line.name, words):
            s.lines.setdefault(k, []).append(line)
    said: dict[uuid.UUID, str] = {}
    for deal_id, title in (await session.execute(select(Deal.id, Deal.title))).all():
        said[deal_id] = title or ""
    for model in (Quote, Invoice):
        for deal_id, lines in (
            await session.execute(select(model.deal_id, model.lines).where(model.deal_id.is_not(None)))
        ).all():
            if deal_id in said:
                said[deal_id] += ". " + ". ".join(str(x.get("description") or "")[:200] for x in _dicts(lines))
    counts: Counter[str] = Counter()
    for deal_id, text in said.items():
        found = tuple(work.kinds_in(text)[:2])
        if found:
            s.deals[deal_id] = found
            counts.update(found)
    rows = list(await session.scalars(select(Watch).where(Watch.kind == "work")))
    off = {w.value for w in rows if not w.active}
    kinds = set(s.lines) | {k for k, n in counts.items() if n >= FROM_DEALS}
    kinds |= {w.value for w in rows if w.active and w.origin == "person"}
    kinds = {k for k in kinds - off if work.get(k) is not None}
    s.kinds = sorted(kinds, key=lambda k: (-counts[k], -len(s.lines.get(k, [])), k))[:MAX_KINDS]
    known = {id(x) for lines in s.lines.values() for x in lines}
    others = [x.name.strip().lower() for x in s.everything if id(x) not in known]
    # Everything on offer is one kind of work: a deal that says nothing is that work too. Otherwise it stays unnamed.
    only = s.kinds[0] if len(s.kinds) == 1 and s.everything and not others else None
    for deal_id, text in said.items():
        if deal_id in s.deals or any(name in text.lower() for name in others):
            continue
        if only:
            s.deals[deal_id] = (only,)
        else:
            s.unnamed.add(deal_id)
    return s


def _dicts(lines: Any) -> list[dict[str, Any]]:
    return [x for x in lines or [] if isinstance(x, dict)][:40]
