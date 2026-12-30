"""Video and sound: change the type, make smaller, cut a part, make a GIF, take a still picture. FFmpeg does it, as it
does behind most video sites. It is told to read the one file it was given and nothing else."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.engines import FFMPEG
from projectx.spine.toolbox.registry import InFile, Job, NoOptions, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import plural, program, size, smaller

MEDIA = (*kinds.VIDEO, *kinds.SOUND)
SAFE = ["-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file,pipe", "-y"]
_TIME = re.compile(r"^(?:(\d{1,2}):)?(\d{1,3}):(\d{1,2})(?:\.\d+)?$|^\d+(?:\.\d+)?$")
SOUND_ARGS = {
    "mp3": ["-vn", "-c:a", "libmp3lame", "-q:a", "2"],
    "wav": ["-vn", "-c:a", "pcm_s16le"],
    "m4a": ["-vn", "-c:a", "aac", "-b:a", "160k"],
    "ogg": ["-vn", "-c:a", "libvorbis", "-q:a", "5"],
}
VIDEO_ARGS = {
    "mp4": [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
    ],
    "mov": [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
    ],
    "webm": [
        "-c:v",
        "libvpx-vp9",
        "-crf",
        "34",
        "-b:v",
        "0",
        "-deadline",
        "realtime",
        "-cpu-used",
        "6",
        "-c:a",
        "libopus",
        "-b:a",
        "96k",
    ],
}


def _seconds(value: str, label: str) -> float:
    value = value.strip()
    if not _TIME.match(value):
        raise ToolError(f"“{value}” is not a time. Write {label} like 1:30, or as seconds.")
    total = 0.0
    for part in value.split(":"):
        total = total * 60 + float(part)
    return total


def _ffmpeg(args: list[str], seconds: int) -> None:
    done = program(["ffmpeg", *SAFE, *args], seconds=seconds)
    if done.returncode != 0:
        raise ToolError("This file could not be worked on. It may be damaged, or of a kind this tool can't open.")


def _probe(path: Path) -> dict[str, object]:
    done = program(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-print_format", "json", "-show_format",
         "-show_streams", str(path)],
        seconds=30,
    )  # fmt: skip
    if done.returncode != 0:
        raise ToolError("This file could not be read as video or sound.")
    loaded: dict[str, object] = json.loads(done.stdout or b"{}")
    return loaded


def _is_video(f: InFile) -> bool:
    return f.kind in kinds.VIDEO


class ConvertIn(Options):
    to: Literal["mp4", "webm", "mov", "mp3", "wav", "m4a", "ogg"] = opt(
        "mp4", "Change into", "MP4 plays everywhere. MP3 keeps only the sound."
    )


@tool(
    "media.convert",
    title="Change a video or sound file's type",
    blurb="Any video into MP4, WebM or MOV; any sound into MP3, WAV, M4A or OGG; or the sound out of a video.",
    engine=FFMPEG,
    takes=MEDIA,
    options=ConvertIn,
    seconds=600,
    keywords=("mov to mp4", "video to mp3", "extract audio", "wav to mp3", "convert video"),
)
def convert(job: Job, o: ConvertIn) -> Out:
    f = job.one
    if o.to in VIDEO_ARGS and not _is_video(f):
        raise ToolError(f"“{f.name}” is sound only, so it can't become a video.")
    out = job.place(f"{f.stem}.{o.to}")
    _ffmpeg(["-i", str(f.path), *(VIDEO_ARGS.get(o.to) or SOUND_ARGS[o.to]), str(out)], 570)
    return Out(note=f"Now {kinds.says((o.to,))}, {size(out.stat().st_size)}.")


class ShrinkIn(Options):
    how_small: Literal["good", "smaller", "smallest"] = opt(
        "smaller", "How small", "Good is full HD. Smallest is for sending in a chat."
    )


@tool(
    "media.shrink",
    title="Make a video smaller",
    blurb="The same video in far fewer megabytes, so it can be emailed or uploaded.",
    engine=FFMPEG,
    takes=kinds.VIDEO,
    options=ShrinkIn,
    seconds=600,
    keywords=("compress video", "reduce video size", "too big to send", "whatsapp video"),
)
def shrink(job: Job, o: ShrinkIn) -> Out:
    f = job.one
    crf, height = {"good": ("26", 1080), "smaller": ("29", 720), "smallest": ("33", 480)}[o.how_small]
    out = job.place(f"{f.stem} (smaller).mp4")
    scale = f"scale=-2:'min({height},ih)'"
    _ffmpeg(
        ["-i", str(f.path), "-vf", scale, "-c:v", "libx264", "-preset", "veryfast", "-crf", crf, "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out)],
        570,
    )  # fmt: skip
    before = f.path.stat().st_size
    if out.stat().st_size >= before:
        out.write_bytes(f.read())
        return Out(note="It was already as small as it gets, so it is unchanged.")
    return Out(note=smaller(before, out.stat().st_size))


class CutIn(Options):
    start: str = opt("0:00", "Start at", "Like 0:15, or 1:02:30.", max_length=12)
    end: str = opt(..., "End at", max_length=12)


@tool(
    "media.cut",
    title="Cut a part out of a video or recording",
    blurb="Keeps only the part between two times.",
    engine=FFMPEG,
    takes=MEDIA,
    options=CutIn,
    seconds=600,
    keywords=("trim video", "clip", "cut audio", "shorten"),
)
def cut(job: Job, o: CutIn) -> Out:
    f = job.one
    start, end = _seconds(o.start, "the start"), _seconds(o.end, "the end")
    if end <= start:
        raise ToolError("The end must be later than the start.")
    kind = f.kind if f.kind in VIDEO_ARGS or f.kind in SOUND_ARGS else ("mp4" if _is_video(f) else "mp3")
    out = job.place(f"{f.stem} (part).{kind}")
    _ffmpeg(
        ["-ss", f"{start}", "-to", f"{end}", "-i", str(f.path), *(VIDEO_ARGS.get(kind) or SOUND_ARGS[kind]), str(out)],
        570,
    )
    return Out(note=f"{plural(round(end - start), 'second')} kept, {size(out.stat().st_size)}.")


class GifIn(Options):
    start: str = opt("0:00", "Start at", max_length=12)
    seconds: int = opt(5, "How many seconds", ge=1, le=30)
    width: Literal["320", "480", "640"] = opt("480", "Width, in pixels")


@tool(
    "media.gif",
    title="Video into a GIF",
    blurb="A few seconds of a video as a moving picture that plays anywhere, even in an email.",
    engine=FFMPEG,
    takes=kinds.VIDEO,
    options=GifIn,
    seconds=300,
    keywords=("video to gif", "mp4 to gif", "animated gif"),
)
def gif(job: Job, o: GifIn) -> Out:
    f = job.one
    out = job.place(f"{f.stem}.gif")
    look = (
        f"fps=12,scale={o.width}:-2:flags=lanczos,split[a][b];"
        "[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer"
    )
    _ffmpeg(
        [
            "-ss",
            f"{_seconds(o.start, 'the start')}",
            "-t",
            str(o.seconds),
            "-i",
            str(f.path),
            "-filter_complex",
            look,
            "-an",
            str(out),
        ],
        270,
    )
    return Out(note=f"A GIF of {o.seconds} seconds, {size(out.stat().st_size)}.")


class StillIn(Options):
    at: str = opt("0:01", "At what time", "Like 0:15.", max_length=12)


@tool(
    "media.still",
    title="A still picture from a video",
    blurb="One frame of a video as a JPG, for a thumbnail or a cover.",
    engine=FFMPEG,
    takes=kinds.VIDEO,
    options=StillIn,
    seconds=120,
    keywords=("thumbnail", "screenshot of video", "frame", "cover image"),
)
def still(job: Job, o: StillIn) -> Out:
    f = job.one
    out = job.place(f"{f.stem} (still).jpg")
    _ffmpeg(["-ss", f"{_seconds(o.at, 'the time')}", "-i", str(f.path), "-frames:v", "1", "-q:v", "2", str(out)], 90)
    if not out.is_file() or not out.stat().st_size:
        raise ToolError("The video is shorter than that. Pick an earlier time.")
    return Out(note="One frame, as a JPG.")


@tool(
    "media.info",
    title="What is in this video or sound file",
    blurb="How long it is, its size on screen, and its type.",
    engine=FFMPEG,
    takes=MEDIA,
    gives="facts",
    seconds=60,
    keywords=("duration", "resolution", "length of video", "codec"),
)
def info(job: Job, o: NoOptions) -> Out:
    f = job.one
    probe = _probe(f.path)
    streams = probe.get("streams") or []
    fmt = probe.get("format") or {}
    video = (
        next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"), None)
        if isinstance(streams, list)
        else None
    )
    sound = (
        next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"), None)
        if isinstance(streams, list)
        else None
    )
    length = float(fmt.get("duration") or 0) if isinstance(fmt, dict) else 0.0
    minutes, secs = divmod(round(length), 60)
    data = {
        "file": f.name,
        "type": kinds.WORDS.get(f.kind, f.kind),
        "length": f"{minutes}:{secs:02d}",
        "seconds": round(length, 1),
        "size": size(f.path.stat().st_size),
        "picture": f"{video.get('width')} x {video.get('height')}" if video else None,
        "has_sound": sound is not None,
    }
    return Out(
        note=f"{data['length']} long, {data['size']}" + (f", {data['picture']} pixels." if video else "."), data=data
    )
