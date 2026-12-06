"""Browser agent endpoints: scripts for websites with no connector, and their runs."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound
from projectx.spine.browser import service as browser
from projectx.spine.browser.models import BrowserRun, BrowserScript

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


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    r = await ctx.session.get(BrowserRun, run_id)
    if r is None:
        raise NotFound("Run not found")
    return browser.run_view(r, ctx.services)
