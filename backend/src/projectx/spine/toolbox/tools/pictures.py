"""Pictures: change the type or size, shrink, crop, clean, mark, and the sizes each social platform wants. Pillow does
most of it; oxipng (Rust) shrinks PNGs, resvg (Rust) draws SVGs and VTracer (Rust) turns pictures into outlines."""

from __future__ import annotations

import io
import re
from typing import TYPE_CHECKING, Literal

from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.engines import OXIPNG, PILLOW, RESVG, TESSERACT, VTRACER
from projectx.spine.toolbox.registry import InFile, Job, NoOptions, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import FONT, picture, plural, program, size, smaller

if TYPE_CHECKING:
    from PIL import Image

MANY = (1, 60)
FLAT_ONLY = ("jpg", "bmp")  # kinds that can't be see-through
PIL_NAME = {
    "jpg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
    "avif": "AVIF",
    "gif": "GIF",
    "tiff": "TIFF",
    "bmp": "BMP",
    "ico": "ICO",
}


def _flat(im: Image.Image, background: str = "white") -> Image.Image:
    """The picture with nothing see-through, for kinds that can't hold that."""
    from PIL import Image

    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        base = Image.new("RGB", rgba.size, background)
        base.paste(rgba, mask=rgba.split()[-1])
        return base
    return im.convert("RGB") if im.mode not in ("RGB", "L") else im


def _encode(im: Image.Image, kind: str, quality: int = 85) -> bytes:
    buffer = io.BytesIO()
    if kind in FLAT_ONLY:
        im = _flat(im)
    elif im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
        im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
    if kind == "jpg":
        im.save(buffer, "JPEG", quality=quality, optimize=True, progressive=True)
    elif kind in ("webp", "avif"):
        im.save(buffer, PIL_NAME[kind], quality=quality)
    elif kind == "png":
        im.save(buffer, "PNG", optimize=True)
    elif kind == "ico":
        im.convert("RGBA").save(
            buffer, "ICO", sizes=[(s, s) for s in (16, 32, 48, 64) if s <= max(im.size)] or [(16, 16)]
        )
    else:
        im.save(buffer, PIL_NAME[kind])
    return buffer.getvalue()


def _kind(f: InFile) -> str:
    return f.kind if f.kind in PIL_NAME else "png"


class ConvertIn(Options):
    to: Literal["jpg", "png", "webp", "avif", "gif", "tiff", "bmp", "ico"] = opt(
        "jpg", "Change into", "JPG for photos, PNG for logos and screenshots, WebP or AVIF for websites."
    )


@tool(
    "picture.convert",
    title="Change a picture's type",
    blurb="PNG, JPG, WebP, AVIF, GIF, TIFF, BMP or ICO, into any of the others.",
    engine=PILLOW,
    takes=kinds.PICTURES,
    files=MANY,
    options=ConvertIn,
    gives="files",
    keywords=("png to jpg", "jpg to png", "webp", "convert image", "format"),
)
def convert(job: Job, o: ConvertIn) -> Out:
    for f in job.files:
        job.save(f"{f.stem}.{o.to}", _encode(picture(f), o.to, 90))
    return Out(note=f"{plural(len(job.files), 'picture')} changed into {kinds.WORDS[o.to]}.")


class ResizeIn(Options):
    width: int = opt(1600, "Width, in pixels", "0 to work it out from the height.", ge=0, le=12000)
    height: int = opt(
        0, "Height, in pixels", "0 to work it out from the width, so nothing is stretched.", ge=0, le=12000
    )
    make_bigger: bool = opt(False, "Also enlarge pictures that are smaller than this")


