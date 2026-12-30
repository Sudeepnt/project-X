"""Using a function for a business: who may, how much a day, where what it made is kept and for how long, and the
record of it. `runner.py` does the work; this file is everything around it.

Quick functions answer in the request. Heavy ones (a long video, a big scan) are put in the queue and the page waits
for them. A function with a secret option, such as a password, is never queued, so the secret is never written down.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, QuotaExceeded, ValidationFailed
from projectx.kernel.ids import uuid7
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.toolbox import kinds, registry, runner
from projectx.spine.toolbox.models import ToolRun, ToolUse
from projectx.spine.toolbox.registry import Options, Tool
from projectx.spine.toolbox.runner import Given, Result

KEEP_DAYS = 7  # how long the files a function made can be fetched
PER_DAY = 1000  # uses a day for one business: far above honest use, there to stop a runaway loop
TEXT_KEPT = 200_000  # characters of a text answer kept with the record; the whole of it is in the file
OPTION_KEPT = 300  # characters of a long option (pasted text) kept with the record
QUEUE_OVER = 60  # a function allowed to run longer than this many seconds waits its turn in the queue
DOWNLOAD_ONLY = ("html", "svg", "xml")  # never shown by our own address: a browser would run what is inside


class ToolUsed(EventData):
    tool: str
    version: int
    by: str
    ok: bool
    files_in: int
    files_out: int


register_event("spine.toolbox.used", "A built-in tool worked on a file", ToolUsed)


@dataclass(frozen=True, slots=True)
class Who:
    by: Literal["person", "ai", "code"]
    user_id: uuid.UUID | None = None
    agent: str | None = None

    def actor(self) -> Actor:
        if self.by == "person" and self.user_id:
            return Actor.user(self.user_id)
        return Actor.agent(self.agent or "toolbox")


def tool_or_404(key: str) -> Tool:
    tool = registry.get(key)
    if tool is None:
        raise NotFound("There is no such tool.")
    return tool


def secret_options(tool: Tool) -> set[str]:
    props = tool.options.model_json_schema().get("properties", {})
    return {name for name, p in props.items() if p.get("secret")}


def queued(tool: Tool) -> bool:
    return tool.seconds > QUEUE_OVER and not tool.in_process and not secret_options(tool)


def _kept(tool: Tool, options: Options) -> dict[str, Any]:
    """The options as they may be written down: no secrets, and only the start of any long pasted text."""
    secret = secret_options(tool)
    out: dict[str, Any] = {}
    for name, value in options.model_dump(mode="json").items():
        if name in secret:
            continue
        out[name] = value[:OPTION_KEPT] + "…" if isinstance(value, str) and len(value) > OPTION_KEPT else value
    return out


def _folder(business_id: uuid.UUID, run_id: uuid.UUID) -> str:
    return f"toolbox/{business_id}/{run_id}/"


async def _within_limit(session: AsyncSession, business_id: uuid.UUID) -> None:
    since = utcnow() - timedelta(days=1)
    used = await session.scalar(
        select(func.count()).select_from(ToolRun).where(ToolRun.business_id == business_id, ToolRun.created_at > since)
    )
    if (used or 0) >= PER_DAY:
        raise QuotaExceeded(
            f"The toolbox was used {PER_DAY} times in the last day, which is its limit. Try again later."
        )


async def _count(services: Services, tool: Tool, by: str, result: Result) -> None:
    """One more use, in the platform's own counts. No business, no file, no words."""
    async with services.db.session() as session:
        row = insert(ToolUse).values(
            day=utcnow().date(), tool=tool.key, by=by, engine=tool.engine.key, runs=1,
            failed=0 if result.ok else 1, total_ms=result.took_ms, slowest_ms=result.took_ms,
        )  # fmt: skip
        await session.execute(
            row.on_conflict_do_update(
                index_elements=["day", "tool", "by"],
                set_={
                    "runs": ToolUse.runs + 1,
                    "failed": ToolUse.failed + row.excluded.failed,
                    "total_ms": ToolUse.total_ms + row.excluded.total_ms,
                    "slowest_ms": func.greatest(ToolUse.slowest_ms, row.excluded.slowest_ms),
                    "engine": row.excluded.engine,
                },
            )
        )


