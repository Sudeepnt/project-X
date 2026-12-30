"""Runs one function on some files and hands back what it made. Knows nothing of businesses, people or storage.

A function that needs no file runs here, in a thread. One that opens a file from outside, or starts a program, runs in
a process of its own (`child.py`) with a clean environment, limits, and the network switched off where the machine
lets an ordinary process do that. A crash, a hang or a file made to blow up memory ends that process, not ours.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import structlog
from pydantic import ValidationError

import projectx
from projectx.kernel.errors import ValidationFailed
from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.registry import InFile, Job, Options, Tool, ToolError

log = structlog.get_logger("toolbox")

PACKAGES = str(Path(projectx.__file__).resolve().parent.parent)  # where the child finds our code
MAX_FILES_OUT = 300
MAX_BYTES_OUT = 600 * kinds.MB
MAX_BYTES_IN = 400 * kinds.MB
MAX_TEXT = 2_000_000  # characters of a text answer
MEMORY = 4 * 1024 * kinds.MB
AT_ONCE = 2  # processes at a time in one API or worker process, so a burst can't take the machine
CRASHED = "This file could not be worked on. It may be damaged, or of a kind this tool can't open."
TOO_SLOW = "This took too long and was stopped. Try a smaller file, or fewer at once."


@dataclass(frozen=True, slots=True)
class Given:
    name: str
    data: bytes
    kind: str


@dataclass(frozen=True, slots=True)
class Made:
    name: str
    kind: str
    data: bytes


@dataclass
class Result:
    ok: bool
    note: str = ""
    text: str | None = None
    data: dict[str, Any] | None = None
    files: list[Made] = field(default_factory=list)
    error: str | None = None
    took_ms: int = 0


def given(name: str, data: bytes) -> Given:
    """A file somebody handed us, named safely and told from its bytes. Refuses what the toolbox doesn't know."""
    clean = kinds.safe_name(name)
    if not data:
        raise ValidationFailed(f"“{clean}” is empty.")
    kind = kinds.kind_of(clean, data)
    if kind is None:
        raise ValidationFailed(f"“{clean}” is not a kind of file the toolbox can open.")
    if len(data) > kinds.limit_for(kind):
        raise ValidationFailed(
            f"“{clean}” is too big. The most for this kind is {kinds.limit_for(kind) // kinds.MB} MB."
        )
    return Given(clean, data, kind)


def _n(value: Any) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)


def _plain(tool: Tool, exc: ValidationError) -> str:
    """The first thing wrong with the options, in words a person can act on, naming the option as the screen does
    (and, in brackets, as a program or a model names it)."""
    first = exc.errors()[0]
    name = str(first["loc"][0]) if first.get("loc") else ""
    prop = tool.options.model_json_schema().get("properties", {}).get(name, {})
    label = f"“{prop.get('title') or name}” ({name})" if name else "An option"
    kind, limit = str(first.get("type", "")), first.get("ctx") or {}
    if kind == "extra_forbidden":
        return f"There is no option called “{name}” for this tool."
    if kind == "missing":
        return f"{label} is needed."
    if kind == "string_too_short":
        return f"{label} needs at least {limit.get('min_length')} characters."
    if kind == "string_too_long":
        return f"{label} is too long: {limit.get('max_length'):,} characters at most."
    if kind in ("greater_than_equal", "greater_than", "less_than_equal", "less_than"):
        words = {
            "greater_than_equal": "or more",
            "greater_than": "at least a little more than",
            "less_than_equal": "or less",
        }
        if kind == "greater_than":
            return f"{label} must be more than {_n(limit.get('gt'))}."
        if kind == "less_than":
            return f"{label} must be less than {_n(limit.get('lt'))}."
        return f"{label} must be {_n(limit.get('ge', limit.get('le')))} {words[kind]}."
    if kind in ("int_parsing", "float_parsing", "int_type", "float_type", "int_from_float"):
        return f"{label} must be a number."
    if kind in ("literal_error", "enum"):
        return f"{label} must be one of: {limit.get('expected', '')}."
    if kind.startswith(("date_", "datetime_")):
        return f"{label} must be a date, like 2027-01-31."
    if kind == "string_pattern_mismatch":
        return f"{label} is not written the way this tool needs it. {prop.get('description') or ''}".strip()
    if kind in ("bool_parsing", "bool_type"):
        return f"{label} must be yes or no."
    return f"{label} is not right: {str(first.get('msg', '')).removeprefix('Value error, ')}."


def check(tool: Tool, options: dict[str, Any] | None, files: list[Given]) -> Options:
    """The options as the function wants them, or a sentence saying what is wrong with them or with the files."""
    if missing := tool.missing():
        raise ValidationFailed(f"“{tool.title}” is not set up on this server yet (it needs {', '.join(missing)}).")
    low, high = tool.files
    if not low <= len(files) <= high:
        if not high:
            raise ValidationFailed(f"“{tool.title}” takes no file.")
        wants = f"{low}" if low == high else f"{low} to {high}"
        raise ValidationFailed(f"“{tool.title}” needs {wants} file{'s' if high > 1 else ''}; it got {len(files)}.")
    if tool.takes != kinds.ANY:
        for f in files:
            if f.kind not in tool.takes:
                raise ValidationFailed(
                    f"“{f.name}” is {kinds.says((f.kind,))}. “{tool.title}” takes {kinds.says(tool.takes)}."
                )
    if sum(len(f.data) for f in files) > MAX_BYTES_IN:
        raise ValidationFailed(f"Together these files are too big. The most at once is {MAX_BYTES_IN // kinds.MB} MB.")
    try:
        return tool.options.model_validate(options or {})
    except ValidationError as exc:
        raise ValidationFailed(_plain(tool, exc)) from exc


