"""Every file stored for a business is under a known prefix with its id, so all of them can be removed together."""

from __future__ import annotations

import ast
import re
import uuid
from pathlib import Path
from typing import Any

from projectx.services import Services
from projectx.spine import files

SRC = Path(__file__).resolve().parents[1] / "src" / "projectx"
BUSINESS = re.compile(r"\{(?:[\w.]*\.)?business(?:_id|\.id)\}")
# Writes a file back under the key it was read from (a picture fitted to a platform's size).
REWRITES = {("modules/gtm/channels/publisher.py", "item['key']")}


def _template(node: ast.JoinedStr) -> str:
    out = ""
    for part in node.values:
        if isinstance(part, ast.Constant):
            out += str(part.value)
        elif isinstance(part, ast.FormattedValue):
            out += "{" + ast.unparse(part.value) + "}"
    return BUSINESS.sub("{b}", out)


def _key_functions() -> dict[str, ast.JoinedStr]:
    """Small functions that only build a key, such as `invoice_pdf.key(business_id, invoice_id)`, by the name they
    are called with from another module."""
    found: dict[str, ast.JoinedStr] = {}
    for path in SRC.rglob("*.py"):
        for fn in ast.parse(path.read_text()).body:
            if isinstance(fn, ast.FunctionDef):
                body = [n for n in fn.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
                if len(body) == 1 and isinstance(body[0], ast.Return) and isinstance(body[0].value, ast.JoinedStr):
                    found[f"{path.stem}.{fn.name}"] = body[0].value
    return found


def _key_templates() -> list[tuple[str, str]]:
    """Every key passed to `blobs.put`, as a template with the business written as {b}."""
    found: list[tuple[str, str]] = []
    builders = _key_functions()

    def built(node: ast.expr | None) -> ast.expr | None:
        if isinstance(node, ast.Call) and ast.unparse(node.func) in builders:
            return builders[ast.unparse(node.func)]
        return node

    for path in SRC.rglob("*.py"):
        rel = str(path.relative_to(SRC))
        tree = ast.parse(path.read_text())
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            assigned = {
                t.id: built(n.value)
                for n in ast.walk(fn)
                if isinstance(n, ast.Assign) and isinstance(built(n.value), ast.JoinedStr)
                for t in n.targets
                if isinstance(t, ast.Name)
            }
            for call in ast.walk(fn):
                if not (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "put"
                    and ast.unparse(call.func.value).endswith("blobs")
                ):
                    continue
                arg = call.args[0]
                if (rel, ast.unparse(arg)) in REWRITES:
                    continue
                value = assigned.get(arg.id) if isinstance(arg, ast.Name) else built(arg)
                assert isinstance(value, ast.JoinedStr), f"{rel}: can't tell where {ast.unparse(arg)} is stored"
                found.append((rel, _template(value)))
    return found


def test_every_stored_file_is_under_a_known_prefix() -> None:
    templates = _key_templates()
    assert len(templates) >= 10
    assert ("modules/finance/service.py", "invoices/{b}/{invoice_id}.pdf") in templates
    known = (*files.PREFIXES, *files.PLATFORM)
    for rel, key in templates:
        assert key.startswith(known), f"{rel} stores {key!r}: add its prefix to spine/files.py (with the business id)"
        if not key.startswith(files.PLATFORM):
            assert "{b}" in key, f"{rel} stores {key!r} without the business id"


async def test_purge_removes_one_business_s_files_and_no_one_else_s(
    services: Services, business: dict[str, Any]
) -> None:
    mine, other = uuid.UUID(business["id"]), uuid.uuid4()
    for b in (mine, other):
        for prefix in files.prefixes(b):
            await services.blobs.put(f"{prefix}x/file.bin", b"x", "application/octet-stream")
    await services.blobs.put(f"own-models/task/{mine}/train.jsonl", b"x", "application/jsonl")
    assert await files.purge(services, mine) == len(files.PREFIXES)
    assert await files.purge(services, mine) == 0
    for prefix in files.prefixes(other):
        assert await services.blobs.get(f"{prefix}x/file.bin") == (b"x", "application/octet-stream")
    assert await services.blobs.get(f"own-models/task/{mine}/train.jsonl")
