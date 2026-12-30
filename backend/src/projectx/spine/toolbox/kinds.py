"""What kind of file something is, told from its bytes first and its name second, and how big each kind may be."""

from __future__ import annotations

import re

MB = 1024 * 1024

PICTURES = ("png", "jpg", "webp", "gif", "avif", "tiff", "bmp", "ico")
WORD = ("docx", "doc", "odt", "rtf")
SHEET = ("xlsx", "xls", "ods")
SLIDES = ("pptx", "ppt", "odp")
TABLE = (*SHEET, "csv", "tsv")
PLAIN = ("txt", "md", "html", "json", "yaml", "xml", "csv", "tsv", "svg")
VIDEO = ("mp4", "mov", "webm", "mkv", "avi")
SOUND = ("mp3", "wav", "m4a", "ogg", "flac")
ANY = ("*",)

MIME = {
    "pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif",
    "avif": "image/avif", "tiff": "image/tiff", "bmp": "image/bmp", "ico": "image/x-icon", "svg": "image/svg+xml",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "doc": "application/msword",
    "odt": "application/vnd.oasis.opendocument.text", "rtf": "application/rtf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xls": "application/vnd.ms-excel",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "ppt": "application/vnd.ms-powerpoint", "odp": "application/vnd.oasis.opendocument.presentation",
    "csv": "text/csv", "tsv": "text/tab-separated-values", "txt": "text/plain", "md": "text/markdown",
    "html": "text/html", "json": "application/json", "yaml": "application/yaml", "xml": "application/xml",
    "zip": "application/zip", "epub": "application/epub+zip", "mp4": "video/mp4", "mov": "video/quicktime",
    "webm": "video/webm", "mkv": "video/x-matroska", "avi": "video/x-msvideo", "mp3": "audio/mpeg",
    "wav": "audio/wav", "m4a": "audio/mp4", "ogg": "audio/ogg", "flac": "audio/flac",
}  # fmt: skip

# A person reads these in an error, so they are words.
WORDS = {
    "pdf": "PDF", "png": "PNG", "jpg": "JPG", "webp": "WebP", "gif": "GIF", "avif": "AVIF", "tiff": "TIFF",
    "bmp": "BMP", "ico": "ICO", "svg": "SVG", "docx": "Word", "doc": "old Word (.doc)", "odt": "OpenDocument text",
    "rtf": "RTF", "xlsx": "Excel", "xls": "old Excel (.xls)", "ods": "OpenDocument sheet", "pptx": "PowerPoint",
    "ppt": "old PowerPoint (.ppt)", "odp": "OpenDocument slides", "csv": "CSV", "tsv": "TSV", "txt": "text",
    "md": "Markdown", "html": "web page (HTML)", "json": "JSON", "yaml": "YAML", "xml": "XML", "zip": "ZIP",
    "epub": "EPUB", "mp4": "MP4", "mov": "MOV", "webm": "WebM", "mkv": "MKV", "avi": "AVI", "mp3": "MP3",
    "wav": "WAV", "m4a": "M4A", "ogg": "OGG", "flac": "FLAC",
}  # fmt: skip

_ALIASES = {"jpeg": "jpg", "jpe": "jpg", "tif": "tiff", "htm": "html", "yml": "yaml", "markdown": "md", "text": "txt"}
_INSIDE_ZIP = {"docx": b"word/", "xlsx": b"xl/", "pptx": b"ppt/"}
_OPEN_DOCUMENT = {
    b"application/vnd.oasis.opendocument.text": "odt",
    b"application/vnd.oasis.opendocument.spreadsheet": "ods",
    b"application/vnd.oasis.opendocument.presentation": "odp",
    b"application/epub+zip": "epub",
}
_OLD_OFFICE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_BAD_NAME = re.compile(r"[^\w .()+,=@\-]", re.UNICODE)


def extension(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return _ALIASES.get(ext, ext)


def safe_name(name: str, fallback: str = "file") -> str:
    """A file name that is only a name: no folders, nothing a shell or a browser reads as more."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip().lstrip(".")
    base = _BAD_NAME.sub("_", base)[:120].strip()
    return base or fallback


def _zip_kind(data: bytes, ext: str) -> str:
    head = data[:4000]
    for mark, kind in _OPEN_DOCUMENT.items():
        if mark in head:
            return kind
    for kind, folder in _INSIDE_ZIP.items():
        if folder in data[:200_000] or (ext == kind and folder in data):
            return kind
    return "zip"


def kind_of(name: str, data: bytes) -> str | None:
    """The kind of file, or None when it is not one the toolbox knows. The bytes decide; the name only breaks ties."""
    ext = extension(name)
    h = data[:16]
    if h.startswith(b"%PDF-"):
        return "pdf"
    if h.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if h.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return "webp"
    if h[:4] == b"RIFF" and h[8:12] == b"WAVE":
        return "wav"
    if h[:4] == b"RIFF" and h[8:12] == b"AVI ":
        return "avi"
    if h[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if h[:2] == b"BM" and ext == "bmp":
        return "bmp"
    if h[:4] == b"\x00\x00\x01\x00" and ext == "ico":
        return "ico"
    if h[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand == b"qt  ":
            return "mov"
        if brand.startswith(b"M4A"):
            return "m4a"
        return "m4a" if ext == "m4a" else "mov" if ext == "mov" else "mp4"
    if h.startswith(b"\x1a\x45\xdf\xa3"):
        return "mkv" if ext == "mkv" else "webm"
    if h[:3] == b"ID3" or (h[:1] == b"\xff" and len(h) > 1 and h[1] & 0xE0 == 0xE0 and ext == "mp3"):
        return "mp3"
    if h[:4] == b"OggS":
        return "ogg"
    if h[:4] == b"fLaC":
        return "flac"
    if h[:4] == b"PK\x03\x04" or h[:4] == b"PK\x05\x06":
        return _zip_kind(data, ext)
    if h.startswith(_OLD_OFFICE):
        return ext if ext in ("doc", "xls", "ppt") else None
    if h.startswith(b"{\\rtf"):
        return "rtf"
    # What is left is text, or nothing we know. Text has no signature, so the name says which text.
    try:
        sample = data[:4096].decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            sample = data[:4096].decode("utf-16")
        except UnicodeDecodeError:
            return ext if ext in ("txt", "csv", "tsv") and b"\x00" not in data[:4096] else None
    if "\x00" in sample:
        return None
    start = sample.lstrip().lower()
    if ext == "svg" or (start.startswith(("<svg", "<?xml")) and "<svg" in sample.lower()):
        return "svg"
    if ext in PLAIN:
        return ext
    if start.startswith(("<!doctype html", "<html")):
        return "html"
    return "txt"


def limit_for(kind: str) -> int:
    if kind in VIDEO or kind in SOUND:
        return 200 * MB
    if kind in PICTURES or kind == "svg":
        return 40 * MB
    if kind in PLAIN:
        return 20 * MB
    return 60 * MB


def says(kinds: tuple[str, ...]) -> str:
    """'a PDF', 'a PNG, JPG or WebP picture' for an error a person reads."""
    if kinds == ANY:
        return "any file"
    names = [WORDS.get(k, k.upper()) for k in kinds]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]