async def _finish(session: AsyncSession, services: Services, run: ToolRun, tool: Tool, result: Result) -> None:
    """Keep what was made, write down how it went."""
    outputs = []
    for n, made in enumerate(result.files):
        key = f"toolbox/{run.business_id}/{run.id}/{n:03d}-{made.name}"
        mime = (
            "application/octet-stream"
            if made.kind in DOWNLOAD_ONLY
            else kinds.MIME.get(made.kind, "application/octet-stream")
        )
        await services.blobs.put(key, made.data, mime)
        outputs.append({"name": made.name, "kind": made.kind, "size": len(made.data), "key": key})
    run.status = "done" if result.ok else "failed"
    run.outputs = outputs
    run.note = result.note[:500]
    run.text = result.text[:TEXT_KEPT] if result.text is not None else None
    run.facts = result.data
    run.error = (result.error or "")[:500] or None
    run.took_ms = result.took_ms
    run.inputs = [{k: v for k, v in f.items() if k != "key"} for f in run.inputs]
    if run.inputs or outputs:
        await append(
            session,
            business_id=run.business_id,
            type="spine.toolbox.used",
            actor=Who(run.by, run.by_user_id, run.by_agent).actor(),  # type: ignore[arg-type]
            data={"tool": tool.key, "version": tool.version, "by": run.by, "ok": result.ok,
                  "files_in": len(run.inputs), "files_out": len(outputs)},
            subject=("tool_run", run.id),
        )  # fmt: skip
    await session.flush()


async def use(
    session: AsyncSession,
    services: Services,
    business_id: uuid.UUID,
    tool: Tool,
    options: dict[str, Any] | None,
    files: list[Given],
    who: Who,
    *,
    wait: bool = False,
) -> ToolRun:
    """Use a function. Comes back done, or `waiting` when the work was put in the queue (never with `wait`)."""
    checked = runner.check(tool, options, files)
    await _within_limit(session, business_id)
    run = ToolRun(
        id=uuid7(), business_id=business_id, tool=tool.key, version=tool.version, by=who.by, by_user_id=who.user_id,
        by_agent=who.agent, options=_kept(tool, checked), engine=tool.engine.key, created_at=utcnow(),
        inputs=[{"name": f.name, "kind": f.kind, "size": len(f.data)} for f in files],
    )  # fmt: skip
    session.add(run)
    if queued(tool) and not wait:
        stored = []
        for n, f in enumerate(files):
            key = f"toolbox/{business_id}/{run.id}/in/{n:03d}.{f.kind}"
            await services.blobs.put(key, f.data, "application/octet-stream")
            stored.append({"name": f.name, "kind": f.kind, "size": len(f.data), "key": key})
        run.inputs, run.status = stored, "waiting"
        run.options = checked.model_dump(mode="json")  # nothing secret: a function with a secret is never queued
        await session.flush()
        await enqueue(session, "toolbox.run", {"run_id": str(run.id)}, business_id=business_id, max_attempts=1)
        return run
    run.status = "working"
    await session.flush()
    result = await runner.run(tool, checked, files)
    await _finish(session, services, run, tool, result)
    await _count(services, tool, who.by, result)
    return run


@job("toolbox.run", max_attempts=1, timeout_s=900, priority=40)
async def work(ctx: JobContext) -> dict[str, Any] | None:
    """Do a use that waited in the queue."""
    business_id = ctx.require_business()
    run_id = uuid.UUID(ctx.payload["run_id"])
    services = ctx.services
    async with services.db.tenant(business_id) as session:
        run = await session.get(ToolRun, run_id)
        if run is None or run.status != "waiting":
            return None
        run.status = "working"
        tool = registry.get(run.tool)
        stored, options = list(run.inputs), dict(run.options)
    if tool is None:
        result = Result(ok=False, error="This tool is no longer on this server.")
    else:
        files = [Given(f["name"], (await services.blobs.get(f["key"]))[0], f["kind"]) for f in stored]
        result = await runner.run(tool, tool.options.model_validate(options), files)
    await services.blobs.delete_prefix(f"{_folder(business_id, run_id)}in/")
    async with services.db.tenant(business_id) as session:
        run = await session.get(ToolRun, run_id)
        if run is None:
            return None
        if tool is not None:
            run.options = _kept(tool, tool.options.model_validate(options))
            await _finish(session, services, run, tool, result)
        else:
            run.status, run.error = "failed", result.error
    if tool is not None:
        await _count(services, tool, run.by, result)
    return {"ok": result.ok, "took_ms": result.took_ms}


