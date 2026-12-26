"""Browser agent endpoints: scripts for websites with no connector, and their runs."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select, tuple_

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.spine.browser import service as browser
from projectx.spine.browser.models import BrowserRun, BrowserScript
from projectx.spine.decisions.models import Decision

router = APIRouter(prefix="/api/v1/b/{business_id}/browser", tags=["browser agent"])


class ScriptIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
    allowed_hosts: list[str] = Field(min_length=1, max_length=10)
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=browser.MAX_STEPS)
    read_only: bool = False  # only if the script changes nothing on the website
    login: dict[str, str] | None = Field(default=None, max_length=10)  # stored in the vault; never shown again


@router.post("/scripts", status_code=201)
async def create(body: ScriptIn, ctx: OwnerDep) -> dict[str, Any]:
    hosts, steps = browser.check_script(body.allowed_hosts, body.steps)
    secret_id = None
    if body.login:
        secret_id = await ctx.services.vault.put(
            ctx.session, ctx.business_id, kind="browser_login", label=f"browser:{body.name}"[:200], secret=body.login
        )
    s = BrowserScript(
        business_id=ctx.business_id,
        name=body.name,
        description=body.description,
        allowed_hosts=hosts,
        steps=steps,
        read_only=body.read_only,
        secret_id=secret_id,
    )
    ctx.session.add(s)
    await ctx.session.flush()
    return browser.script_view(s)


@router.get("/scripts")
async def scripts(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(
        select(BrowserScript).where(BrowserScript.status == "active").order_by(BrowserScript.created_at.desc())
    )
    return {"items": [browser.script_view(s) for s in rows.scalars()]}


async def _script(ctx: BusinessDep, script_id: uuid.UUID) -> BrowserScript:
    s = await ctx.session.get(BrowserScript, script_id)
    if s is None or s.status != "active":
        raise NotFound("Script not found")
    return s


@router.delete("/scripts/{script_id}", status_code=204)
async def archive(script_id: uuid.UUID, ctx: OwnerDep) -> None:
    s = await _script(ctx, script_id)
    s.status = "archived"
    if s.secret_id is not None:
        await ctx.services.vault.delete(ctx.session, ctx.business_id, s.secret_id)
        s.secret_id = None


@router.post("/scripts/{script_id}/run", status_code=202)
async def run(script_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """The policy engine sorts it: read-only scripts may run alone once trusted; submitting always waits for you."""
    s = await _script(ctx, script_id)
    r, out = await browser.queue_run(ctx.session, ctx.business_id, s)
    return {**browser.run_view(r, ctx.services), "decision": out.status}


@router.get("/runs")
async def runs(
    ctx: BusinessDep, script_id: uuid.UUID | None = None, limit: int | None = None, cursor: str | None = None
) -> dict[str, Any]:
    """Every time a script was asked to run, newest first, with how it went or whose yes it waits for."""
    size = clamp_limit(limit)
    stmt = (
        select(BrowserRun, BrowserScript.name, Decision.status, Decision.kind)
        .outerjoin(BrowserScript, BrowserScript.id == BrowserRun.script_id)
        .outerjoin(Decision, Decision.id == BrowserRun.decision_id)
        .order_by(BrowserRun.created_at.desc(), BrowserRun.id.desc())
        .limit(size + 1)
    )
    if script_id:
        stmt = stmt.where(BrowserRun.script_id == script_id)
    if cursor:
        stmt = stmt.where(tuple_(BrowserRun.created_at, BrowserRun.id) < decode_cursor(cursor))
    rows = list((await ctx.session.execute(stmt)).all())
    more = len(rows) > size
    rows = rows[:size]
    return {
        "items": [
            {
                **browser.run_view(r, ctx.services),
                "script_name": name,
                "decision_status": answer,
                "decision_kind": kind,  # "manual_task": the rules leave it to a person, so it never starts by itself
            }
            for r, name, answer, kind in rows
        ],
        "next_cursor": encode_cursor(rows[-1][0].created_at, rows[-1][0].id) if more else None,
    }


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    r = await ctx.session.get(BrowserRun, run_id)
    if r is None:
        raise NotFound("Run not found")
    script = await ctx.session.get(BrowserScript, r.script_id)
    decision = await ctx.session.get(Decision, r.decision_id) if r.decision_id else None
    return {
        **browser.run_view(r, ctx.services),
        "script_name": script.name if script else None,
        "decision_status": decision.status if decision else None,
        "decision_kind": decision.kind if decision else None,
    }
