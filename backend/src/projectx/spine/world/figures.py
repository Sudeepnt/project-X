"""Numbers from public institutions: how fast prices rise in a country, and what one currency is worth in another.

Both are free and open to everyone: the World Bank's yearly inflation, and the reference rates the European Central
Bank publishes each working day (read through Frankfurter). A figure is always shown with where it comes from and
when it is from; one that is missing or too old isn't used, and that is said.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.time import utcnow
from projectx.spine.jobs.registry import JobContext, job
from projectx.spine.world import sources as src
from projectx.spine.world.collect import _note
from projectx.spine.world.models import WorldFigure

if TYPE_CHECKING:
    from projectx.services import Services

INFLATION_GOOD_FOR_YEARS = 3  # the World Bank publishes a year's figure during the next one
RATE_GOOD_FOR_DAYS = 14
WANTED_DAYS = 10
BANK, ECB = "World Bank", "European Central Bank"


async def want(session: AsyncSession, country: str | None, home: str, currencies: set[str]) -> None:
    now = utcnow()
    keys = [f"inflation:{country.upper()}"] if country and len(country) == 2 else []
    keys += [f"rate:{c.upper()}:{home.upper()}" for c in sorted(currencies) if c and c.upper() != home.upper()]
    for key in keys:
        stmt = insert(WorldFigure).values(key=key, wanted_at=now)
        await session.execute(
            stmt.on_conflict_do_update(index_elements=[WorldFigure.key], set_={"wanted_at": now, "updated_at": now})
        )


async def inflation(session: AsyncSession, country: str | None, today: date) -> WorldFigure | None:
    """How fast prices rise a year in this country (0.05 = 5%), or nothing when there is no recent figure."""
    row = await session.get(WorldFigure, f"inflation:{(country or '').upper()}")
    if row is None or row.value is None or not row.as_of.isdigit():
        return None
    return row if today.year - int(row.as_of) <= INFLATION_GOOD_FOR_YEARS else None


async def rates(session: AsyncSession, home: str, today: date) -> dict[str, WorldFigure]:
    """What one unit of each other currency is worth at home, as long as the rate is recent."""
    out: dict[str, WorldFigure] = {}
    for row in await session.scalars(select(WorldFigure).where(WorldFigure.key.like(f"rate:%:{home.upper()}"))):
        if row.value and row.as_of and (today - date.fromisoformat(row.as_of)).days <= RATE_GOOD_FOR_DAYS:
            out[row.key.split(":")[1]] = row
    return out


async def _get(http: httpx.AsyncClient, url: str, params: dict[str, Any]) -> Any:
    return await src._json(http, url, params)


async def read_inflation(http: httpx.AsyncClient, country: str) -> tuple[float, str] | None:
    """The latest year the World Bank has a figure for."""
    data = await _get(
        http,
        f"https://api.worldbank.org/v2/country/{country.lower()}/indicator/FP.CPI.TOTL.ZG",
        {"format": "json", "per_page": 10},
    )
    rows = data[1] if isinstance(data, list) and len(data) > 1 else None
    for r in sorted(rows or [], key=lambda r: str(r.get("date")), reverse=True):
        if r.get("value") is not None:
            return float(r["value"]) / 100, str(r["date"])[:10]
    return None


async def read_rate(http: httpx.AsyncClient, currency: str, home: str) -> tuple[float, str] | None:
    try:
        data = await _get(http, "https://api.frankfurter.dev/v1/latest", {"base": currency, "symbols": home})
    except src.Missing:  # the bank has no rate for one of the two (the dirham, for one): that is an answer too
        return None
    value = (data.get("rates") or {}).get(home) if isinstance(data, dict) else None
    return (float(value), str(data.get("date") or "")[:10]) if value else None


@job("spine.world.figures", max_attempts=3, timeout_s=600, priority=150)
async def figures_job(ctx: JobContext) -> dict[str, Any] | None:
    return await refresh(ctx.services)


async def refresh(services: Services) -> dict[str, Any]:
    if not services.settings.world_enabled:
        return {"status": "skipped"}
    now = utcnow()
    async with services.db.session() as session:
        wanted = [
            (r.key, r.read_at)
            for r in await session.scalars(
                select(WorldFigure).where(WorldFigure.wanted_at > now - timedelta(days=WANTED_DAYS)).limit(500)
            )
        ]
    read = failed = 0
    for key, read_at in wanted:
        kind, *rest = key.split(":")
        age = timedelta(days=30) if kind == "inflation" else timedelta(hours=20)
        if read_at is not None and now - read_at < age:
            continue
        source = "world_bank" if kind == "inflation" else "exchange_rates"
        try:
            got = await (
                read_inflation(services.http, rest[0]) if kind == "inflation" else read_rate(services.http, *rest)
            )
        except (src.Quiet, httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            failed += 1
            async with services.db.session() as session:
                await _note(session, source, problem=src.why(exc))
            continue
        async with services.db.session() as session:
            row = await session.get(WorldFigure, key, with_for_update=True)
            if row is not None and got is not None:
                row.value, row.as_of = got
                row.source = BANK if kind == "inflation" else ECB
                row.url = (
                    f"https://data.worldbank.org/indicator/FP.CPI.TOTL.ZG?locations={rest[0]}"
                    if kind == "inflation"
                    else "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/"
                )
            if row is not None:
                row.read_at = utcnow()
            await _note(session, source, kept=1 if got else 0)
            read += got is not None
    return {"read": read, "failed": failed}


FIGURE_SOURCES = (
    ("world_bank", "World Bank", "How fast prices rise in each country, once a year"),
    ("exchange_rates", "European Central Bank", "What one currency is worth in another, each working day"),
)
