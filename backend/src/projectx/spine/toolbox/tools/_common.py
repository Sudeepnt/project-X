"""What several functions share: reading "1-3, 5" as pages, opening a picture carefully, starting a program."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from projectx.spine.toolbox.registry import InFile, ToolError

if TYPE_CHECKING:
    from PIL import Image

MAX_PIXELS = 80_000_000
FONT = Path(__file__).resolve().parents[3] / "modules" / "gtm" / "content" / "fonts" / "Inter-Medium.ttf"


def pages(spec: str, count: int) -> list[int]:
    """'1-3, 5, 8-' as page numbers counted from 0, in the order written. Blank means every page."""
    spec = spec.replace(" ", "")
    if not spec:
        return list(range(count))
    out: list[int] = []
    for part in spec.split(","):
        if not part:
            continue
        first, dash, last = part.partition("-")
        try:
            a = int(first) if first else 1
            b = (int(last) if last else count) if dash else a
        except ValueError:
            raise ToolError(f"“{part}” is not a page or a range of pages. Write them like 1-3, 5.") from None
        if a < 1 or b < 1 or a > count or b > count:
            raise ToolError(f"This file has {count} page{'s' if count != 1 else ''}; “{part}” is outside that.")
        out.extend(range(a - 1, b) if a <= b else range(a - 1, b - 2, -1))
    if not out:
        raise ToolError("No pages were named.")
    return out


def size(n: int) -> str:
    if n < 1024:
        return f"{n} bytes"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n / 1024 / 1024:.1f} MB"


def smaller(before: int, after: int) -> str:
    if after >= before:
        return "It was already as small as it gets."
    return f"{size(before)} is now {size(after)}: {round(100 * (before - after) / before)}% smaller."


def picture(f: InFile) -> Image.Image:
    """Open a picture the right way up, refusing one made to fill the memory."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        im = Image.open(f.path)
        im.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise ToolError(f"“{f.name}” could not be opened as a picture.") from exc
    turned = ImageOps.exif_transpose(im)
    return turned if turned is not None else im


def program(args: list[str], *, seconds: int, cwd: Path | None = None) -> subprocess.CompletedProcess[bytes]:
    """Start a program that is on this machine and wait for it. Its own words go to our log, not to the person."""
    try:
        done = subprocess.run(args, capture_output=True, timeout=seconds, check=False, cwd=cwd)  # noqa: S603
    except subprocess.TimeoutExpired:
        raise ToolError("This took too long and was stopped. Try a smaller file.") from None
    except FileNotFoundError:
        raise ToolError("This tool is not set up on this server yet.") from None
    return done


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"
