"""Making a picture acceptable to each platform: format, size in bytes, pixels and shape.

Nothing is cropped away: a picture with a shape the platform refuses gets soft borders in its own colours.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

from projectx.kernel.errors import ValidationFailed

Image.MAX_IMAGE_PIXELS = 60_000_000  # a small file can unpack into gigabytes; refuse those
MB = 1024 * 1024


@dataclass(frozen=True)
class ImageRule:
    formats: tuple[str, ...]  # accepted types; the first one is what we convert to
    max_bytes: int
    max_side: int
    min_ratio: float | None = None  # width / height
    max_ratio: float | None = None


JPEG, PNG, GIF, WEBP = "image/jpeg", "image/png", "image/gif", "image/webp"
RULES: dict[str, ImageRule] = {
    "instagram": ImageRule((JPEG,), 8 * MB, 1440, 0.8, 1.91),
    "instagram:story": ImageRule((JPEG,), 8 * MB, 1920),
    "threads": ImageRule((JPEG, PNG), 8 * MB, 1440, 0.1, 10),
    "facebook": ImageRule((JPEG, PNG, GIF), 10 * MB, 2048),
    "x": ImageRule((JPEG, PNG, GIF, WEBP), 5 * MB, 4096),
    "bluesky": ImageRule((JPEG, PNG, WEBP), 1_900_000, 2000),
    "linkedin": ImageRule((JPEG, PNG, GIF), 20 * MB, 4096),
    "pinterest": ImageRule((JPEG, PNG), 20 * MB, 4096),
    "tiktok": ImageRule((JPEG, WEBP), 20 * MB, 1920),
    "telegram": ImageRule((JPEG, PNG), 10 * MB, 4096, 0.05, 20),
    "discord": ImageRule((JPEG, PNG, GIF, WEBP), 8 * MB, 4096),
}


def open_image(data: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationFailed("That picture can't be read") from exc
    return ImageOps.exif_transpose(image)


def _flat(image: Image.Image) -> Image.Image:
    if image.mode in ("RGBA", "LA", "P", "PA"):
        rgba = image.convert("RGBA")
        base = Image.new("RGB", rgba.size, "white")
        base.paste(rgba, mask=rgba.getchannel("A"))
        return base
    return image.convert("RGB")


def _reshape(image: Image.Image, rule: ImageRule) -> Image.Image:
    ratio = image.width / image.height
    if rule.min_ratio and ratio < rule.min_ratio:
        size = (round(image.height * rule.min_ratio) + 1, image.height)
    elif rule.max_ratio and ratio > rule.max_ratio:
        size = (image.width, round(image.width / rule.max_ratio) + 1)
    else:
        return image
    back = ImageOps.fit(image, size).filter(ImageFilter.GaussianBlur(max(size) // 24))
    back.paste(image, ((size[0] - image.width) // 2, (size[1] - image.height) // 2))
    return back


def fit(data: bytes, mime: str, platform: str, fmt: str = "") -> tuple[bytes, str, int, int]:
    """The same picture, acceptable to the platform: (bytes, type, width, height). Unchanged when it already is."""
    rule = RULES.get(f"{platform}:{fmt}") or RULES.get(platform)
    image = open_image(data)
    if rule is None:
        return data, mime, image.width, image.height
    ratio = image.width / image.height
    shape_ok = (rule.min_ratio or 0) <= ratio <= (rule.max_ratio or 1e9)
    if mime in rule.formats and len(data) <= rule.max_bytes and max(image.size) <= rule.max_side and shape_ok:
        return data, mime, image.width, image.height
    if mime == GIF and GIF in rule.formats and getattr(image, "is_animated", False):
        raise ValidationFailed(f"The animation is too large for {platform}")
    out = _reshape(_flat(image), rule)
    if max(out.size) > rule.max_side:
        out.thumbnail((rule.max_side, rule.max_side), Image.Resampling.LANCZOS)
    for quality in (92, 85, 78, 70, 60):
        buffer = io.BytesIO()
        out.save(buffer, "JPEG", quality=quality, optimize=True, progressive=True)
        if buffer.tell() <= rule.max_bytes:
            return buffer.getvalue(), JPEG, out.width, out.height
    raise ValidationFailed(f"The picture is too large for {platform}")
