"""PDF: join, split, pick pages, turn, shrink, lock, read, stamp, number. pypdf does the structure, Google's PDFium
draws pages and reads their words."""

from __future__ import annotations

import io
from typing import TYPE_CHECKING, Any, Literal

from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.engines import FPDF, PDFIUM, PILLOW, PYPDF
from projectx.spine.toolbox.registry import InFile, Job, NoOptions, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import FONT, pages, plural, size, smaller

if TYPE_CHECKING:
    from pypdf import PdfReader, PdfWriter

MAX_PAGES = 3000
MAX_PICTURES = 300


def _reader(f: InFile, password: str = "") -> PdfReader:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(f.path)
        if reader.is_encrypted and not reader.decrypt(password):
            if password:
                raise ToolError(f"That is not the password for “{f.name}”.")
            raise ToolError(f"“{f.name}” is locked with a password. Use “Remove a PDF's password” first.")
        count = len(reader.pages)
    except ToolError:
        raise
    except (PyPdfError, ValueError, OSError, KeyError, RecursionError) as exc:
        raise ToolError(f"“{f.name}” could not be opened as a PDF. It may be damaged.") from exc
    if count > MAX_PAGES:
        raise ToolError(f"“{f.name}” has {count} pages. The most this tool takes is {MAX_PAGES}.")
    return reader


def _bytes(writer: PdfWriter) -> bytes:
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _copy(reader: PdfReader, which: list[int] | None = None) -> PdfWriter:
    from pypdf import PdfWriter

    writer = PdfWriter()
    if which is None:
        writer.append(reader)
    else:
        for n in which:
            writer.add_page(reader.pages[n])
    return writer


@tool(
    "pdf.merge",
    title="Join PDFs into one",
    blurb="Several PDFs become one file, in the order you add them.",
    engine=PYPDF,
    takes=("pdf",),
    files=(2, 30),
    keywords=("merge", "combine", "append", "put together"),
)
def merge(job: Job, o: NoOptions) -> Out:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for f in job.files:
        writer.append(_reader(f))
    job.save("joined.pdf", _bytes(writer))
    return Out(note=f"{len(job.files)} files joined into one of {plural(len(writer.pages), 'page')}.")


class SplitIn(Options):
    into: Literal["single_pages", "equal_parts", "ranges"] = opt("single_pages", "How to split")
    pages_each: int = opt(2, "Pages in each part", when={"into": "equal_parts"}, ge=1, le=1000)
    ranges: str = opt(
        "", "Page ranges", "Like 1-3, 4-10. Each range becomes its own file.", when={"into": "ranges"}, max_length=400
    )


@tool(
    "pdf.split",
    title="Split a PDF",
    blurb="One PDF becomes several: every page on its own, equal parts, or the ranges you name.",
    engine=PYPDF,
    takes=("pdf",),
    options=SplitIn,
    gives="files",
    keywords=("separate", "break apart", "extract pages", "divide"),
)
def split(job: Job, o: SplitIn) -> Out:
    f = job.one
    reader = _reader(f)
    count = len(reader.pages)
    groups: list[list[int]]
    if o.into == "single_pages":
        groups = [[n] for n in range(count)]
    elif o.into == "equal_parts":
        groups = [list(range(a, min(a + o.pages_each, count))) for a in range(0, count, o.pages_each)]
    else:
        parts = [p for p in o.ranges.replace(" ", "").split(",") if p]
        if not parts:
            raise ToolError("Write the page ranges, like 1-3, 4-10.")
        groups = [pages(p, count) for p in parts]
    if len(groups) > MAX_PICTURES:
        raise ToolError(f"That would make {len(groups)} files. The most at once is {MAX_PICTURES}.")
    for group in groups:
        label = f"{group[0] + 1}" if len(group) == 1 else f"{group[0] + 1}-{group[-1] + 1}"
        job.save(f"{f.stem} (pages {label}).pdf", _bytes(_copy(reader, group)))
    return Out(note=f"{plural(count, 'page')} split into {plural(len(groups), 'file')}.")