@tool(
    "picture.resize",
    title="Change a picture's size",
    blurb="Make pictures narrower or shorter without stretching them.",
    engine=PILLOW,
    takes=kinds.PICTURES,
    files=MANY,
    options=ResizeIn,
    gives="files",
    keywords=("scale", "dimensions", "pixels", "smaller picture"),
)
def resize(job: Job, o: ResizeIn) -> Out:
    from PIL import Image

    if not o.width and not o.height:
        raise ToolError("Give a width, a height or both.")
    for f in job.files:
        im = picture(f)
        w, h = im.size
        if o.width and o.height:
            target = (o.width, o.height)
        elif o.width:
            target = (o.width, max(1, round(h * o.width / w)))
        else:
            target = (max(1, round(w * o.height / h)), o.height)
        if not o.make_bigger and target[0] >= w and target[1] >= h:
            target = (w, h)
        if target != (w, h):
            im = im.resize(target, Image.Resampling.LANCZOS)
        job.save(f"{f.stem} ({target[0]}x{target[1]}).{_kind(f)}", _encode(im, _kind(f), 90))
    return Out(note=f"{plural(len(job.files), 'picture')} resized.")


class SmallerIn(Options):
    how_small: Literal["good", "smaller", "smallest"] = opt(
        "smaller", "How small", "Good is hard to tell from the original. Smallest shows a little."
    )


@tool(
    "picture.shrink",
    title="Make a picture file smaller",
    blurb="The same picture in fewer megabytes, for a website or an email.",
    engine=PILLOW,
    also=(OXIPNG,),
    takes=("png", "jpg", "webp", "avif", "gif"),
    files=MANY,
    options=SmallerIn,
    gives="files",
    seconds=180,
    keywords=("compress", "optimise", "reduce size", "tinypng", "too big"),
)
def shrink(job: Job, o: SmallerIn) -> Out:
    import oxipng

    quality = {"good": 84, "smaller": 72, "smallest": 58}[o.how_small]
    before = after = 0
    for f in job.files:
        original = f.read()
        im = picture(f)
        if f.kind == "png":
            data = original
            if o.how_small != "good" and im.mode in ("RGB", "RGBA"):  # fewer colours: the big saving for a PNG
                buffer = io.BytesIO()
                im.quantize(256 if o.how_small == "smaller" else 128, method=2 if im.mode == "RGBA" else 0).save(
                    buffer, "PNG"
                )
                data = buffer.getvalue()
            data = oxipng.optimize_from_memory(data, level=3)
        elif f.kind == "gif":
            buffer = io.BytesIO()
            im.save(buffer, "GIF", save_all=getattr(im, "is_animated", False), optimize=True)
            data = buffer.getvalue()
        else:
            data = _encode(im, f.kind, quality)
        if len(data) >= len(original):
            data = original
        before += len(original)
        after += len(data)
        job.save(f"{f.stem} (smaller).{f.kind}", data)
    return Out(note=smaller(before, after))


SHAPES = {"square": (1, 1), "portrait_4_5": (4, 5), "wide_16_9": (16, 9), "tall_9_16": (9, 16), "banner_3_1": (3, 1)}


class CropIn(Options):
    shape: Literal["square", "portrait_4_5", "wide_16_9", "tall_9_16", "banner_3_1", "exact_size"] = opt(
        "square", "Shape"
    )
    width: int = opt(1080, "Width, in pixels", when={"shape": "exact_size"}, ge=16, le=12000)
    height: int = opt(1080, "Height, in pixels", when={"shape": "exact_size"}, ge=16, le=12000)