@cache
def network_off() -> tuple[str, ...]:
    """The words that start a process with no network at all, where an ordinary process may do that; else nothing."""
    unshare = shutil.which("unshare")
    if unshare is None:
        return ()
    try:
        ok = subprocess.run([unshare, "-rn", "true"], capture_output=True, timeout=5, check=False).returncode == 0  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        ok = False
    return (unshare, "-rn") if ok else ()


def _collect(out: Path, names: list[str]) -> list[Made]:
    made: list[Made] = []
    total = 0
    for name in names[:MAX_FILES_OUT]:
        path = out / kinds.safe_name(name)
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        total += len(data)
        if total > MAX_BYTES_OUT:
            raise ToolError("The result is too big to keep. Try fewer or smaller files.")
        made.append(Made(path.name, kinds.kind_of(path.name, data) or kinds.extension(path.name) or "file", data))
    return made


def _finish(raw: dict[str, Any], out: Path, started: float) -> Result:
    took = int((time.monotonic() - started) * 1000)
    if not raw.get("ok"):
        return Result(ok=False, error=raw.get("error") or CRASHED, took_ms=took)
    try:
        files = _collect(out, list(raw.get("files") or []))
    except ToolError as exc:
        return Result(ok=False, error=str(exc), took_ms=took)
    text = raw.get("text")
    return Result(
        ok=True,
        note=str(raw.get("note") or ""),
        text=text[:MAX_TEXT] if isinstance(text, str) else None,
        data=raw.get("data") if isinstance(raw.get("data"), dict) else None,
        files=files,
        took_ms=took,
    )


def _here(tool: Tool, options: Options, folder: Path, started: float) -> Result:
    work = Job(files=[], out=folder / "out")
    try:
        out = tool.fn(work, options)
    except ToolError as exc:
        return Result(ok=False, error=str(exc), took_ms=int((time.monotonic() - started) * 1000))
    return _finish(
        {"ok": True, "note": out.note, "text": out.text, "data": out.data, "files": work.saved}, work.out, started
    )


def child_env(folder: Path) -> dict[str, str]:
    """All the process is told about the world: where programs are and where it may write. None of our settings,
    keys or addresses, and no proxy to reach the network through."""
    return {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(folder),
        "LANG": "C.UTF-8",
        "PYTHONPATH": PACKAGES,
        "PYTHONDONTWRITEBYTECODE": "1",
        "OMP_NUM_THREADS": "2",
    }


def child_command(folder: Path) -> list[str]:
    return [*network_off(), sys.executable, "-m", "projectx.spine.toolbox.child", str(folder)]


_slots: dict[int, asyncio.Semaphore] = {}


def _slot() -> asyncio.Semaphore:
    loop = id(asyncio.get_running_loop())
    if loop not in _slots:
        _slots[loop] = asyncio.Semaphore(AT_ONCE)
    return _slots[loop]


async def _apart(tool: Tool, options: Options, files: list[Given], folder: Path, started: float) -> Result:
    stored: list[dict[str, str]] = []
    for n, f in enumerate(files):
        name = f"{n:03d}.{f.kind}"
        (folder / "in" / name).write_bytes(f.data)
        stored.append({"name": f.name, "kind": f.kind, "stored": name})
    job = {
        "tool": tool.key,
        "options": json.loads(options.model_dump_json()),
        "files": stored,
        "limits": {"seconds": tool.seconds, "file_bytes": MAX_BYTES_OUT, "memory_bytes": MEMORY},
    }
    (folder / "job.json").write_text(json.dumps(job))
    env, command = child_env(folder), child_command(folder)
    async with _slot():
        proc = await asyncio.create_subprocess_exec(
            *command, cwd=folder, env=env, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE, start_new_session=True,
        )  # fmt: skip
        try:
            _, err = await asyncio.wait_for(proc.communicate(), timeout=tool.seconds + 15)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            await proc.wait()
            return Result(ok=False, error=TOO_SLOW, took_ms=int((time.monotonic() - started) * 1000))
        finally:
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
    result_file = folder / "result.json"
    if not result_file.is_file():
        slow = proc.returncode in (-signal.SIGXCPU, -signal.SIGKILL)
        log.warning("toolbox.died", tool=tool.key, code=proc.returncode, said=err.decode("utf-8", "replace")[-800:])
        return Result(ok=False, error=TOO_SLOW if slow else CRASHED, took_ms=int((time.monotonic() - started) * 1000))
    raw = json.loads(result_file.read_text())
    if not raw.get("ok") and raw.get("error") is None:
        log.warning("toolbox.failed", tool=tool.key, said=err.decode("utf-8", "replace")[-800:])
    return _finish(raw, folder / "out", started)


async def run(tool: Tool, options: Options, files: list[Given]) -> Result:
    """Do it. Never raises for a bad file: the result says what went wrong in words a person can use."""
    started = time.monotonic()
    folder = Path(tempfile.mkdtemp(prefix="px-tool-"))
    try:
        (folder / "in").mkdir()
        (folder / "out").mkdir()
        if tool.in_process:
            return await asyncio.to_thread(_here, tool, options, folder, started)
        return await _apart(tool, options, files, folder, started)
    finally:
        await asyncio.to_thread(shutil.rmtree, folder, True)


def in_files(files: list[Given], folder: Path) -> list[InFile]:
    """For tests of single functions: the files as a function sees them."""
    out = []
    for n, f in enumerate(files):
        path = folder / f"{n:03d}.{f.kind}"
        path.write_bytes(f.data)
        out.append(InFile(f.name, f.kind, path))
    return out
