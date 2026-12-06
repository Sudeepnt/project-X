"""The overnight batch queue (blueprint §9 cost rule 6: "run anything not urgent overnight in batches, where providers
charge less").

Model work that can wait is deferred instead of run: ``defer`` stores the request and names the job to run with the
answer. Each business has a quiet window (01:00 to 05:00 its time by default, ``settings.ai.batch_window``). Inside
it, waiting items go out together: to a provider batch where the provider has one (Anthropic Message Batches, half
price), otherwise one by one through the gateway as usual, at a time nothing else is waiting on them. Answers are
stored on the item and the named job is queued with ``batch_item_id``; ``answer`` reads it back. Items that fail are
retried once in the next window, then marked failed and their job still runs (and sees the error), so no flow hangs.
"""

from __future__ import annotations

import importlib
import uuid
from datetime import datetime, time, timedelta
from typing import Any

import structlog
from pydantic import BaseModel
from sqlalchemy import Index, Integer, String, Text, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import utcnow, zone
from projectx.services import Services
from projectx.spine.gateway.contracts import ChatMessage, GatewayError, ModelRequest, ProviderError, ProviderResponse
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import get_job, periodic
from projectx.spine.tenancy.models import Business

log = structlog.get_logger("batch")
DEFAULT_WINDOW = (1, 5)
MAX_PER_BATCH = 1000


class BatchItem(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "model_batch_items"
    __table_args__ = (Index("ix_model_batch_items_due", "business_id", "status", "run_after"),)

    task: Mapped[str] = mapped_column(String(100))
    request: Mapped[dict[str, Any]] = mapped_column(default=dict)
    then_job: Mapped[str] = mapped_column(String(100))
    then_payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(10), default="queued")  # queued | submitted | done | failed
    run_after: Mapped[datetime]
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    provider: Mapped[str | None] = mapped_column(String(30))
    model: Mapped[str | None] = mapped_column(String(100))
    provider_batch_id: Mapped[str | None] = mapped_column(String(100))
    text: Mapped[str | None] = mapped_column(Text)
    parsed: Mapped[dict[str, Any] | None]
    error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None]


def _schema_path(schema: type[BaseModel] | None) -> str | None:
    return f"{schema.__module__}:{schema.__qualname__}" if schema is not None else None


def _schema(path: str | None) -> type[BaseModel] | None:
    if not path:
        return None
    module, _, name = path.partition(":")
    obj: Any = importlib.import_module(module)
    for part in name.split("."):
        obj = getattr(obj, part)
    return obj  # type: ignore[no-any-return]


def to_request(data: dict[str, Any]) -> ModelRequest:
    return ModelRequest(
        task=data["task"],
        system=data["system"],
        messages=[ChatMessage(role, content) for role, content in data["messages"]],
        max_tokens=int(data.get("max_tokens", 4000)),
        output_schema=_schema(data.get("schema")),
        effort=data.get("effort", "low"),
        rung=data.get("rung", "small"),
        max_rung=data.get("max_rung", "frontier"),
        cache=False,
        hard=bool(data.get("hard")),
        context=data.get("context") or {},
    )


def window(business: Business) -> tuple[int, int]:
    raw = ((business.settings or {}).get("ai") or {}).get("batch_window") or DEFAULT_WINDOW
    start, end = int(raw[0]) % 24, int(raw[1]) % 24
    return start, end


def in_window(business: Business, now: datetime) -> bool:
    start, end = window(business)
    hour = now.astimezone(zone(business.timezone)).hour
    return start <= hour < end if start < end else (hour >= start or hour < end)


def next_window(business: Business, now: datetime) -> datetime:
    if in_window(business, now):
        return now
    tz = zone(business.timezone)
    local = now.astimezone(tz)
    start, _ = window(business)
    day = local.date() if local.hour < start else local.date() + timedelta(days=1)
    return datetime.combine(day, time(start), tz)


async def defer(
    session: AsyncSession,
    business: Business,
    req: ModelRequest,
    *,
    then: str,
    payload: dict[str, Any] | None = None,
) -> BatchItem:
    """Queue model work for the quiet window; ``then`` is the job that gets the answer."""
    if get_job(then) is None:  # fail now rather than at 3am
        raise ValidationFailed(f"No job named {then}")
    if req.verifier is not None:
        raise ValidationFailed("Work that needs a verifier runs now, not in a batch")
    item = BatchItem(
        business_id=business.id,
        task=req.task,
        request={
            "task": req.task,
            "system": req.system,
            "messages": [[m.role, m.content] for m in req.messages],
            "max_tokens": req.max_tokens,
            "schema": _schema_path(req.output_schema),
            "effort": req.effort,
            "rung": req.rung,
            "max_rung": req.max_rung,
            "hard": req.hard,
            "context": req.context,
        },
        then_job=then,
        then_payload=dict(payload or {}),
        run_after=next_window(business, utcnow()),
    )
    session.add(item)
    await session.flush()
    return item