class PickIn(Options):
    pages: str = opt(..., "Which pages", "Like 1-3, 7. The order you write is the order you get.", max_length=400)
    do: Literal["keep", "remove"] = opt("keep", "What to do with them")


@tool(
    "pdf.pick",
    title="Keep, remove or reorder pages",
    blurb="Name the pages to keep or to take out. Write them in a new order to rearrange.",
    engine=PYPDF,
    takes=("pdf",),
    options=PickIn,
    keywords=("delete pages", "extract", "rearrange", "organise", "move pages"),
)
def pick(job: Job, o: PickIn) -> Out:
    f = job.one
    reader = _reader(f)
    count = len(reader.pages)
    named = pages(o.pages, count)
    which = named if o.do == "keep" else [n for n in range(count) if n not in set(named)]
    if not which:
        raise ToolError("That would leave no pages.")
    job.save(f"{f.stem} (pages).pdf", _bytes(_copy(reader, which)))
    return Out(note=f"{plural(len(which), 'page')} of {count} kept.")


class TurnIn(Options):
    turn: Literal["right", "left", "upside_down"] = opt("right", "Which way")
    pages: str = opt("", "Which pages", "Leave empty for every page. Or like 1-3, 7.", max_length=400)


@tool(
    "pdf.rotate",
    title="Turn PDF pages",
    blurb="Turn pages that are sideways or upside down.",
    engine=PYPDF,
    takes=("pdf",),
    options=TurnIn,
    keywords=("rotate", "sideways", "landscape", "portrait"),
)
def rotate(job: Job, o: TurnIn) -> Out:
    f = job.one
    reader = _reader(f)
    writer = _copy(reader)
    which = set(pages(o.pages, len(reader.pages)))
    angle = {"right": 90, "left": 270, "upside_down": 180}[o.turn]
    for n, page in enumerate(writer.pages):
        if n in which:
            page.rotate(angle)
    job.save(f"{f.stem} (turned).pdf", _bytes(writer))
    return Out(note=f"{plural(len(which), 'page')} turned.")


class ShrinkIn(Options):
    how_small: Literal["good", "smaller", "smallest"] = opt(
        "smaller", "How small", "Good keeps pictures sharp. Smallest makes pictures inside it rougher."
    )


@tool(
    "pdf.compress",
    title="Make a PDF smaller",
    blurb="Shrinks the pictures inside and drops what is stored twice, so it is easier to send.",
    engine=PYPDF,
    also=(PILLOW,),
    takes=("pdf",),
    options=ShrinkIn,
    seconds=120,
    keywords=("compress", "reduce size", "shrink", "too big to email"),
)
def compress(job: Job, o: ShrinkIn) -> Out:
    from pypdf import PdfWriter

    f = job.one
    before = f.path.stat().st_size
    writer = PdfWriter(clone_from=_reader(f))
    quality, longest = {"good": (82, 2400), "smaller": (62, 1800), "smallest": (42, 1200)}[o.how_small]
    for page in writer.pages:
        for image in page.images:
            try:
                picture = image.image
                if picture is None or picture.mode not in ("RGB", "L"):
                    continue  # see-through or print-colour pictures are left as they are, never spoiled
                if max(picture.size) > longest:
                    picture.thumbnail((longest, longest))
                image.replace(picture, quality=quality)
            except Exception:  # noqa: S112 - a picture that can't be redone stays as it was
                continue
        page.compress_content_streams()
    writer.compress_identical_objects()
    data = _bytes(writer)
    if len(data) >= before:
        job.save(f.name, f.read())
        return Out(note="It was already as small as it gets, so it is unchanged.")
    job.save(f"{f.stem} (smaller).pdf", data)
    return Out(note=smaller(before, len(data)))


class LockIn(Options):
    password: str = opt(
        ..., "Password", "Whoever opens the file will need it.", secret=True, min_length=4, max_length=120
    )


