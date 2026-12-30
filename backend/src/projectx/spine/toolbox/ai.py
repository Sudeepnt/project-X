"""The toolbox as the AI sees it: a list of functions it may call, and the one way to call them.

A model is good with words and poor at exact work: adding up, counting days, changing a file. So it is not asked to.
It is told which functions exist (`definitions`), picks one and gives its inputs, and the function does the work
(`call`). What comes back is small and exact: a sentence, the facts, and the names of any files made, which it can
hand to the next function.

`definitions` is in the shape every current model API takes for tools (a name, a description, a JSON Schema of the
input), which is also the shape the Model Context Protocol uses, so the same list serves whichever model or protocol
comes next.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import AppError, ValidationFailed
from projectx.services import Services
from projectx.spine.toolbox import kinds, registry, service
from projectx.spine.toolbox.models import ToolRun
from projectx.spine.toolbox.registry import Tool

TEXT_FOR_A_MODEL = 20_000  # characters of a text answer handed back; the rest stays in the file


def _schema(tool: Tool) -> dict[str, Any]:
    schema = tool.options.model_json_schema()
    props = {
        k: {kk: vv for kk, vv in v.items() if kk not in ("secret", "long", "when")}
        for k, v in schema.get("properties", {}).items()
    }
    out: dict[str, Any] = {"type": "object", "properties": props, "required": list(schema.get("required", []))}
    if "$defs" in schema:
        out["$defs"] = schema["$defs"]
    if tool.takes:
        low, high = tool.files
        props["files"] = {
            "type": "array",
            "items": {"type": "string"},
            "minItems": low,
            "maxItems": high,
            "description": f"Ids of the files to work on ({kinds.says(tool.takes)}), as given by an upload or by an "
            "earlier function's result.",
        }
        if low:
            out["required"].append("files")
    return out


def definition(tool: Tool) -> dict[str, Any]:
    gives = {
        "file": "Returns one file.",
        "files": "Returns several files.",
        "text": "Returns text.",
        "facts": "Returns facts.",
    }
    return {
        "name": tool.name,
        "description": f"{tool.title}. {tool.blurb} {gives[tool.gives]}",
        "input_schema": _schema(tool),
    }


def definitions(*, without_files: bool = False) -> list[dict[str, Any]]:
    """Every function that works on this server. `without_files`: only those that need no file."""
    return [definition(t) for t in registry.all_tools() if not t.missing() and not (without_files and t.takes)]


def short_list(*, without_files: bool = False) -> str:
    """One line a function, for a prompt that has no room for the full schemas."""
    return "\n".join(
        f"- {t.name}: {t.title}. Inputs: {', '.join(t.options.model_json_schema().get('properties', {})) or 'none'}"
        for t in registry.all_tools()
        if not t.missing() and not (without_files and t.takes)
    )


def answer(run: ToolRun) -> dict[str, Any]:
    """What a model is told came of its call."""
    text = run.text or ""
    out: dict[str, Any] = {"ok": run.status == "done", "note": run.note}
    if run.error:
        out["error"] = run.error
    if text:
        out["text"] = text[:TEXT_FOR_A_MODEL]
        out["text_cut"] = len(text) > TEXT_FOR_A_MODEL
    if run.facts:
        out["facts"] = run.facts
    if run.outputs:
        out["files"] = [
            {"id": f"{run.id}:{n}", "name": f["name"], "kind": f["kind"], "size": f["size"]}
            for n, f in enumerate(run.outputs)
        ]
    return out


async def call(
    session: AsyncSession,
    services: Services,
    business_id: uuid.UUID,
    name: str,
    arguments: dict[str, Any] | None,
    *,
    agent: str,
    for_user: uuid.UUID | None = None,
) -> dict[str, Any]:
    """The AI calls a function. Never raises for a bad call: the answer says what was wrong, so the model can put it
    right and try again."""
    tool = registry.get(name)
    if tool is None:
        return {"ok": False, "error": f"There is no function called {name!r}."}
    arguments = dict(arguments or {})
    refs = arguments.pop("files", None) or []
    try:
        if not isinstance(refs, list) or not all(isinstance(r, str) for r in refs):
            raise ValidationFailed("files: must be a list of file ids.")
        files = await service.earlier(session, services, business_id, refs)
        run = await service.use(
            session, services, business_id, tool, arguments, files, service.Who("ai", for_user, agent), wait=True
        )
    except AppError as exc:
        return {"ok": False, "error": exc.detail}
    return answer(run)
