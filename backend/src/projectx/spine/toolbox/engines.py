"""What each function is built on: the library or program, who makes it, its licence and what it is written in.

Shown to our own staff, and kept honest by tests: every function names one of these, and the licence written here is
the one the installed package declares.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Engine:
    key: str
    name: str
    by: str
    licence: str
    written_in: str
    home: str
    program: str = ""  # a program that must be on the machine, where it is one


PYPDF = Engine("pypdf", "pypdf", "the pypdf developers", "BSD-3-Clause", "Python", "https://github.com/py-pdf/pypdf")
PDFIUM = Engine(
    "pdfium", "PDFium (through pypdfium2)", "Google", "Apache-2.0 / BSD-3-Clause", "C++",
    "https://pdfium.googlesource.com/pdfium",
)  # fmt: skip
PILLOW = Engine(
    "pillow", "Pillow", "the Pillow team", "MIT-CMU", "C and Python", "https://github.com/python-pillow/Pillow"
)
OXIPNG = Engine(
    "oxipng", "oxipng (through pyoxipng)", "the oxipng developers", "MIT", "Rust", "https://github.com/oxipng/oxipng"
)
RESVG = Engine(
    "resvg", "resvg (through resvg-py)", "the Linebender project", "MIT", "Rust", "https://github.com/linebender/resvg"
)
VTRACER = Engine(
    "vtracer", "VTracer", "Vision Cortex", "MIT or Apache-2.0", "Rust", "https://github.com/visioncortex/vtracer"
)
MARKITDOWN = Engine("markitdown", "MarkItDown", "Microsoft", "MIT", "Python", "https://github.com/microsoft/markitdown")
CALAMINE = Engine(
    "calamine",
    "calamine (through python-calamine)",
    "the calamine developers",
    "MIT",
    "Rust",
    "https://github.com/tafia/calamine",
)
XLSXWRITER = Engine(
    "xlsxwriter",
    "XlsxWriter",
    "the XlsxWriter project",
    "BSD-2-Clause",
    "Python",
    "https://github.com/jmcnamara/XlsxWriter",
)
SEGNO = Engine("segno", "Segno", "the Segno project", "BSD-3-Clause", "Python", "https://github.com/heuer/segno")
ZXING = Engine(
    "zxing",
    "ZXing-C++",
    "the ZXing authors (started at Google)",
    "Apache-2.0",
    "C++",
    "https://github.com/zxing-cpp/zxing-cpp",
)
MARKDOWN_IT = Engine(
    "markdown-it",
    "markdown-it-py",
    "Executable Books",
    "MIT",
    "Python",
    "https://github.com/executablebooks/markdown-it-py",
)
MARKDOWNIFY = Engine(
    "markdownify",
    "markdownify",
    "the markdownify contributors",
    "MIT",
    "Python",
    "https://github.com/matthewwithanm/python-markdownify",
)
PINT = Engine("pint", "Pint", "the Pint developers", "BSD-3-Clause", "Python", "https://github.com/hgrecco/pint")
HOLIDAYS = Engine(
    "holidays", "holidays", "the holidays contributors", "MIT", "Python", "https://github.com/vacanza/holidays"
)
FPDF = Engine("fpdf2", "fpdf2", "the fpdf2 developers", "LGPL-3.0-only", "Python", "https://github.com/py-pdf/fpdf2")
ORJSON = Engine(
    "orjson", "orjson", "the orjson project", "MPL-2.0 and (Apache-2.0 or MIT)", "Rust", "https://github.com/ijl/orjson"
)
PYYAML = Engine("pyyaml", "PyYAML", "the YAML project", "MIT", "Python and C", "https://github.com/yaml/pyyaml")
PYTHON = Engine(
    "python",
    "Python's own library",
    "the Python Software Foundation",
    "PSF-2.0",
    "C and Python",
    "https://www.python.org",
)
LIBREOFFICE = Engine(
    "libreoffice", "LibreOffice", "The Document Foundation", "MPL-2.0", "C++", "https://www.libreoffice.org", "soffice"
)
FFMPEG = Engine(
    "ffmpeg", "FFmpeg", "the FFmpeg developers", "LGPL-2.1 or GPL, as built", "C", "https://ffmpeg.org", "ffmpeg"
)
TESSERACT = Engine(
    "tesseract", "Tesseract", "the Tesseract authors (grown at HP and Google)", "Apache-2.0", "C++",
    "https://github.com/tesseract-ocr/tesseract", "tesseract",
)  # fmt: skip

ALL: tuple[Engine, ...] = (
    PYPDF, PDFIUM, PILLOW, OXIPNG, RESVG, VTRACER, MARKITDOWN, CALAMINE, XLSXWRITER, SEGNO, ZXING, MARKDOWN_IT,
    MARKDOWNIFY, PINT, HOLIDAYS, FPDF, ORJSON, PYYAML, PYTHON, LIBREOFFICE, FFMPEG, TESSERACT,
)  # fmt: skip