@tool(
    "pdf.lock",
    title="Put a password on a PDF",
    blurb="Nobody can open it without the password. We don't keep the password.",
    engine=PYPDF,
    takes=("pdf",),
    options=LockIn,
    keywords=("lock", "protect", "encrypt", "secure", "password protect"),
)
def lock(job: Job, o: LockIn) -> Out:
    f = job.one
    writer = _copy(_reader(f))
    writer.encrypt(user_password=o.password, algorithm="AES-256")
    job.save(f"{f.stem} (locked).pdf", _bytes(writer))
    return Out(note="Locked. Keep the password somewhere safe: it can't be recovered.")


class UnlockIn(Options):
    password: str = opt(..., "Its password", secret=True, min_length=1, max_length=120)


@tool(
    "pdf.unlock",
    title="Remove a PDF's password",
    blurb="For a PDF whose password you know: makes a copy that opens without it.",
    engine=PYPDF,
    takes=("pdf",),
    options=UnlockIn,
    keywords=("unlock", "decrypt", "unprotect", "remove password"),
)
def unlock(job: Job, o: UnlockIn) -> Out:
    f = job.one
    reader = _reader(f, o.password)
    job.save(f"{f.stem} (unlocked).pdf", _bytes(_copy(reader)))
    return Out(note="This copy opens without a password.")


class ToPicturesIn(Options):
    type: Literal["png", "jpg"] = opt("png", "Picture type", "PNG is sharper. JPG is smaller.")
    sharpness: Literal["screen", "print"] = opt("screen", "How sharp", "Print is four times the detail, and bigger.")
    pages: str = opt("", "Which pages", "Leave empty for every page. Or like 1-3, 7.", max_length=400)


@tool(
    "pdf.to_pictures",
    title="PDF pages as pictures",
    blurb="Each page becomes a PNG or JPG picture.",
    engine=PDFIUM,
    also=(PILLOW,),
    takes=("pdf",),
    options=ToPicturesIn,
    gives="files",
    seconds=180,
    keywords=("pdf to jpg", "pdf to png", "image", "screenshot of page"),
)
def to_pictures(job: Job, o: ToPicturesIn) -> Out:
    import pypdfium2 as pdfium

    f = job.one
    try:
        doc = pdfium.PdfDocument(f.path)
    except pdfium.PdfiumError as exc:
        raise ToolError(f"“{f.name}” could not be opened. If it has a password, remove it first.") from exc
    which = pages(o.pages, len(doc))
    if len(which) > MAX_PICTURES:
        raise ToolError(f"That is {len(which)} pictures. The most at once is {MAX_PICTURES}: name fewer pages.")
    scale = {"screen": 110, "print": 220}[o.sharpness] / 72
    for n in which:
        image = doc[n].render(scale=scale).to_pil()
        buffer = io.BytesIO()
        if o.type == "jpg":
            image.convert("RGB").save(buffer, "JPEG", quality=88, optimize=True)
        else:
            image.save(buffer, "PNG", optimize=True)
        job.save(f"{f.stem} (page {n + 1}).{o.type}", buffer.getvalue())
    return Out(note=f"{plural(len(which), 'page')} made into {plural(len(which), 'picture')}.")


class FromPicturesIn(Options):
    page: Literal["same_as_picture", "a4", "letter"] = opt("same_as_picture", "Page size")
    edge: Literal["none", "small", "wide"] = opt("none", "Empty edge around each picture")