async def run_now(
    services: Services,
    business_id: uuid.UUID,
    key: str,
    options: dict[str, Any] | None = None,
    files: list[Given] | None = None,
    *,
    who: Who,
) -> ToolRun:
    """For our own code and the AI: use a function and wait for what it made. Raises ValidationFailed with a plain
    sentence when the options or files are not what the function takes."""
    async with services.db.tenant(business_id) as session:
        run = await use(session, services, business_id, tool_or_404(key), options, files or [], who, wait=True)
        session.expunge(run)
    return run


async def output(services: Services, run: ToolRun, index: int) -> Given:
    """A file an earlier use made, to hand to the next function."""
    if not 0 <= index < len(run.outputs) or not run.outputs[index].get("key"):
        raise ValidationFailed("That file is no longer kept. Make it again.")
    item = run.outputs[index]
    data, _ = await services.blobs.get(item["key"])
    return runner.given(item["name"], data)


async def earlier(session: AsyncSession, services: Services, business_id: uuid.UUID, refs: list[str]) -> list[Given]:
    """Files named as '<use id>:<number>', made by earlier uses for this business."""
    out = []
    for ref in refs:
        run_id, _, n = ref.partition(":")
        try:
            run = await session.get(ToolRun, uuid.UUID(run_id))
            index = int(n or 0)
        except ValueError:
            raise ValidationFailed(f"“{ref}” is not a file the toolbox made.") from None
        if run is None or run.business_id != business_id:
            raise ValidationFailed(f"“{ref}” is not a file the toolbox made.")
        out.append(await output(services, run, index))
    return out


async def remove(session: AsyncSession, services: Services, run: ToolRun) -> None:
    """Take a use's files away now, and the record with them."""
    await services.blobs.delete_prefix(_folder(run.business_id, run.id))
    await session.delete(run)


async def clear_old(services: Services, business_id: uuid.UUID) -> int:
    """The daily tidy: files older than a week go; the line saying what was done stays a while longer."""
    before = utcnow() - timedelta(days=KEEP_DAYS)
    async with services.db.tenant(business_id) as session:
        old = list(
            await session.scalars(
                select(ToolRun)
                .where(ToolRun.business_id == business_id, ToolRun.created_at < before, ToolRun.cleared_at.is_(None))
                .limit(500)
            )
        )
        for run in old:
            await services.blobs.delete_prefix(_folder(business_id, run.id))
            run.outputs = [{k: v for k, v in f.items() if k != "key"} for f in run.outputs]
            run.cleared_at = utcnow()
    return len(old)


# ---------------------------------------------------------------- how it reads on a screen


def tool_view(tool: Tool) -> dict[str, Any]:
    missing = tool.missing()
    return {
        "key": tool.key,
        "name": tool.name,
        "group": tool.group,
        "title": tool.title,
        "blurb": tool.blurb,
        "takes": list(tool.takes),
        "takes_words": kinds.says(tool.takes) if tool.takes else "",
        "files": list(tool.files),
        "gives": tool.gives,
        "options": tool.options.model_json_schema(),
        "keywords": list(tool.keywords),
        "ready": not missing,
        "waits": queued(tool),
        "version": tool.version,
    }


def run_view(services: Services, run: ToolRun, names: dict[uuid.UUID, str] | None = None) -> dict[str, Any]:
    tool = registry.get(run.tool)
    return {
        "id": str(run.id),
        "tool": run.tool,
        "title": tool.title if tool else run.tool,
        "status": run.status,
        "by": run.by,
        "by_name": (names or {}).get(run.by_user_id) if run.by_user_id else None,
        "note": run.note,
        "text": run.text,
        "facts": run.facts,
        "error": run.error,
        "took_ms": run.took_ms,
        "created_at": run.created_at.isoformat() if run.created_at else utcnow().isoformat(),
        "kept_until": ((run.created_at or utcnow()) + timedelta(days=KEEP_DAYS)).isoformat(),
        "cleared": run.cleared_at is not None,
        "inputs": [{"name": f["name"], "kind": f["kind"], "size": f["size"]} for f in run.inputs],
        "outputs": [
            {
                "id": f"{run.id}:{n}",
                "name": f["name"],
                "kind": f["kind"],
                "size": f["size"],
                "url": services.blobs.signed_url(f["key"], ttl_s=3600) if f.get("key") else None,
            }
            for n, f in enumerate(run.outputs)
        ],
    }
