"""Pictures, carousels, PDF documents and short videos for posts, drawn in code from the brand's colours and words.

This is the free default way: no image model, no stock photos, nothing to pay. The words come from the post itself,
so a picture can't claim something the checks haven't read. A business can always attach its own photos instead.
"""

from __future__ import annotations

import asyncio
import functools
import hashlib
import io
import re
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import ValidationFailed
from projectx.modules.gtm.models import Asset, BrandBook
from projectx.services import Services
from projectx.spine import look
from projectx.spine.tenancy.models import Business

FONTS = Path(__file__).parent / "fonts"
DEFAULT_COLOUR = look.INK
PAPER, INK = (250, 250, 248), (20, 20, 22)

# Pixels per format. Tall formats keep the top and bottom clear: the apps put their own buttons there.
SIZES = {
    "feed_image": (1080, 1350),
    "carousel": (1080, 1350),
    "doc_carousel": (1080, 1350),
    "pin": (1000, 1500),
    "story": (1080, 1920),
    "photo_post": (1080, 1920),
    "vertical_video": (1080, 1920),
}
SINGLE = {"feed_image", "pin", "story"}
VIDEO = {"vertical_video"}
SECONDS_PER_SLIDE = 3.5
FADE = 0.4
VIDEO_TIMEOUT_S = 180

# Inter has no letters for these; Google's Noto fonts do (installed in the Docker image).
SCRIPTS = (
    (0x0900, 0x097F, "Devanagari"),
    (0x0980, 0x09FF, "Bengali"),
    (0x0A00, 0x0A7F, "Gurmukhi"),
    (0x0A80, 0x0AFF, "Gujarati"),
    (0x0B00, 0x0B7F, "Oriya"),
    (0x0B80, 0x0BFF, "Tamil"),
    (0x0C00, 0x0C7F, "Telugu"),
    (0x0C80, 0x0CFF, "Kannada"),
    (0x0D00, 0x0D7F, "Malayalam"),
    (0x0E00, 0x0E7F, "Thai"),
)
NOTO_DIRS = ("/usr/share/fonts/truetype/noto", "/usr/share/fonts/noto", "/Library/Fonts")

_URL = re.compile(r"https?://\S+")
_TAG = re.compile(r"(?<!\w)#\w+")
_EMOJI = re.compile("[\U0001f000-\U0001faff\U00002600-\U000027bf\U00002b00-\U00002bff\U0000fe0f\U0000200d\U000020e3]")


@dataclass(frozen=True)
class Slide:
    heading: str
    body: str = ""

    @property
    def words(self) -> str:
        return f"{self.heading}. {self.body}".strip(". ") if self.body else self.heading


@dataclass(frozen=True)
class Look:
    """A business's colours and name, as used on every picture."""

    name: str
    primary: tuple[int, int, int]


def clean(text: str) -> str:
    """Words fit for a picture: no links, hashtags or emoji (the font has none), single spaces."""
    return re.sub(r"\s+", " ", _EMOJI.sub("", _TAG.sub("", _URL.sub("", text)))).strip(" -\u2013\u2014:\n")


# ------------------------------------------------------------------ colours


def _rgb(value: str) -> tuple[int, int, int]:
    h = value.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        h = DEFAULT_COLOUR.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _luminance(c: tuple[int, int, int]) -> float:
    def part(v: int) -> float:
        x = v / 255
        return x / 12.92 if x <= 0.03928 else float(((x + 0.055) / 1.055) ** 2.4)

    return 0.2126 * part(c[0]) + 0.7152 * part(c[1]) + 0.0722 * part(c[2])


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def readable(colour: tuple[int, int, int], back: tuple[int, int, int], least: float = 4.5) -> tuple[int, int, int]:
    """The brand colour, darkened just enough to be read on the given background."""
    while contrast(colour, back) < least and max(colour) > 0:
        colour = (int(colour[0] * 0.92), int(colour[1] * 0.92), int(colour[2] * 0.92))
    return colour