@tool(
    "pdf.from_pictures",
    title="Pictures into one PDF",
    blurb="Photos or scans become one PDF, a picture to a page, in the order you add them.",
    engine=FPDF,
    also=(PILLOW,),
    takes=kinds.PICTURES,
    files=(1, 100),
    options=FromPicturesIn,
    seconds=120,
    keywords=("jpg to pdf", "png to pdf", "image to pdf", "scan to pdf", "photos"),
)
def from_pictures(job: Job, o: FromPicturesIn) -> Out:
    from fpdf import FPDF as Pdf

    from projectx.spine.toolbox.tools._common import picture

    edge = {"none": 0.0, "small": 8.0, "wide": 20.0}[o.edge]
    pdf = Pdf(unit="mm")
    pdf.set_auto_page_break(False)
    for f in job.files:
        im = picture(f)
        if im.mode not in ("RGB", "L"):
            flat = im.convert("RGBA")
            from PIL import Image

            white = Image.new("RGB", flat.size, "white")
            white.paste(flat, mask=flat.split()[-1])
            im = white
        w_px, h_px = im.size
        if o.page == "same_as_picture":
            w_mm, h_mm = w_px * 25.4 / 150 + 2 * edge, h_px * 25.4 / 150 + 2 * edge
        else:
            w_mm, h_mm = (210.0, 297.0) if o.page == "a4" else (215.9, 279.4)
            if w_px > h_px:
                w_mm, h_mm = h_mm, w_mm
        pdf.add_page(format=(w_mm, h_mm))
        pdf.image(im, x=edge, y=edge, w=w_mm - 2 * edge, h=h_mm - 2 * edge, keep_aspect_ratio=True)
    job.save("pictures.pdf", bytes(pdf.output()))
    return Out(note=f"{plural(len(job.files), 'picture')} on {plural(len(job.files), 'page')}.")


def read_words(f: InFile, which: str = "") -> tuple[list[str], int]:
    """The words on each page, and how many pages there are."""
    import pypdfium2 as pdfium

    try:
        doc = pdfium.PdfDocument(f.path)
    except pdfium.PdfiumError as exc:
        raise ToolError(f"“{f.name}” could not be opened. If it has a password, remove it first.") from exc
    out = []
    for n in pages(which, len(doc)):
        textpage = doc[n].get_textpage()
        out.append(textpage.get_text_bounded().replace("\r\n", "\n").strip())
    return out, len(doc)


class TextIn(Options):
    pages: str = opt("", "Which pages", "Leave empty for every page. Or like 1-3, 7.", max_length=400)


@tool(
    "pdf.text",
    title="Take the words out of a PDF",
    blurb="The text of a PDF, page by page, to copy or to hand to the AI.",
    engine=PDFIUM,
    takes=("pdf",),
    options=TextIn,
    gives="text",
    keywords=("pdf to text", "copy text", "extract text", "read pdf"),
)
def text(job: Job, o: TextIn) -> Out:
    f = job.one
    found, count = read_words(f, o.pages)
    if not any(found):
        return Out(
            note="No words were found. This looks like a scan: a picture of a page, not text.",
            text="",
            data={"pages": count, "words": 0, "scan": True},
        )
    body = "\n\n".join(f"--- Page {n + 1} ---\n{t}" for n, t in zip(pages(o.pages, count), found, strict=True))
    words = sum(len(t.split()) for t in found)
    job.save(f"{f.stem}.txt", body.encode())
    return Out(
        note=f"{words:,} words on {plural(len(found), 'page')}.", text=body, data={"pages": count, "words": words}
    )


def _overlay(width: float, height: float, draw: Any) -> Any:
    """One see-through page of the same size with something drawn on it, to lay over a real page."""
    from fpdf import FPDF as Pdf
    from pypdf import PdfReader

    pdf = Pdf(unit="pt", format=(width, height))
    pdf.set_auto_page_break(False)
    pdf.add_font("inter", fname=str(FONT))
    pdf.add_page()
    draw(pdf)
    return PdfReader(io.BytesIO(bytes(pdf.output()))).pages[0]


class StampIn(Options):
    words: str = opt(..., "The words", "Like DRAFT, CONFIDENTIAL or a company name.", min_length=1, max_length=60)
    where: Literal["across", "top", "bottom"] = opt("across", "Where")
    strength: Literal["faint", "clear", "strong"] = opt("faint", "How strong")


