"""The process a function runs in when it opens a file from outside: `python -m projectx.spine.toolbox.child <folder>`.

It is given a folder and nothing else: no secrets, no database, no settings. `job.json` says which function, with
which options, on which files in `in/`. Results go to `out/` and `result.json`. Limits on time, memory and file size
are set before anything is opened, and are inherited by any program the function starts.

This file is also the contract for a function written in another language: read `job.json`, write `out/` and
`result.json`. See docs/TOOLBOX.md.
"""

from __future__ import annotations

import json
import os
import resource
import sys
import traceback
from pathlib import Path
from typing import Any


def _limits(limits: dict[str, int]) -> None:
    cpu = int(limits.get("seconds", 60))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if size := int(limits.get("file_bytes", 0)):
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))
    if memory := int(limits.get("memory_bytes", 0)):
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))


def run(folder: Path) -> dict[str, Any]:
    job = json.loads((folder / "job.json").read_text())
    _limits(job.get("limits") or {})
    os.environ["TMPDIR"] = str(folder / "tmp")
    (folder / "tmp").mkdir(exist_ok=True)

    from projectx.spine.toolbox import registry

    tool = registry.get(job["tool"])
    if tool is None:
        return {"ok": False, "error": "This tool is not on this server."}
    options = tool.options.model_validate(job.get("options") or {})
    files = [registry.InFile(f["name"], f["kind"], folder / "in" / f["stored"]) for f in job.get("files") or []]
    work = registry.Job(files=files, out=folder / "out")
    try:
        out = tool.fn(work, options)
    except registry.ToolError as exc:
        return {"ok": False, "error": str(exc)}
    except MemoryError:
        return {"ok": False, "error": "This file is too big to work on here."}
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return {"ok": False, "error": None}
    return {"ok": True, "note": out.note, "text": out.text, "data": out.data, "files": work.saved}


def main() -> int:
    folder = Path(sys.argv[1]).resolve()
    try:
        result = run(folder)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        result = {"ok": False, "error": None}
    (folder / "result.json").write_text(json.dumps(result, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
