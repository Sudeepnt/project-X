"""The toolbox as functions a program can run: add up an invoice's tax, count working days, read a PDF as text.

They change nothing in the business. A function that works on files takes the ids of files the toolbox already made
or was given, and only the person's own unless they are the owner or an admin of the whole business, as on the Toolbox
page. The slow ones, which our own page puts in a queue, aren't offered here.
"""

from __future__ import annotations

import uuid
from functools import cache
from typing import Any

from projectx.api.deps import BusinessContext
from projectx.db.database import json_dumps
from projectx.spine.ontology.errors import SdkError, unknown
from projectx.spine.ontology.names import camel
from projectx.spine.tenancy.service import role_at_least
from projectx.spine.toolbox import ai, registry, service
from projectx.spine.toolbox.models import ToolRun
from projectx.spine.toolbox.registry import Tool

AGENT = "sdk"


@cache
def every() -> dict[str, Tool]:
    """The functions this server can run while somebody waits, by the name a program calls them."""
    found = {camel(t.name): t for t in registry.all_tools() if not t.missing() and not service.queued(t)}
    return dict(sorted(found.items()))


def find(name: str) -> Tool:
    found = every().get(name)
    if found is None:
        raise unknown("QueryNotFound", f"function called {name!r}", query=name)
    return found


def version(tool: Tool) -> str:
    return f"{tool.version}.0.0"


def inputs(tool: Tool) -> dict[str, tuple[str, dict[str, Any], bool]]:
    """Each input by the name a program uses: our own name for it, its JSON Schema, and whether it is needed."""
    schema = ai.definition(tool)["input_schema"]
    needed = set(schema["required"])
    return {camel(k): (k, v, k in needed) for k, v in schema["properties"].items()}


async def _own_files(ctx: BusinessContext, refs: Any) -> None:
    if not isinstance(refs, list) or (role_at_least(ctx.role, "admin") and not ctx.areas):
        return
    for ref in refs:
        try:
            run = await ctx.session.get(ToolRun, uuid.UUID(str(ref).partition(":")[0]))
        except ValueError:
            continue  # the toolbox says what is wrong with it
        if run is not None and run.by_user_id != ctx.user.id:
            raise SdkError("InvalidQueryParameterValue", f"“{ref}” is not a file the toolbox made for you.")


async def run(ctx: BusinessContext, name: str, body: dict[str, Any]) -> dict[str, Any]:
    """Run a function and wait for it. `{"ok": False, "error": …}` when the function itself says no."""
    tool = find(name)
    if body.get("version") not in (None, version(tool)):
        raise SdkError("QueryVersionNotFound", f"{name} is at version {version(tool)}.", status=404, query=name)
    values = body.get("parameters") or {}
    if not isinstance(values, dict):
        raise SdkError("InvalidQueryParameterValue", "The parameters are a list of names with their values.")
    known = inputs(tool)
    given: dict[str, Any] = {}
    for k, v in values.items():
        if k not in known:
            raise SdkError("UnknownParameter", f"{name} takes no input called {k!r}.", parameter=k)
        if v is not None:
            given[known[k][0]] = v
    await _own_files(ctx, given.get("files"))
    out = await ai.call(ctx.session, ctx.services, ctx.business_id, tool.name, given, agent=AGENT, for_user=ctx.user.id)
    if not out["ok"]:
        return out
    return {"ok": True, "value": _value(out)}


def _value(out: dict[str, Any]) -> dict[str, Any]:
    value: dict[str, Any] = {"note": out.get("note") or ""}
    if out.get("text"):
        value["text"], value["textCut"] = out["text"], bool(out.get("text_cut"))
    if out.get("facts"):
        value["facts"] = json_dumps(out["facts"])
    if out.get("files"):
        value["files"] = [{k: f[k] for k in ("id", "name", "kind", "size")} for f in out["files"]]
    return value