@tool(
    "pdf.stamp",
    title="Write a word across every page",
    blurb="Marks each page with words such as DRAFT or CONFIDENTIAL.",
    engine=PYPDF,
    also=(FPDF,),
    takes=("pdf",),
    options=StampIn,
    seconds=120,
    keywords=("watermark", "draft", "confidential", "mark"),
)
def stamp(job: Job, o: StampIn) -> Out:
    f = job.one
    writer = _copy(_reader(f))
    opacity = {"faint": 0.12, "clear": 0.25, "strong": 0.45}[o.strength]
    made: dict[tuple[int, int], Any] = {}
    for page in writer.pages:
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        key = (round(w), round(h))
        if key not in made:

            def draw(pdf: Any, w: float = w, h: float = h) -> None:
                across = o.where == "across"
                size_pt = min(w, h) / (max(len(o.words), 6) * (0.36 if across else 0.9))
                pdf.set_font("inter", size=max(10.0, min(size_pt, 140.0)))
                pdf.set_text_color(120, 120, 120)
                width = pdf.get_string_width(o.words)
                with pdf.local_context(fill_opacity=opacity):
                    if across:
                        with pdf.rotation(35, w / 2, h / 2):
                            pdf.text(w / 2 - width / 2, h / 2 + pdf.font_size / 3, o.words)
                    else:
                        y = pdf.font_size + 14 if o.where == "top" else h - 18
                        pdf.text(w / 2 - width / 2, y, o.words)

            made[key] = _overlay(w, h, draw)
        page.merge_page(made[key])
    job.save(f"{f.stem} (marked).pdf", _bytes(writer))
    return Out(note=f"“{o.words}” is on {plural(len(writer.pages), 'page')}.")


class NumberIn(Options):
    where: Literal["bottom_middle", "bottom_right", "top_right"] = opt("bottom_middle", "Where")
    style: Literal["1", "1 of 9", "Page 1"] = opt("1", "How it reads")
    start: int = opt(1, "First number", ge=0, le=100000)


@tool(
    "pdf.number",
    title="Add page numbers",
    blurb="Writes a number on every page.",
    engine=PYPDF,
    also=(FPDF,),
    takes=("pdf",),
    options=NumberIn,
    seconds=120,
    keywords=("pagination", "numbering", "bates"),
)
def number(job: Job, o: NumberIn) -> Out:
    f = job.one
    writer = _copy(_reader(f))
    total = len(writer.pages)
    for n, page in enumerate(writer.pages):
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        shown = o.start + n
        label = {"1": f"{shown}", "1 of 9": f"{shown} of {o.start + total - 1}", "Page 1": f"Page {shown}"}[o.style]

        def draw(pdf: Any, w: float = w, h: float = h, label: str = label) -> None:
            pdf.set_font("inter", size=9)
            pdf.set_text_color(70, 70, 70)
            width = pdf.get_string_width(label)
            x = w - width - 36 if o.where.endswith("right") else w / 2 - width / 2
            pdf.text(x, 26 if o.where.startswith("top") else h - 22, label)

        page.merge_page(_overlay(w, h, draw))
    job.save(f"{f.stem} (numbered).pdf", _bytes(writer))
    return Out(note=f"{plural(total, 'page')} numbered from {o.start}.")


def _paper(width: float, height: float) -> str:
    short, long = sorted((width, height))
    for name, (a, b) in {
        "A4": (595, 842),
        "Letter": (612, 792),
        "Legal": (612, 1008),
        "A3": (842, 1191),
        "A5": (420, 595),
    }.items():
        if abs(short - a) < 6 and abs(long - b) < 6:
            return name
    return f"{width / 72 * 25.4:.0f} x {height / 72 * 25.4:.0f} mm"


@tool(
    "pdf.info",
    title="What is in this PDF",
    blurb="Pages, paper size, who made it and when, whether it is locked, has a form or is a scan.",
    engine=PYPDF,
    takes=("pdf",),
    gives="facts",
    keywords=("properties", "metadata", "details", "page count"),
)
def info(job: Job, o: NoOptions) -> Out:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    f = job.one
    try:
        reader = PdfReader(f.path)
        locked = bool(reader.is_encrypted)
        if locked and not reader.decrypt(""):
            return Out(
                note="Locked with a password.",
                data={"file": f.name, "size": size(f.path.stat().st_size), "locked": True},
            )
        count = len(reader.pages)
        meta = reader.metadata
        first = reader.pages[0] if count else None
        fields = reader.get_fields() or {}
        words = len((first.extract_text() or "").split()) if first is not None else 0
    except (PyPdfError, ValueError, OSError, KeyError) as exc:
        raise ToolError(f"“{f.name}” could not be opened as a PDF. It may be damaged.") from exc
    data: dict[str, Any] = {
        "file": f.name,
        "size": size(f.path.stat().st_size),
        "pages": count,
        "paper": _paper(float(first.mediabox.width), float(first.mediabox.height)) if first is not None else None,
        "locked": locked,
        "title": (meta.title if meta else None) or None,
        "author": (meta.author if meta else None) or None,
        "made_with": (meta.producer if meta else None) or None,
        "created": meta.creation_date.isoformat() if meta and meta.creation_date else None,
        "form_fields": len(fields),
        "looks_like_a_scan": count > 0 and words == 0,
    }
    return Out(note=f"{plural(count, 'page')}, {data['paper']}, {data['size']}.", data=data)


