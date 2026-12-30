"""The toolbox's addresses: for a business's own people, for the AI working for them, and for our own employees."""

from __future__ import annotations

import base64
import io
import json
import uuid
import zipfile
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from projectx.api.deps import AuthDep, BusinessDep, ServicesDep
from projectx.kernel.errors import Forbidden, NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.spine.bench.clients import _operator
from projectx.spine.identity.models import User
from projectx.spine.tenancy.service import role_at_least
from projectx.spine.toolbox import ai, engines, kinds, registry, runner, service
from projectx.spine.toolbox.models import ToolRun, ToolUse
from projectx.spine.toolbox.runner import Given

router = APIRouter(prefix="/api/v1/b/{business_id}/toolbox", tags=["toolbox"])
desk_router = APIRouter(prefix="/api/v1/bench/toolbox", tags=["human help: Project X operators"])

BIGGEST = 200 * kinds.MB
STAFF_RESULT = 40 * kinds.MB  # what our own people get straight back, nothing kept


async def _given(files: list[UploadFile]) -> list[Given]:
    out = []
    for f in files:
        if f.size is not None and f.size > BIGGEST:
            raise ValidationFailed(
                f"“{kinds.safe_name(f.filename or 'file')}” is too big. The most is {BIGGEST // kinds.MB} MB."
            )
        out.append(runner.given(f.filename or "file", await f.read()))
    return out


def _options(raw: str) -> dict[str, Any]:
    try:
        loaded = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise ValidationFailed("The options could not be read.") from exc
    if not isinstance(loaded, dict):
        raise ValidationFailed("The options could not be read.")
    return loaded


def _catalogue() -> dict[str, Any]:
    tools = [service.tool_view(t) for t in registry.all_tools()]
    return {
        "groups": [{"key": k, "title": v} for k, v in registry.GROUPS.items() if any(t["group"] == k for t in tools)],
        "tools": tools,
        "keep_days": service.KEEP_DAYS,
    }


# ---------------------------------------------------------------- the business


def _only_own(ctx: BusinessDep) -> uuid.UUID | None:
    """The owner and admins see everything the toolbox did for the business; anyone else what they did themselves."""
    return None if role_at_least(ctx.role, "admin") and not ctx.areas else ctx.user.id


async def _use_or_404(ctx: BusinessDep, use_id: uuid.UUID) -> ToolRun:
    run = await ctx.session.get(ToolRun, use_id)
    own = _only_own(ctx)
    if run is None or run.business_id != ctx.business_id or (own is not None and run.by_user_id != own):
        raise NotFound("Not found. Its files may have been removed already.")
    return run


@router.get("")
async def tools(ctx: BusinessDep) -> dict[str, Any]:
    """Every tool, in groups, with the options each one asks for. Those this server can't run say so."""
    return _catalogue()


@router.get("/uses")
async def uses(
    ctx: BusinessDep, cursor: str | None = None, limit: int | None = None, by: str | None = None
) -> dict[str, Any]:
    """What the toolbox did lately, newest first. `by`: person or ai."""
    n = clamp_limit(limit)
    R = ToolRun
    stmt = select(R).where(R.business_id == ctx.business_id)
    if (own := _only_own(ctx)) is not None:
        stmt = stmt.where(R.by_user_id == own)
    if by in ("person", "ai", "code"):
        stmt = stmt.where(R.by == by)
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where((R.created_at < ts) | ((R.created_at == ts) & (R.id < last_id)))
    rows = list(await ctx.session.scalars(stmt.order_by(R.created_at.desc(), R.id.desc()).limit(n + 1)))
    more = len(rows) > n
    rows = rows[:n]
    people = {r.by_user_id for r in rows if r.by_user_id}
    found = await ctx.session.execute(select(User.id, User.name).where(User.id.in_(people))) if people else None
    names: dict[uuid.UUID, str] = {row[0]: row[1] for row in found.all()} if found is not None else {}
    return {
        "items": [service.run_view(ctx.services, r, names) for r in rows],
        "next_cursor": encode_cursor(rows[-1].created_at, rows[-1].id) if more else None,
    }