@tool(
    "picture.crop",
    title="Cut a picture to a shape",
    blurb="Square, tall, wide or an exact size, keeping the middle of the picture.",
    engine=PILLOW,
    takes=kinds.PICTURES,
    files=MANY,
    options=CropIn,
    gives="files",
    keywords=("trim", "aspect ratio", "square", "cut"),
)
def crop(job: Job, o: CropIn) -> Out:
    from PIL import Image, ImageOps

    for f in job.files:
        im = picture(f)
        if o.shape == "exact_size":
            target = (o.width, o.height)
        else:
            a, b = SHAPES[o.shape]
            w, h = im.size
            target = (w, round(w * b / a)) if w * b / a <= h else (round(h * a / b), h)
        cut = ImageOps.fit(im, target, Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        job.save(f"{f.stem} ({target[0]}x{target[1]}).{_kind(f)}", _encode(cut, _kind(f), 90))
    return Out(note=f"{plural(len(job.files), 'picture')} cut to shape.")


# What each place asks for today. They change every year or two: this is the one list to update.
SOCIAL = {
    "Instagram post": (1080, 1350),
    "Instagram square": (1080, 1080),
    "Story or reel cover": (1080, 1920),
    "Facebook or LinkedIn post": (1200, 628),
    "X post": (1600, 900),
    "YouTube thumbnail": (1280, 720),
    "Pinterest pin": (1000, 1500),
}


@tool(
    "picture.social",
    title="One picture in every social size",
    blurb="Cuts one picture to the sizes Instagram, Facebook, LinkedIn, X, YouTube and Pinterest ask for.",
    engine=PILLOW,
    takes=kinds.PICTURES,
    gives="files",
    keywords=("instagram size", "resize for social", "thumbnail", "story"),
)
def social(job: Job, o: NoOptions) -> Out:
    from PIL import Image, ImageOps

    f = job.one
    im = picture(f)
    for name, target in SOCIAL.items():
        cut = ImageOps.fit(im, target, Image.Resampling.LANCZOS, centering=(0.5, 0.45))
        job.save(f"{f.stem} - {name} ({target[0]}x{target[1]}).jpg", _encode(cut, "jpg", 90))
    return Out(
        note=f"{len(SOCIAL)} sizes made. Each keeps the middle of the picture: check that nothing important was cut."
    )


@tool(
    "picture.clean",
    title="Remove hidden details from a picture",
    blurb="Photos carry where and when they were taken and on which phone. This takes that out.",
    engine=PILLOW,
    takes=("jpg", "png", "webp", "tiff", "avif"),
    files=MANY,
    gives="files",
    keywords=("exif", "metadata", "location", "gps", "privacy"),
)
def clean(job: Job, o: NoOptions) -> Out:
    from PIL import Image

    found = 0
    for f in job.files:
        im = picture(f)
        found += bool(im.getexif()) or any(k in im.info for k in ("exif", "xmp", "comment", "icc_profile"))
        bare = Image.new(im.mode, im.size)
        bare.putdata(list(im.getdata()))
        if im.mode == "P" and (palette := im.getpalette()):
            bare.putpalette(palette)
        job.save(f"{f.stem} (clean).{f.kind}", _encode(bare, f.kind, 95))
    return Out(note=f"{plural(len(job.files), 'picture')} cleaned; {found} had hidden details.")


class TurnIn(Options):
    turn: Literal["right", "left", "upside_down", "mirror", "flip"] = opt(
        "right", "Which way", "Mirror swaps left and right. Flip swaps top and bottom."
    )


@tool(
    "picture.turn",
    title="Turn or mirror a picture",
    blurb="For photos that are sideways, upside down or the wrong way round.",
    engine=PILLOW,
    takes=kinds.PICTURES,
    files=MANY,
    options=TurnIn,
    gives="files",
    keywords=("rotate", "flip", "sideways"),
)
def turn(job: Job, o: TurnIn) -> Out:
    from PIL import Image

    how = {
        "right": Image.Transpose.ROTATE_270,
        "left": Image.Transpose.ROTATE_90,
        "upside_down": Image.Transpose.ROTATE_180,
        "mirror": Image.Transpose.FLIP_LEFT_RIGHT,
        "flip": Image.Transpose.FLIP_TOP_BOTTOM,
    }[o.turn]
    for f in job.files:
        job.save(f"{f.stem} (turned).{_kind(f)}", _encode(picture(f).transpose(how), _kind(f), 92))
    return Out(note=f"{plural(len(job.files), 'picture')} turned.")


class MarkIn(Options):
    words: str = opt(..., "The words", "Your name, your website or ©.", min_length=1, max_length=60)
    where: Literal["bottom_right", "bottom_left", "middle", "all_over"] = opt("bottom_right", "Where")
    strength: Literal["faint", "clear", "strong"] = opt("clear", "How strong")


@tool(
    "picture.watermark",
    title="Write your name on pictures",
    blurb="Puts words such as your name or website on each picture, so it is known as yours.",
    engine=PILLOW,
    takes=("jpg", "png", "webp", "avif", "tiff"),
    files=MANY,
    options=MarkIn,
    gives="files",
    keywords=("copyright", "logo", "brand", "protect photos"),
)
def watermark(job: Job, o: MarkIn) -> Out:
    from PIL import Image, ImageDraw, ImageFont

    alpha = {"faint": 60, "clear": 120, "strong": 190}[o.strength]
    for f in job.files:
        base = picture(f).convert("RGBA")
        w, h = base.size
        font = ImageFont.truetype(str(FONT), max(12, round(min(w, h) * (0.035 if o.where != "middle" else 0.07))))
        layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        left, top, right, bottom = draw.textbbox((0, 0), o.words, font=font)
        tw, th, pad = round(right - left), round(bottom - top), round(min(w, h) * 0.03)
        spots: list[tuple[int, int]]
        if o.where == "all_over":
            step_x, step_y = tw + pad * 5, th + pad * 5
            spots = [
                (x, y) for y in range(pad, h, step_y) for x in range(pad - (y // step_y % 2) * step_x // 2, w, step_x)
            ]
        else:
            spots = [
                {
                    "bottom_right": (w - tw - pad, h - th - pad * 2),
                    "bottom_left": (pad, h - th - pad * 2),
                    "middle": ((w - tw) // 2, (h - th) // 2),
                }[o.where]
            ]
        for x, y in spots:
            draw.text((x + 1, y + 1), o.words, font=font, fill=(0, 0, 0, alpha // 2))
            draw.text((x, y), o.words, font=font, fill=(255, 255, 255, alpha))
        out = Image.alpha_composite(base, layer)
        job.save(f"{f.stem} (marked).{f.kind}", _encode(out, f.kind, 92))
    return Out(note=f"“{o.words}” is on {plural(len(job.files), 'picture')}.")


_OUTSIDE = re.compile(r"""\s(?:xlink:)?href\s*=\s*(["'])(?!data:|#)[^"']*\1""", re.IGNORECASE)


class FromSvgIn(Options):
    width: int = opt(1024, "Width, in pixels", ge=16, le=8000)
    background: Literal["see_through", "white"] = opt("see_through", "Behind the drawing")


@tool(
    "picture.from_svg",
    title="SVG into a PNG picture",
    blurb="A logo or drawing kept as SVG becomes a PNG of any size, as sharp as you like.",
    engine=RESVG,
    takes=("svg",),
    files=(1, 30),
    options=FromSvgIn,
    gives="files",
    keywords=("svg to png", "vector", "logo", "rasterise"),
)
def from_svg(job: Job, o: FromSvgIn) -> Out:
    import resvg_py

    for f in job.files:
        try:
            markup = f.read().decode("utf-8-sig", "replace")
            # a drawing may not pull in files or addresses from outside itself
            markup = _OUTSIDE.sub("", markup)
            data = bytes(
                resvg_py.svg_to_bytes(
                    svg_string=markup, width=o.width, background="#ffffff" if o.background == "white" else None
                )
            )
        except (ValueError, RuntimeError) as exc:
            raise ToolError(f"“{f.name}” could not be drawn. It may not be a complete SVG.") from exc
        job.save(f"{f.stem}.png", data)
    return Out(note=f"{plural(len(job.files), 'drawing')} made into PNG, {o.width} pixels wide.")


class ToSvgIn(Options):
    kind: Literal["logo", "photo", "black_and_white"] = opt(
        "logo", "What it is", "Logo for flat colours. Photo keeps more shades and makes a bigger file."
    )


@tool(
    "picture.to_svg",
    title="Picture into an SVG drawing",
    blurb="Traces a logo or simple picture into shapes, so it stays sharp at any size.",
    engine=VTRACER,
    also=(PILLOW,),
    takes=("png", "jpg", "webp", "bmp"),
    options=ToSvgIn,
    seconds=120,
    keywords=("vectorise", "trace", "png to svg", "logo to vector"),
)
def to_svg(job: Job, o: ToSvgIn) -> Out:
    import vtracer

    f = job.one
    im = picture(f)
    im.thumbnail((2000, 2000))
    buffer = io.BytesIO()
    im.convert("RGBA").save(buffer, "PNG")
    config = {"logo": vtracer.Config.poster, "photo": vtracer.Config.photo, "black_and_white": vtracer.Config.bw}[
        o.kind
    ]()
    try:
        svg = vtracer.convert_bytes(buffer.getvalue(), config, "png")
    except (ValueError, RuntimeError) as exc:
        raise ToolError(f"“{f.name}” could not be traced.") from exc
    job.save(f"{f.stem}.svg", svg.encode())
    return Out(note=f"Traced into an SVG of {size(len(svg.encode()))}.")


@tool(
    "picture.favicon",
    title="Website icon set from a logo",
    blurb="The small icons a website needs (the browser tab, a phone's home screen), made from one square logo.",
    engine=PILLOW,
    takes=("png", "jpg", "webp"),
    gives="files",
    keywords=("favicon", "ico", "app icon", "apple touch icon"),
)
def favicon(job: Job, o: NoOptions) -> Out:
    from PIL import Image, ImageOps

    im = picture(job.one).convert("RGBA")
    side = min(im.size)
    if side < 64:
        raise ToolError("This picture is too small. Use one at least 512 pixels wide.")
    square = ImageOps.fit(im, (side, side), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    square.save(buffer, "ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    job.save("favicon.ico", buffer.getvalue())
    for name, px in (("icon-192.png", 192), ("icon-512.png", 512), ("apple-touch-icon.png", 180)):
        out = square.resize((px, px), Image.Resampling.LANCZOS)
        if name.startswith("apple"):
            out = _flat(out)
        job.save(name, _encode(out, "png"))
    how = (
        "Put these files next to your website's home page, then add these lines inside <head>:\n\n"
        '<link rel="icon" href="/favicon.ico" sizes="48x48">\n'
        '<link rel="icon" href="/icon-192.png" type="image/png" sizes="192x192">\n'
        '<link rel="apple-touch-icon" href="/apple-touch-icon.png">\n'
    )
    job.save("how to use them.txt", how.encode())
    return Out(note="Four icons and a short note on where they go.", text=how)


class ColoursIn(Options):
    how_many: int = opt(5, "How many colours", ge=2, le=12)


@tool(
    "picture.colours",
    title="The main colours of a picture",
    blurb="Finds the colours a logo or photo is made of, as codes a designer or a website can use.",
    engine=PILLOW,
    takes=kinds.PICTURES,
    options=ColoursIn,
    gives="facts",
    keywords=("palette", "hex", "brand colours", "color"),
)
def colours(job: Job, o: ColoursIn) -> Out:
    im = _flat(picture(job.one)).convert("RGB")
    im.thumbnail((240, 240))
    quantised = im.quantize(o.how_many, method=0)
    palette = quantised.getpalette() or []
    counts = sorted(quantised.getcolors() or [], reverse=True)
    total = sum(c for c, _ in counts) or 1
    rows = []
    for count, index in counts:
        at = int(index) * 3  # type: ignore[call-overload]
        r, g, b = palette[at : at + 3]
        rows.append({"colour": f"#{r:02x}{g:02x}{b:02x}", "share": f"{round(100 * count / total)}%"})
    return Out(note=", ".join(r["colour"] for r in rows), data={"colours": rows})


@tool(
    "picture.info",
    title="What is in this picture file",
    blurb="Its size in pixels, its type, and whether it carries hidden details such as where it was taken.",
    engine=PILLOW,
    takes=kinds.PICTURES,
    gives="facts",
    keywords=("dimensions", "exif", "properties", "resolution"),
)
def info(job: Job, o: NoOptions) -> Out:
    from PIL import ExifTags, Image, UnidentifiedImageError

    f = job.one
    try:
        im = Image.open(f.path)
    except (UnidentifiedImageError, OSError) as exc:
        raise ToolError(f"“{f.name}” could not be opened as a picture.") from exc
    exif = im.getexif()
    named = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif.items()}
    data = {
        "file": f.name,
        "type": kinds.WORDS.get(f.kind, f.kind),
        "width": im.width,
        "height": im.height,
        "size": size(f.path.stat().st_size),
        "see_through": im.mode in ("RGBA", "LA") or "transparency" in im.info,
        "moving": bool(getattr(im, "is_animated", False)),
        "has_location": bool(exif.get_ifd(ExifTags.IFD.GPSInfo)),
        "camera": " ".join(str(named[k]).strip() for k in ("Make", "Model") if named.get(k)) or None,
        "taken": str(named.get("DateTime") or "") or None,
    }
    note = f"{im.width} x {im.height} pixels, {data['type']}, {data['size']}."
    if data["has_location"]:
        note += " It says where it was taken."
    return Out(note=note, data=data)


class ReadIn(Options):
    language: str = opt(
        "eng",
        "Language of the words",
        "Three letters: eng for English, hin for Hindi, deu for German.",
        pattern=r"^[a-z]{3}(\+[a-z]{3}){0,3}$",
    )


@tool(
    "picture.read_text",
    title="Read the words in a picture or scan",
    blurb="Turns a photo of a page, a screenshot or a scanned PDF into words you can copy and search.",
    engine=TESSERACT,
    also=(PILLOW,),
    takes=("png", "jpg", "webp", "tiff", "bmp", "pdf"),
    files=(1, 20),
    options=ReadIn,
    gives="text",
    seconds=300,
    keywords=("ocr", "scan to text", "image to text", "scanned pdf", "handwriting"),
)
def read_text(job: Job, o: ReadIn) -> Out:
    have = program(["tesseract", "--list-langs"], seconds=20).stdout.decode("utf-8", "replace").split()
    wanted = o.language.split("+")
    if missing := [lang for lang in wanted if lang not in have]:
        raise ToolError(
            f"This server can't read “{missing[0]}” yet. It can read: {', '.join(x for x in have if len(x) == 3)}."
        )
    parts: list[str] = []
    for f in job.files:
        sheets: list[InFile] = [f]
        if f.kind == "pdf":
            import pypdfium2 as pdfium

            doc = pdfium.PdfDocument(f.path)
            if len(doc) > 60:
                raise ToolError(f"“{f.name}” has {len(doc)} pages. The most to read at once is 60.")
            sheets = []
            for n in range(len(doc)):
                path = job.out.parent / "tmp" / f"{f.path.stem}-{n}.png"
                doc[n].render(scale=2.2).to_pil().save(path, "PNG")
                sheets.append(InFile(f"{f.name} page {n + 1}", "png", path))
        for sheet in sheets:
            done = program(["tesseract", str(sheet.path), "stdout", "-l", o.language], seconds=120)
            if done.returncode != 0:
                raise ToolError(f"“{sheet.name}” could not be read.")
            words = done.stdout.decode("utf-8", "replace").strip()
            parts.append(f"--- {sheet.name} ---\n{words}" if len(job.files) > 1 or len(sheets) > 1 else words)
    body = "\n\n".join(parts)
    count = len(body.split())
    job.save("words.txt", body.encode())
    return Out(note=f"{count:,} words read." if count else "No words were found.", text=body, data={"words": count})
