"""The one list of functions. A function is registered once and is then on the page, callable by the AI and by code.

A function is a plain Python function that takes a `Job` (the files it was given, a folder to put results in) and its
own options, already checked, and returns an `Out`. It does not know who called it, where files are kept or which
business it works for; `runner.py` and `service.py` see to that.

Adding one: write it in `tools/`, decorate it with `@tool`. Its options are a pydantic model whose fields carry a
`title` (the label a person sees) and a `description` (the hint, and what the AI reads). The page draws the form from
that, so a new function needs no screen work. Change what a function does and its `version` goes up.
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.engines import Engine

GROUPS: dict[str, str] = {
    "pdf": "PDF",
    "pictures": "Pictures",
    "documents": "Documents",
    "tables": "Spreadsheets and data",
    "text": "Text",
    "codes": "QR codes and links",
    "numbers": "Numbers and dates",
    "media": "Video and sound",
    "archives": "ZIP files",
}

KEY = re.compile(r"^[a-z]+\.[a-z_]+$")


class Options(BaseModel):
    """What every function's options have in common: nothing unknown is accepted."""

    model_config = ConfigDict(extra="forbid")


class NoOptions(Options):
    pass


def opt(
    default: Any,
    title: str,
    hint: str = "",
    *,
    secret: bool = False,
    long: bool = False,
    when: dict[str, Any] | None = None,
    **limits: Any,
) -> Any:
    """One option of a function. `title` is the label a person sees, `hint` the line under it (the AI reads both).
    `secret`: never kept or shown back. `long`: a box of several lines. `when`: only asked while another option has
    this value, e.g. {"into": "ranges"}."""
    extra: dict[str, Any] = {}
    if secret:
        extra["secret"] = True
    if long:
        extra["long"] = True
    if when:
        extra["when"] = when
    return Field(default, title=title, description=hint or None, json_schema_extra=extra or None, **limits)


class ToolError(Exception):
    """Something the person can understand and usually fix: 'This PDF is locked with a password.'"""


@dataclass(frozen=True, slots=True)
class InFile:
    name: str
    kind: str
    path: Path

    def read(self) -> bytes:
        return self.path.read_bytes()

    @property
    def stem(self) -> str:
        return self.name.rsplit(".", 1)[0] if "." in self.name else self.name


@dataclass
class Job:
    files: list[InFile]
    out: Path
    saved: list[str] = field(default_factory=list)

    def place(self, name: str) -> Path:
        """Where a result called `name` goes. For programs that write the file themselves; `save` for bytes."""
        clean = kinds.safe_name(name, "result")
        stem, dot, ext = clean.rpartition(".")
        n = 1
        while clean in self.saved:
            n += 1
            clean = f"{stem} ({n}).{ext}" if dot else f"{clean} ({n})"
        self.saved.append(clean)
        return self.out / clean

    def save(self, name: str, data: bytes) -> None:
        self.place(name).write_bytes(data)

    @property
    def one(self) -> InFile:
        return self.files[0]


@dataclass
class Out:
    note: str = ""  # one plain sentence on what happened: "3 files joined, 12 pages"
    text: str | None = None  # an answer that is words
    data: dict[str, Any] | None = None  # an answer that is facts


Fn = Callable[[Job, Any], Out]


@dataclass(frozen=True, slots=True)
class Tool:
    key: str
    group: str
    title: str
    blurb: str
    options: type[Options]
    fn: Fn
    engine: Engine
    takes: tuple[str, ...] = ()  # the kinds of file it accepts; empty: it needs no file
    files: tuple[int, int] = (0, 0)  # the fewest and the most files
    gives: str = "file"  # file | files | text | facts: what to expect back
    also: tuple[Engine, ...] = ()  # other libraries it leans on
    seconds: int = 60  # how long it may run
    version: int = 1
    keywords: tuple[str, ...] = ()
    changes_nothing_outside: bool = True  # reads its inputs, writes its outputs, touches nothing else

    @property
    def needs_file(self) -> bool:
        return bool(self.takes)

    @property
    def in_process(self) -> bool:
        """No file from outside to open and no program to start: safe and quick enough to run where we are."""
        return not self.takes and not self.programs

    @property
    def programs(self) -> tuple[str, ...]:
        return tuple(e.program for e in (self.engine, *self.also) if e.program)

    @property
    def name(self) -> str:
        """The name the AI calls it by: models take letters, digits and underscores."""
        return self.key.replace(".", "_")

    def missing(self) -> list[str]:
        return [p for p in self.programs if shutil.which(p) is None]


_TOOLS: dict[str, Tool] = {}
_loaded = False


def tool(
    key: str,
    *,
    title: str,
    blurb: str,
    engine: Engine,
    options: type[Options] = NoOptions,
    takes: tuple[str, ...] = (),
    files: tuple[int, int] | None = None,
    gives: str = "file",
    also: tuple[Engine, ...] = (),
    seconds: int = 60,
    version: int = 1,
    keywords: tuple[str, ...] = (),
) -> Callable[[Fn], Fn]:
    if not KEY.match(key):
        raise ValueError(f"toolbox: {key!r} is not <group>.<name>")
    group = key.split(".", 1)[0]
    group = {"picture": "pictures", "doc": "documents", "table": "tables", "data": "tables", "code": "codes",
             "link": "codes", "number": "numbers", "date": "numbers", "zip": "archives"}.get(group, group)  # fmt: skip
    if group not in GROUPS:
        raise ValueError(f"toolbox: {key!r} is in no known group")
    if gives not in ("file", "files", "text", "facts"):
        raise ValueError(f"toolbox: {key!r} gives {gives!r}")

    def wrap(fn: Fn) -> Fn:
        if key in _TOOLS:
            raise ValueError(f"toolbox: {key!r} is registered twice")
        _TOOLS[key] = Tool(
            key=key, group=group, title=title, blurb=blurb, options=options, fn=fn, engine=engine, takes=takes,
            files=files if files is not None else ((1, 1) if takes else (0, 0)), gives=gives, also=also,
            seconds=seconds, version=version, keywords=keywords,
        )  # fmt: skip
        return fn

    return wrap


def load() -> None:
    global _loaded
    if not _loaded:
        _loaded = True
        import projectx.spine.toolbox.tools  # noqa: F401 - importing registers them


def all_tools() -> list[Tool]:
    load()
    order = list(GROUPS)
    # Within a group, in the order they are written in `tools/`: the ones people reach for most come first.
    return sorted(_TOOLS.values(), key=lambda t: order.index(t.group))


def get(key: str) -> Tool | None:
    load()
    return _TOOLS.get(key) or next((t for t in _TOOLS.values() if t.name == key), None)