@router.get("/uses/{use_id}")
async def one_use(use_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return service.run_view(ctx.services, await _use_or_404(ctx, use_id))


@router.post("/use/{key}", status_code=201)
async def use(
    key: str,
    ctx: BusinessDep,
    options: str = Form("{}"),
    files: list[UploadFile] = File(default_factory=list),
    earlier: list[str] = Form(default_factory=list),
) -> dict[str, Any]:
    """Use a tool on files sent now, on files an earlier use made (`earlier`: their ids), or on both. Quick tools
    answer at once; a heavy one comes back `waiting`, and its address is asked again until it is done."""
    tool = service.tool_or_404(key)
    given = [*await service.earlier(ctx.session, ctx.services, ctx.business_id, earlier), *await _given(files)]
    who = service.Who("person", ctx.user.id)
    run = await service.use(ctx.session, ctx.services, ctx.business_id, tool, _options(options), given, who)
    return service.run_view(ctx.services, run, {ctx.user.id: ctx.user.name})


@router.delete("/uses/{use_id}", status_code=204)
async def forget(use_id: uuid.UUID, ctx: BusinessDep) -> Response:
    """Remove what a use made, now, without waiting for the week to pass."""
    await service.remove(ctx.session, ctx.services, await _use_or_404(ctx, use_id))
    return Response(status_code=204)


@router.get("/uses/{use_id}/zip")
async def everything(use_id: uuid.UUID, ctx: BusinessDep) -> Response:
    """All the files a use made, as one ZIP."""
    run = await _use_or_404(ctx, use_id)
    kept = [f for f in run.outputs if f.get("key")]
    if not kept:
        raise NotFound("These files are no longer kept.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for f in kept:
            data, _ = await ctx.services.blobs.get(f["key"])
            archive.writestr(f["name"], data)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="files.zip"', "Cache-Control": "private, no-store"},
    )


class CallIn(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    agent: str = Field(default="assistant", max_length=60, pattern=r"^[a-z0-9_.\-]+$")


@router.get("/functions")
async def functions(ctx: BusinessDep) -> dict[str, Any]:
    """The tools as an AI model takes them: a name, what it does, and a JSON Schema of its inputs."""
    return {"functions": ai.definitions()}


@router.post("/functions/{name}")
async def call(name: str, body: CallIn, ctx: BusinessDep) -> dict[str, Any]:
    """An AI working for this person calls a function and waits for the answer. A wrong call is answered with what
    was wrong, never refused, so the model can correct itself."""
    return await ai.call(
        ctx.session, ctx.services, ctx.business_id, name, body.arguments, agent=body.agent, for_user=ctx.user.id
    )


# ---------------------------------------------------------------- our own employees


async def _ours(auth: AuthDep, services: ServicesDep) -> None:
    if auth.user.is_staff:
        return
    async with services.db.session() as session:
        if await _operator(session, auth.user) is None:
            raise Forbidden("This is for the Project X team.")


@desk_router.get("")
async def desk(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """The same tools for our own people to use, and how they run: what each is built on, what this server is missing,
    and counts and times over the last 30 days. Counts only: never a client's file or words."""
    await _ours(auth, services)
    since = utcnow().date() - timedelta(days=30)
    async with services.db.session() as session:
        rows = await session.execute(
            select(
                ToolUse.tool, func.sum(ToolUse.runs), func.sum(ToolUse.failed), func.sum(ToolUse.total_ms),
                func.max(ToolUse.slowest_ms), func.sum(ToolUse.runs).filter(ToolUse.by == "ai"),
            )
            .where(ToolUse.day >= since)
            .group_by(ToolUse.tool)
        )  # fmt: skip
        used = {r[0]: r for r in rows.all()}
    all_tools = registry.all_tools()
    how = []
    for t in all_tools:
        u = used.get(t.key)
        runs = int(u[1]) if u else 0
        how.append(
            {
                "key": t.key,
                "title": t.title,
                "group": t.group,
                "engine": t.engine.name,
                "written_in": t.engine.written_in,
                "runs": runs,
                "failed": int(u[2]) if u else 0,
                "by_ai": int(u[5] or 0) if u else 0,
                "average_ms": round(int(u[3]) / runs) if u and runs else None,
                "slowest_ms": int(u[4]) if u else None,
                "missing": t.missing(),
            }
        )
    in_use = {e.key for t in all_tools for e in (t.engine, *t.also)}
    return {
        **_catalogue(),
        "staff": auth.user.is_staff,
        "how_they_run": how,
        "built_on": [
            {
                "name": e.name, "by": e.by, "licence": e.licence, "written_in": e.written_in, "home": e.home,
                "program": e.program, "tools": sum(1 for t in all_tools if e in (t.engine, *t.also)),
            }
            for e in engines.ALL if e.key in in_use
        ],
        "cut_off_from_the_network": bool(runner.network_off()),
        "days": 30,
    }  # fmt: skip


@desk_router.post("/use/{key}")
async def desk_use(
    key: str,
    auth: AuthDep,
    services: ServicesDep,
    options: str = Form("{}"),
    files: list[UploadFile] = File(default_factory=list),
) -> dict[str, Any]:
    """One of our own people uses a tool. What it makes comes straight back and nothing is kept."""
    await _ours(auth, services)
    tool = service.tool_or_404(key)
    given = await _given(files)
    result = await runner.run(tool, runner.check(tool, _options(options), given), given)
    await service._count(services, tool, "staff", result)
    if sum(len(f.data) for f in result.files) > STAFF_RESULT:
        raise ValidationFailed(f"The result is over {STAFF_RESULT // kinds.MB} MB, too big to hand back here.")
    return {
        "status": "done" if result.ok else "failed",
        "note": result.note,
        "text": result.text,
        "facts": result.data,
        "error": result.error,
        "took_ms": result.took_ms,
        "outputs": [
            {"name": f.name, "kind": f.kind, "size": len(f.data), "data": base64.b64encode(f.data).decode()}
            for f in result.files
        ],
    }