async def answer(session: AsyncSession, item_id: uuid.UUID) -> BatchItem:
    item = await session.get(BatchItem, item_id)
    if item is None:
        raise NotFound("Batch item not found")
    return item


async def _finish(
    session: AsyncSession, item: BatchItem, resp: ProviderResponse | None, error: str | None, *, final: bool
) -> None:
    if resp is not None:
        req = to_request(item.request)
        parsed = None
        if req.output_schema is not None:
            try:
                parsed = req.output_schema.model_validate_json(resp.text).model_dump(mode="json")
            except ValueError as exc:
                resp, error = None, f"schema validation failed: {exc}"[:500]
        if resp is not None:
            item.status, item.text, item.parsed, item.error = "done", resp.text, parsed, None
    if resp is None:
        if not final and item.attempts < 2:
            item.status, item.error, item.provider_batch_id = "queued", error, None
            item.run_after = utcnow() + timedelta(hours=20)  # the next quiet window
            return
        item.status, item.error = "failed", error
    item.finished_at = utcnow()
    await enqueue(
        session,
        item.then_job,
        {**item.then_payload, "batch_item_id": str(item.id)},
        business_id=item.business_id,
        idempotency_key=f"batch:{item.id}",
    )


async def run_business(services: Services, business_id: uuid.UUID, now: datetime) -> dict[str, int]:
    """Send this business's due items, and collect finished provider batches."""
    counts = {"submitted": 0, "ran": 0, "collected": 0}
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return counts
        # collect what providers have finished
        waiting = list(
            (
                await session.execute(select(BatchItem).where(BatchItem.status == "submitted").with_for_update())
            ).scalars()
        )
        by_batch: dict[str, list[BatchItem]] = {}
        for it in waiting:
            by_batch.setdefault(str(it.provider_batch_id), []).append(it)
        for batch_id, items in by_batch.items():
            req0 = to_request(items[0].request)
            rung, name, model, provider = await services.gateway.first_rung(business_id, req0)
            fetch = getattr(provider, "batch_results", None)
            if fetch is None:
                continue
            try:
                results = await fetch(batch_id)
            except ProviderError as exc:
                log.warning("batch.poll_failed", batch_id=batch_id, error=str(exc))
                continue
            if results is None:
                continue
            for it in items:
                got = results.get(str(it.id), "missing")
                resp = got if isinstance(got, ProviderResponse) else None
                err = None if resp is not None else f"batch result: {got}"
                await services.gateway.log_batch(
                    business_id, to_request(it.request), rung=rung, provider=name, model=model, resp=resp, error=err
                )
                await _finish(session, it, resp, err, final=False)
                counts["collected"] += 1
        if not in_window(business, now):
            return counts
        due = list(
            (
                await session.execute(
                    select(BatchItem)
                    .where(BatchItem.status == "queued", BatchItem.run_after <= now)
                    .order_by(BatchItem.created_at)
                    .limit(MAX_PER_BATCH)
                    .with_for_update(skip_locked=True)
                )
            ).scalars()
        )
        groups: dict[tuple[str, str], list[tuple[BatchItem, ModelRequest, Any]]] = {}
        for it in due:
            req = to_request(it.request)
            rung, name, model, provider = await services.gateway.first_rung(business_id, req)
            it.attempts += 1
            if hasattr(provider, "submit_batch"):
                groups.setdefault((name, model), []).append((it, req, provider))
                continue
            try:  # no batch on this provider: run it now, while nothing is waiting on it
                result = await services.gateway.run(business_id, req)
                resp = ProviderResponse(text=result.text, model=result.model)
                await _finish(session, it, resp, None, final=True)
            except (GatewayError, ProviderError) as exc:
                await _finish(session, it, None, f"{type(exc).__name__}: {exc}"[:500], final=False)
            counts["ran"] += 1
        for (name, model), members in groups.items():
            provider = members[0][2]
            try:
                batch_id = await provider.submit_batch([(str(it.id), model, req) for it, req, _ in members])
            except ProviderError as exc:
                for it, _, _ in members:
                    await _finish(session, it, None, f"submit failed: {exc}"[:500], final=False)
                continue
            for it, _, _ in members:
                it.status, it.provider, it.model, it.provider_batch_id = "submitted", name, model, batch_id
                counts["submitted"] += 1
    return counts


@periodic("spine.batch.overnight", every=timedelta(minutes=15))
async def overnight(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        bids = list((await session.execute(select(Business.id).where(Business.status == "active"))).scalars())
    for bid in bids:
        try:
            await run_business(services, bid, now)
        except Exception:
            log.exception("batch.business_failed", business_id=str(bid))


async def worth_deferring(services: Services, business: Business, req: ModelRequest) -> bool:
    """Defer when it saves money: the provider this request would use offers batches (or the founder turned it on).
    ``settings.ai.overnight_batches`` false keeps everything immediate."""
    choice = ((business.settings or {}).get("ai") or {}).get("overnight_batches")
    if choice is not None:
        return bool(choice)
    _, _, _, provider = await services.gateway.first_rung(business.id, req)
    return hasattr(provider, "submit_batch")