def cover_colours(colour: tuple[int, int, int]) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """(background, letters) for a page in the brand colour: dark letters where they read well, else white ones on the
    colour, darkened a touch if it is a mid-tone."""
    white = (255, 255, 255)
    dark = contrast(colour, INK)
    if dark >= 4.5 and dark >= contrast(colour, white):
        return colour, INK
    return readable(colour, white), white


def look_of(business: Business, book: BrandBook | None) -> Look:
    colours = ((book.visual or {}).get("colors") or []) if book else []
    main = next((c for c in colours if c.get("role") == "primary"), colours[0] if colours else {})
    return Look(business.name, _rgb(str(main.get("hex") or DEFAULT_COLOUR)))


# ------------------------------------------------------------------ letters


@functools.lru_cache(maxsize=256)
def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


@functools.lru_cache(maxsize=64)
def _noto(script: str, bold: bool) -> str | None:
    for folder in NOTO_DIRS:
        for weight in ("Bold", "Regular") if bold else ("Medium", "Regular"):
            path = Path(folder) / f"NotoSans{script}-{weight}.ttf"
            if path.exists():
                return str(path)
    return None


def _script_of(ch: str) -> str | None:
    code = ord(ch)
    if code < 0x0530 or 0x1E00 <= code <= 0x22FF:
        return None  # Latin, Greek, Cyrillic, punctuation, currency: Inter
    for first, last, name in SCRIPTS:
        if first <= code <= last:
            return name
    return "?"


def _runs(text: str, size: int, bold: bool) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """The text cut into pieces that one font can draw (an English name inside a Hindi sentence needs two)."""
    base = str(FONTS / ("InterDisplay-Bold.ttf" if bold else "Inter-Medium.ttf"))
    runs: list[tuple[str, str]] = []
    for ch in text:
        script = _script_of(ch)
        path = _noto(script, bold) if script else base
        if path is None:
            raise ValidationFailed("There is no font on this server for this language, so the picture can't be drawn")
        if runs and (runs[-1][1] == path or (ch == " ")):
            runs[-1] = (runs[-1][0] + ch, runs[-1][1])
        else:
            runs.append((ch, path))
    return [(part, _font(path, size)) for part, path in runs]


def _width(text: str, size: int, bold: bool) -> float:
    return sum(font.getlength(part) for part, font in _runs(text, size, bold))