@tool(
    "pdf.clean",
    title="Remove hidden details from a PDF",
    blurb="Takes out the author's name, the program it was made with and the dates, before you send it on.",
    engine=PYPDF,
    takes=("pdf",),
    keywords=("metadata", "privacy", "author", "properties", "anonymise"),
)
def clean(job: Job, o: NoOptions) -> Out:
    from pypdf import PdfWriter

    f = job.one
    reader = _reader(f)
    had = sorted(k.lstrip("/") for k in (reader.metadata or {}))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.metadata = None
    writer.xmp_metadata = None
    job.save(f"{f.stem} (clean).pdf", _bytes(writer))
    if not had:
        return Out(note="It had no hidden details. This copy has none either.")
    return Out(note=f"Removed: {', '.join(had).lower()}.")


@tool(
    "pdf.form_fields",
    title="List the boxes of a PDF form",
    blurb="Names every box of a fillable PDF and what is in it now. The first step to filling one in.",
    engine=PYPDF,
    takes=("pdf",),
    gives="facts",
    keywords=("fillable", "form", "fields"),
)
def form_fields(job: Job, o: NoOptions) -> Out:
    f = job.one
    fields = _reader(f).get_fields() or {}
    if not fields:
        return Out(note="This PDF has no boxes to fill in.", data={"fields": []})
    rows = [
        {
            "name": name,
            "kind": {"/Tx": "text", "/Btn": "tick or button", "/Ch": "choice", "/Sig": "signature"}.get(
                str(field.get("/FT")), "other"
            ),
            "now": str(field.get("/V") or ""),
        }
        for name, field in fields.items()
    ]
    return Out(note=f"{plural(len(rows), 'box', 'boxes')} to fill in.", data={"fields": rows})


class FillIn(Options):
    values: str = opt(
        ..., "What goes in which box",
        "One line for each box: its name, an equals sign, what to write.\nFull name = Asha Rao",
        long=True, min_length=3, max_length=20000,
    )  # fmt: skip


@tool(
    "pdf.fill",
    title="Fill in a PDF form",
    blurb="Writes your answers into the boxes of a fillable PDF.",
    engine=PYPDF,
    takes=("pdf",),
    options=FillIn,
    keywords=("fillable", "form", "complete a form"),
)
def fill(job: Job, o: FillIn) -> Out:
    from pypdf import PdfWriter

    f = job.one
    reader = _reader(f)
    known = reader.get_fields() or {}
    if not known:
        raise ToolError("This PDF has no boxes to fill in.")
    wanted: dict[str, str] = {}
    for line in o.values.splitlines():
        name, eq, value = line.partition("=")
        if eq and name.strip():
            wanted[name.strip()] = value.strip()
    unknown = sorted(set(wanted) - set(known))
    if unknown:
        raise ToolError(f"This form has no box called “{unknown[0]}”. Its boxes: {', '.join(list(known)[:20])}.")
    writer = PdfWriter(clone_from=reader)
    for page in writer.pages:
        writer.update_page_form_field_values(page, wanted, auto_regenerate=False)
    writer.set_need_appearances_writer(True)
    job.save(f"{f.stem} (filled).pdf", _bytes(writer))
    return Out(note=f"{plural(len(wanted), 'box', 'boxes')} filled in.")
