"""ZIP files: make one, open one, look inside one. Python's own library; opening is done carefully, because a ZIP can
be made to unpack into something enormous."""

from __future__ import annotations

import io
import zipfile

from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.engines import PYTHON
from projectx.spine.toolbox.registry import InFile, Job, NoOptions, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import plural, size

MAX_FILES = 300
MAX_UNPACKED = 500 * kinds.MB


def _open(f: InFile) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(f.path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ToolError(f"“{f.name}” could not be opened as a ZIP file.") from exc


def _members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    members = [m for m in archive.infolist() if not m.is_dir()]
    if any(m.flag_bits & 0x1 for m in members):
        raise ToolError("This ZIP is locked with a password, so it can't be opened here.")
    if sum(m.file_size for m in members) > MAX_UNPACKED:
        raise ToolError(f"This ZIP unpacks to more than {MAX_UNPACKED // kinds.MB} MB, which is too much to open here.")
    return members


class ZipIn(Options):
    name: str = opt("files", "Name of the ZIP", max_length=80)


@tool(
    "zip.make",
    title="Put files into one ZIP",
    blurb="Several files become one smaller file that is easy to send.",
    engine=PYTHON,
    takes=kinds.ANY,
    files=(1, 100),
    options=ZipIn,
    seconds=120,
    keywords=("compress", "archive", "zip files", "bundle"),
)
def make(job: Job, o: ZipIn) -> Out:
    buffer = io.BytesIO()
    seen: set[str] = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for f in job.files:
            name, n = f.name, 1
            while name in seen:
                n += 1
                name = f"{f.stem} ({n}).{f.name.rsplit('.', 1)[-1]}" if "." in f.name else f"{f.name} ({n})"
            seen.add(name)
            archive.write(f.path, name)
    job.save(f"{kinds.safe_name(o.name, 'files')}.zip", buffer.getvalue())
    return Out(note=f"{plural(len(job.files), 'file')} in a ZIP of {size(len(buffer.getvalue()))}.")


@tool(
    "zip.open",
    title="Open a ZIP",
    blurb="Takes the files out of a ZIP, here, without installing anything.",
    engine=PYTHON,
    takes=("zip",),
    gives="files",
    seconds=120,
    keywords=("unzip", "extract", "decompress", "unpack"),
)
def open_zip(job: Job, o: NoOptions) -> Out:
    with _open(job.one) as archive:
        members = _members(archive)
        if len(members) > MAX_FILES:
            raise ToolError(f"This ZIP holds {len(members)} files. The most to open at once is {MAX_FILES}.")
        total = 0
        for member in members:
            # A folder inside becomes part of the name; nothing is ever written outside our own folder.
            flat = " - ".join(p for p in member.filename.replace("\\", "/").split("/") if p not in ("", ".", ".."))
            with archive.open(member) as source:
                data = source.read(MAX_UNPACKED - total + 1)
            total += len(data)
            if total > MAX_UNPACKED:
                raise ToolError("This ZIP unpacks to far more than it says. It was not opened.")
            job.save(flat or "file", data)
    return Out(note=f"{plural(len(members), 'file')} taken out, {size(total)} in all.")


@tool(
    "zip.look",
    title="See what is in a ZIP",
    blurb="Lists the files inside a ZIP and how big each is, without opening it.",
    engine=PYTHON,
    takes=("zip",),
    gives="facts",
    keywords=("list zip", "contents", "peek"),
)
def look(job: Job, o: NoOptions) -> Out:
    with _open(job.one) as archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
    rows = [{"file": m.filename, "size": size(m.file_size)} for m in members[:500]]
    total = sum(m.file_size for m in members)
    return Out(
        note=f"{plural(len(members), 'file')}, {size(total)} when opened.",
        data={"files": rows, "locked": any(m.flag_bits & 0x1 for m in members)},
    )