def _wrap(text: str, size: int, bold: bool, width: int) -> list[str] | None:
    """Lines that fit the width, or None when a single word is wider than the whole line."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        if _width(word, size, bold) > width:
            return None
        candidate = f"{line} {word}".strip()
        if _width(candidate, size, bold) <= width:
            line = candidate
        else:
            lines.append(line)
            line = word
    return [*lines, line] if line else lines


def _fit(
    text: str, bold: bool, width: int, height: int, largest: int, smallest: int, leading: float
) -> tuple[list[str], int]:
    """The biggest size at which the text fits the box; at the smallest size the end is cut with an ellipsis."""
    for size in range(largest, smallest - 1, -4):
        lines = _wrap(text, size, bold, width)
        if lines is not None and len(lines) * size * leading <= height:
            return lines, size
    words = text.split()
    while words:
        words = words[:-1]
        lines = _wrap(" ".join(words).rstrip(",;:.") + "…", smallest, bold, width)
        if lines is not None and len(lines) * smallest * leading <= height:
            return lines, smallest
    raise ValidationFailed("The words don't fit on a picture")


def _write(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    size: int,
    at: tuple[int, int],
    bold: bool,
    fill: tuple[int, int, int],
    leading: float,
) -> int:
    x, y = at
    for line in lines:
        cursor = float(x)
        for part, font in _runs(line, size, bold):
            draw.text((cursor, y + size * 0.95), part, font=font, fill=fill, anchor="ls")
            cursor += font.getlength(part)
        y += round(size * leading)
    return y


# ------------------------------------------------------------------ drawing


def draw_slide(slide: Slide, look: Look, size: tuple[int, int], *, index: int = 0, count: int = 1) -> Image.Image:
    """One picture. The first and last of a set are in the brand colour, the ones between on paper white."""
    width, height = size
    cover = index == 0 or index == count - 1
    back, ink = cover_colours(look.primary) if cover else (PAPER, INK)
    accent = ink if cover else readable(look.primary, back)
    image = Image.new("RGB", size, back)
    draw = ImageDraw.Draw(image)
    margin = round(width * 0.085)
    tall = height / width > 1.6
    top, bottom = (round(height * 0.14), round(height * 0.20)) if tall else (margin, margin)
    box = width - 2 * margin

    draw.rounded_rectangle((margin, top, margin + 72, top + 10), 5, fill=accent)
    small = round(width * 0.030)
    foot = height - bottom - small
    name, name_size = _fit(clean(look.name) or "Us", False, round(box * 0.7), round(small * 1.5), small, 16, 1.2)
    _write(draw, name[:1], name_size, (margin, foot), False, accent, 1.2)
    if count > 1:
        page = f"{index + 1}/{count}"
        _write(draw, [page], small, (round(width - margin - _width(page, small, False)), foot), False, accent, 1.2)

    area_top, area_bottom = top + 60, foot - 50
    space = area_bottom - area_top
    heading, body = clean(slide.heading), clean(slide.body)
    big = round(width * (0.115 if cover else 0.085))
    heading_room = space if not body else round(space * 0.6)
    h_lines, h_size = _fit(heading, True, box, heading_room, big, 40, 1.12)
    h_height = round(len(h_lines) * h_size * 1.12)
    gap = round(h_size * 0.5) if body else 0
    b_lines: list[str] = []
    b_size = 0
    if body:
        b_lines, b_size = _fit(body, False, box, space - h_height - gap, round(width * 0.046), 28, 1.42)
    block = h_height + gap + round(len(b_lines) * b_size * 1.42)
    y = area_top + max((space - block) // 2, 0)
    y = _write(draw, h_lines, h_size, (margin, y), True, ink, 1.12)
    if b_lines:
        soft = tuple(round(i * 0.82 + b * 0.18) for i, b in zip(ink, back, strict=True))
        _write(draw, b_lines, b_size, (margin, y + gap), False, (soft[0], soft[1], soft[2]), 1.42)
    return image


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def _pdf(pages: list[Image.Image]) -> bytes:
    out = io.BytesIO()
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=144, quality=92)
    return out.getvalue()


def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


async def _video(frames: list[bytes]) -> bytes:
    """The slides as a vertical MP4 with soft cuts and a silent sound track (some apps refuse files without one)."""
    binary = ffmpeg_path()
    if binary is None:
        raise ValidationFailed("This server has no ffmpeg, so videos can't be made here")
    with tempfile.TemporaryDirectory(prefix="px-video-") as folder:
        args = [binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
        for i, data in enumerate(frames):
            path = Path(folder) / f"{i}.png"
            await asyncio.to_thread(path.write_bytes, data)
            args += ["-loop", "1", "-framerate", "30", "-t", str(SECONDS_PER_SLIDE), "-i", str(path)]
        args += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
        chain, last = [], "0:v"
        for i in range(1, len(frames)):
            offset = round(i * (SECONDS_PER_SLIDE - FADE), 3)
            chain.append(f"[{last}][{i}:v]xfade=transition=fade:duration={FADE}:offset={offset}[x{i}]")
            last = f"x{i}"
        chain.append(f"[{last}]format=yuv420p[out]")
        target = Path(folder) / "out.mp4"
        args += ["-filter_complex", ";".join(chain), "-map", "[out]", "-map", f"{len(frames)}:a"]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", "-c:a", "aac", "-b:a", "96k"]
        args += ["-shortest", "-movflags", "+faststart", str(target)]
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
        )
        try:
            _, errors = await asyncio.wait_for(process.communicate(), VIDEO_TIMEOUT_S)
        except BaseException as exc:  # timed out or the job was cancelled: don't leave it running
            process.kill()
            await process.wait()
            if isinstance(exc, TimeoutError):
                raise ValidationFailed("Making the video took too long") from exc
            raise
        if process.returncode != 0:
            raise ValidationFailed(f"The video couldn't be made: {errors.decode(errors='replace')[-300:]}")
        return await asyncio.to_thread(target.read_bytes)


# ------------------------------------------------------------------ from a post to its files


def slides_for(
    fmt: str, *, title: str, text: str, parts: list[str] | None = None, slides: list[Slide] | None = None
) -> list[Slide]:
    """The words for each picture. What the writer planned wins; otherwise the post is cut into readable pieces."""
    planned = [s for s in (slides or []) if clean(s.heading)]
    if not planned:
        pieces = [clean(p) for p in [*re.split(r"\n+", text), *(parts or [])]]
        pieces = list(dict.fromkeys(p for p in pieces if len(p) > 2))
        heading = clean(title) or (pieces[0] if pieces else "")
        planned = [Slide(heading), *(Slide(p) for p in pieces if p != heading)]
    planned = [s for s in planned if clean(s.heading)]
    if not planned:
        raise ValidationFailed("The post has no words to put on a picture")
    return planned[:1] if fmt in SINGLE else planned[:8]


async def make(
    services: Services, business_id: uuid.UUID, look: Look, fmt: str, slides: list[Slide]
) -> list[dict[str, Any]]:
    """Draw the files for one format and store them. Returns a post's media; `register` adds them to the library."""
    size = SIZES[fmt]

    async def keep(
        data: bytes, kind: str, mime: str, ext: str, words: str, seconds: float | None = None
    ) -> dict[str, Any]:
        # Named after what is drawn, so running the job again overwrites the same files instead of adding more.
        drawn = f"{look}|{size}|{ext}|{[(s.heading, s.body) for s in slides]}|{words}"
        key = f"{business_id}/made/{hashlib.sha256(drawn.encode()).hexdigest()[:40]}.{ext}"
        await services.blobs.put(key, data, mime)
        item: dict[str, Any] = {"key": key, "kind": kind, "alt_text": words[:500], "made": True, "words": words}
        item |= {"mime": mime, "size_bytes": len(data), "width": size[0], "height": size[1]}
        return item | ({"duration_s": round(seconds, 2)} if seconds else {})

    def draw_all() -> list[Image.Image]:
        return [draw_slide(s, look, size, index=i, count=len(slides)) for i, s in enumerate(slides)]

    pictures = await asyncio.to_thread(draw_all)
    words = "\n".join(s.words for s in slides)
    if fmt == "doc_carousel":
        return [await keep(await asyncio.to_thread(_pdf, pictures), "document", "application/pdf", "pdf", words)]
    frames = [await asyncio.to_thread(_png, p) for p in pictures]
    if fmt in VIDEO:
        seconds = len(frames) * (SECONDS_PER_SLIDE - FADE) + FADE
        return [await keep(await _video(frames), "video", "video/mp4", "mp4", words, seconds)]
    return [await keep(d, "image", "image/png", "png", s.words) for s, d in zip(slides, frames, strict=True)]


async def register(session: AsyncSession, business_id: uuid.UUID, media: list[dict[str, Any]]) -> None:
    """Put made files in the asset library, once each, so they can be found, reused and deleted."""
    for m in {str(m["key"]): m for m in media if m.get("made")}.values():
        known = select(Asset.id).where(Asset.business_id == business_id, Asset.storage_key == m["key"])
        if await session.scalar(known) is not None:
            continue
        session.add(
            Asset(
                business_id=business_id,
                kind=m["kind"],
                name=str(m["words"]).split("\n")[0][:200],
                storage_key=m["key"],
                mime=m["mime"],
                size_bytes=m["size_bytes"],
                width=m["width"],
                height=m["height"],
                duration_s=m.get("duration_s"),
                tags=["made"],
                alt_text=m["alt_text"],
                approved=False,  # it goes out only with a post that was approved
                created_by="pack:gtm.content",
            )
        )
    await session.flush()
