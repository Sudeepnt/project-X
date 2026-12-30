"""Small real files for trying every tool of the toolbox: a PDF, pictures, office files, a ZIP, a video."""

from __future__ import annotations

import io
import pathlib
import shutil
import subprocess
import tempfile
import zipfile
from functools import cache

SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="60"><rect width="100" height="60" fill="#135"/>'
    b'<circle cx="50" cy="30" r="20" fill="#fc0"/></svg>'
)
CSV = b"name,age,city\nAsha,31,Pune\nBen,44,Leeds\n"
FONT = pathlib.Path(__file__).parents[1] / "src/projectx/modules/gtm/content/fonts/Inter-Medium.ttf"


@cache
def pdf(pages: int = 3, words: str = "Invoice for coffee beans, total 2,000.00") -> bytes:
    from fpdf import FPDF

    p = FPDF()
    for i in range(pages):
        p.add_page()
        p.set_font("Helvetica", size=14)
        p.cell(0, 10, f"Page {i + 1}: {words}")
    p.set_title("Quarterly numbers")
    p.set_author("Vera Quillon")
    return bytes(p.output())


@cache
def locked_pdf(password: str = "s3cret!") -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(pdf())))
    writer.encrypt(password, algorithm="AES-256")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@cache
def form_pdf() -> bytes:
    """One page with one box to fill in, called 'Full name'."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject

    def name(value: str) -> NameObject:
        return NameObject(value)

    w = PdfWriter()
    page = w.add_blank_page(width=595, height=842)
    box = DictionaryObject(
        {
            name("/FT"): name("/Tx"),
            name("/T"): TextStringObject("Full name"),
            name("/V"): TextStringObject(""),
            name("/Type"): name("/Annot"),
            name("/Subtype"): name("/Widget"),
            name("/F"): NumberObject(4),
            name("/Rect"): ArrayObject([FloatObject(100), FloatObject(700), FloatObject(400), FloatObject(730)]),
            name("/DA"): TextStringObject("/Helv 12 Tf 0 g"),
        }
    )
    ref = w._add_object(box)
    box[name("/P")] = page.indirect_reference
    page[name("/Annots")] = ArrayObject([ref])
    font = DictionaryObject(
        {name("/Type"): name("/Font"), name("/Subtype"): name("/Type1"), name("/BaseFont"): name("/Helvetica")}
    )
    w._root_object[name("/AcroForm")] = DictionaryObject(
        {
            name("/Fields"): ArrayObject([ref]),
            name("/DA"): TextStringObject("/Helv 12 Tf 0 g"),
            name("/DR"): DictionaryObject({name("/Font"): DictionaryObject({name("/Helv"): w._add_object(font)})}),
        }
    )
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


@cache
def png(width: int = 640, height: int = 480) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (width, height), (200, 30, 30))
    draw = ImageDraw.Draw(im)
    draw.rectangle([40, 40, width // 2, height // 2], fill=(20, 60, 160))
    draw.ellipse([width // 2, height // 2, width - 30, height - 30], fill=(250, 200, 0))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


@cache
def jpg(width: int = 1200, height: int = 900) -> bytes:
    """A photo with the hidden details a phone adds: maker, model, date and where it was taken."""
    from PIL import Image

    im = Image.effect_noise((width, height), 40).convert("RGB")
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x0132] = "Acme", "Phone 9", "2026:12:30 10:00:00"
    exif.get_ifd(0x8825)[1] = "N"
    exif.get_ifd(0x8825)[2] = (18.0, 31.0, 0.0)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=95, exif=exif)
    return out.getvalue()


@cache
def words_picture(words: str = "Total due 2,000.00") -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(im).text((30, 60), words, fill="black", font=ImageFont.truetype(str(FONT), 64))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


@cache
def qr(holds: str = "https://example.com/menu") -> bytes:
    import segno

    out = io.BytesIO()
    segno.make(holds).save(out, kind="png", scale=8)
    return out.getvalue()


@cache
def xlsx() -> bytes:
    import xlsxwriter

    out = io.BytesIO()
    book = xlsxwriter.Workbook(out, {"in_memory": True})
    people = book.add_worksheet("People")
    rows = [
        ["name", "age", "city"],
        ["Asha ", 31, "Pune"],
        ["Ben", 44, "Leeds"],
        ["Ben", 44, "Leeds"],
        [],
        ["Chloé", 28, "Lyon"],
    ]
    for y, row in enumerate(rows):
        people.write_row(y, 0, row)
    totals = book.add_worksheet("Totals")
    totals.write_row(0, 0, ["month", "sales"])
    totals.write_row(1, 0, ["Jan", 1200.5])
    book.close()
    return out.getvalue()


@cache
def docx(text: str = "Service agreement. The fee is 2,000 a month. Notice is 30 days.") -> bytes:
    """The smallest real Word file: a paragraph a sentence."""
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paragraphs = "".join(f"<w:p><w:r><w:t>{s.strip()}.</w:t></w:r></w:p>" for s in text.split(".") if s.strip())
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/></Relationships>',
        )
        z.writestr(
            "word/document.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{w}">'
            f"<w:body>{paragraphs}</w:body></w:document>",
        )
    return out.getvalue()


@cache
def pptx() -> bytes:
    from pptx import Presentation

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    slide.shapes.title.text = "Plan for March"
    slide.placeholders[1].text = "Three launches"
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


@cache
def video(seconds: int = 3) -> bytes:
    """A few seconds of test picture with a tone, made by ffmpeg itself."""
    folder = pathlib.Path(tempfile.mkdtemp())
    out = folder / "v.mp4"
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=320x240:rate=15",  # noqa: S607
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-shortest", str(out)],
        check=True,
    )  # fmt: skip
    data = out.read_bytes()
    shutil.rmtree(folder)
    return data


def zip_of(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()
