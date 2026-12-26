"""Tracing: every agent step recorded and replayable (blueprint §9, "tracing and tests").

A trace is one task (a job): its model calls, the ledger events it wrote and the decision cards it raised all carry
the job's id. So a trace is rebuilt from the permanent records themselves, not from a second copy that could drift.
Any model step whose prompt was logged can be replayed through the gateway (cache off) to see whether the answer
still holds, which is how prompt and routing changes are checked against past work.

Optional export to a self-hosted Langfuse (open source): off unless `PX_LANGFUSE_HOST` and keys are set, and
prompts and answers leave only when `PX_LANGFUSE_SEND_PROMPTS` is on; otherwise only names, models, tokens, cost
and timing are sent.
"""

from __future__ import annotations

import base64
import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import structlog
from sqlalchemy import ColumnElement, and_, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, NotFound
from projectx.kernel.pagination import decode_cursor, encode_cursor
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.gateway.contracts import ChatMessage, ModelRequest
from projectx.spine.gateway.models import ModelCall, TraceExportCursor
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.models import LedgerEvent

log = structlog.get_logger("tracing")


async def recent(
    session: AsyncSession, business_id: uuid.UUID, limit: int = 50, cursor: str | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    """The latest traced tasks with what they worked on, their step counts and model cost, and the next page."""
    began = func.min(ModelCall.created_at)
    older: ColumnElement[bool] = true()
    if cursor:
        at, last = decode_cursor(cursor)
        older = or_(began < at, and_(began == at, ModelCall.correlation_id < last))
    calls = (
        await session.execute(
            select(
                ModelCall.correlation_id,
                func.count(),
                func.coalesce(func.sum(ModelCall.cost_micro_usd), 0),
                began,
                func.array_agg(ModelCall.task.distinct()),
            )
            .where(ModelCall.business_id == business_id, ModelCall.correlation_id.is_not(None))
            .group_by(ModelCall.correlation_id)
            .having(older)
            .order_by(began.desc(), ModelCall.correlation_id.desc())
            .limit(limit + 1)
        )
    ).all()
    more = encode_cursor(calls[limit - 1][3], calls[limit - 1][0]) if len(calls) > limit else None
    calls = calls[:limit]
    jobs = {
        j.id: j
        for j in (
            await session.execute(
                select(Job).where(Job.business_id == business_id, Job.id.in_([c[0] for c in calls] or [uuid.uuid4()]))
            )
        ).scalars()
    }
    items = [
        {
            "trace_id": str(tid),
            "task": jobs[tid].kind if tid in jobs else None,
            "status": jobs[tid].status if tid in jobs else None,
            "work": list(work),
            "model_calls": int(n),
            "cost_usd": round(int(cost) / 1e6, 6),
            "started_at": started.isoformat(),
        }
        for tid, n, cost, started, work in calls
    ]
    return items, more


async def trace(session: AsyncSession, business_id: uuid.UUID, trace_id: uuid.UUID) -> dict[str, Any]:
    job = await session.scalar(select(Job).where(Job.id == trace_id, Job.business_id == business_id))
    calls = (
        await session.execute(
            select(ModelCall)
            .where(ModelCall.business_id == business_id, ModelCall.correlation_id == trace_id)
            .order_by(ModelCall.created_at)
        )
    ).scalars()
    events = (
        await session.execute(
            select(LedgerEvent)
            .where(LedgerEvent.business_id == business_id, LedgerEvent.correlation_id == trace_id)
            .order_by(LedgerEvent.seq)
        )
    ).scalars()
    cards = (
        await session.execute(
            select(Decision).where(Decision.business_id == business_id, Decision.correlation_id == trace_id)
        )
    ).scalars()
    steps: list[dict[str, Any]] = []
    cost = 0
    for c in calls:
        cost += c.cost_micro_usd
        steps.append(
            {
                "at": c.created_at.isoformat(),
                "kind": "model",
                "id": str(c.id),
                "name": c.task,
                "status": c.status,
                "rung": c.rung,
                "model": f"{c.provider}:{c.model}",
                "tokens": {"in": c.input_tokens, "out": c.output_tokens},
                "cost_usd": round(c.cost_micro_usd / 1e6, 6),
                "ms": c.latency_ms,
                "cached": c.cached,
                "replayable": c.prompt is not None,
                "error": c.error,
            }
        )
    for e in events:
        steps.append(
            {
                "at": e.occurred_at.isoformat(),
                "kind": "event",
                "id": str(e.id),
                "name": e.type,
                "actor": f"{e.actor_type}:{e.actor_id}" if e.actor_id else e.actor_type,
                "data": e.data,
                "subject": {"kind": e.subject_type, "id": str(e.subject_id)} if e.subject_id else None,
            }
        )
    for d in cards:
        steps.append(
            {
                "at": d.created_at.isoformat(),
                "kind": "decision",
                "id": str(d.id),
                "name": d.action_type,
                "title": d.title,
                "status": d.status,
                "level": d.level,
                "reasons": [r.get("code") for r in d.reasons],
            }
        )
    if job is None and not steps:
        raise NotFound("There is no record of that piece of work")
    steps.sort(key=lambda s: s["at"])
    return {
        "trace_id": str(trace_id),
        "task": job.kind if job else None,
        "status": job.status if job else None,
        "attempts": job.attempts if job else None,
        "error": (job.last_error or "")[:2000] if job else None,
        "cost_usd": round(cost / 1e6, 6),
        "steps": steps,
    }


async def replay(services: Services, business_id: uuid.UUID, call_id: uuid.UUID) -> dict[str, Any]:
    """Run one logged model step again, same prompt and rung, cache off, and compare."""
    async with services.db.tenant(business_id) as session:
        call = await session.get(ModelCall, call_id)
        if call is None:
            raise NotFound("That step is not on record")
        if call.prompt is None:
            raise Conflict("What the AI was asked in this step wasn't kept, so it can't be asked again.")
        original = (call.response or {}).get("text")
        prompt, task, rung = dict(call.prompt), call.task, call.rung
    req = ModelRequest(
        task=task,
        system=prompt.get("system", ""),
        messages=[ChatMessage(role=r, content=c) for r, c in prompt.get("messages", [])],
        context=prompt.get("context") or {},
        rung=rung if rung in ("small", "mid", "frontier") else "small",  # type: ignore[arg-type]
        max_rung=rung if rung in ("small", "mid", "frontier") else "frontier",  # type: ignore[arg-type]
        cache=False,
    )
    replay_id = uuid.uuid4()
    result = await services.gateway.run(business_id, req, correlation_id=replay_id)
    return {
        "call_id": str(call_id),
        "replay_trace_id": str(replay_id),
        "original": original,
        "replay": result.text,
        "same": (original or "").strip() == result.text.strip(),
        "model": f"{result.provider}:{result.model}",
        "cost_usd": round(result.cost_micro_usd / 1e6, 6),
    }


# ---------------------------------------------------------------- optional export to Langfuse


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def langfuse_batch(calls: list[ModelCall], *, send_prompts: bool) -> list[dict[str, Any]]:
    """Langfuse ingestion events: one trace per task, one generation per model call."""
    batch: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in calls:
        trace_id = str(c.correlation_id or c.id)
        if trace_id not in seen:
            seen.add(trace_id)
            batch.append(
                {
                    "id": str(uuid.uuid4()),
                    "timestamp": _iso(c.created_at),
                    "type": "trace-create",
                    "body": {
                        "id": trace_id,
                        "name": c.task,
                        "timestamp": _iso(c.created_at),
                        "metadata": {"business_id": str(c.business_id)},
                    },
                }
            )
        body: dict[str, Any] = {
            "id": str(c.id),
            "traceId": trace_id,
            "name": c.task,
            "startTime": _iso(c.created_at),
            "endTime": _iso(c.created_at + timedelta(milliseconds=c.latency_ms)),
            "model": f"{c.provider}:{c.model}",
            "usage": {"input": c.input_tokens, "output": c.output_tokens, "unit": "TOKENS"},
            "level": "ERROR" if c.error else "DEFAULT",
            "statusMessage": (c.error or "")[:500] or None,
            "metadata": {"rung": c.rung, "status": c.status, "cached": c.cached, "cost_usd": c.cost_micro_usd / 1e6},
        }
        if send_prompts:
            body["input"] = c.prompt
            body["output"] = (c.response or {}).get("text")
        batch.append(
            {"id": str(uuid.uuid4()), "timestamp": _iso(c.created_at), "type": "generation-create", "body": body}
        )
    return batch


async def export(services: Services, now: datetime, transport: httpx.AsyncBaseTransport | None = None) -> int:
    s = services.settings
    if not (s.langfuse_host and s.langfuse_public_key and s.langfuse_secret_key):
        return 0
    from projectx.spine.tenancy.models import Business

    auth = base64.b64encode(
        f"{s.langfuse_public_key.get_secret_value()}:{s.langfuse_secret_key.get_secret_value()}".encode()
    ).decode()
    async with services.db.session() as session:
        bids = list((await session.execute(select(Business.id).where(Business.status == "active"))).scalars())
    sent = 0
    async with httpx.AsyncClient(transport=transport, timeout=20) as client:
        for bid in bids:
            async with services.db.tenant(bid) as session:
                cursor = await session.get(TraceExportCursor, bid)
                since = cursor.last_at if cursor else now - timedelta(days=1)
                calls = list(
                    (
                        await session.execute(
                            select(ModelCall)
                            .where(ModelCall.created_at > since, ModelCall.created_at <= now)
                            .order_by(ModelCall.created_at)
                            .limit(500)
                        )
                    ).scalars()
                )
                if not calls:
                    continue
                res = await client.post(
                    f"{s.langfuse_host.rstrip('/')}/api/public/ingestion",
                    json={"batch": langfuse_batch(calls, send_prompts=s.langfuse_send_prompts)},
                    headers={"Authorization": f"Basic {auth}"},
                )
                if res.status_code >= 300 and res.status_code != 207:
                    log.warning("tracing.export_failed", status=res.status_code)
                    break  # keep the cursor; try again next time
                last = calls[-1].created_at
                if cursor is None:
                    session.add(TraceExportCursor(business_id=bid, last_at=last))
                else:
                    cursor.last_at = last
                sent += len(calls)
    return sent


@periodic("spine.tracing.export", every=timedelta(minutes=5))
async def _export(services: Services, now: datetime) -> None:
    await export(services, now)
