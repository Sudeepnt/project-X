"""Documents: read any file as text, and change Word, Excel, PowerPoint, web pages and plain text into one another
or into a PDF. Microsoft's MarkItDown reads files; LibreOffice converts them, as it does behind most of the
"Word to PDF" sites."""

from __future__ import annotations

import difflib
import html as html_lib
import re
from pathlib import Path
from typing import Literal

from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.engines import CALAMINE, LIBREOFFICE, MARKDOWN_IT, MARKDOWNIFY, MARKITDOWN, PDFIUM, PYTHON
from projectx.spine.toolbox.registry import InFile, Job, NoOptions, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import plural, program

OFFICE = (*kinds.WORD, *kinds.SHEET, *kinds.SLIDES)
READABLE = ("pdf", *OFFICE, "csv", "tsv", "txt", "md", "html", "json", "yaml", "xml", "epub", "zip")
OLD_OR_OPEN = ("doc", "odt", "rtf", "ppt", "odp")  # kinds MarkItDown doesn't read: LibreOffice makes them modern first
FAMILY = {
    **dict.fromkeys(kinds.WORD, "word"), "txt": "word", "html": "word", "md": "word",
    **dict.fromkeys(kinds.SHEET, "sheet"), "csv": "sheet", "tsv": "sheet",
    **dict.fromkeys(kinds.SLIDES, "slides"),
}  # fmt: skip
FILTER = {
    "docx": 'docx:"MS Word 2007 XML"',
    "xlsx": 'xlsx:"Calc MS Excel 2007 XML"',
    "pptx": 'pptx:"Impress MS PowerPoint 2007 XML"',
}
PAGE_STYLE = (
    "<style>body{font-family:'Liberation Sans',Arial,sans-serif;font-size:11pt;line-height:1.45;color:#1a1a1a}"
    "h1{font-size:20pt;margin:0 0 8pt}h2{font-size:15pt;margin:14pt 0 6pt}h3{font-size:12.5pt;margin:12pt 0 4pt}"
    "table{border-collapse:collapse}td,th{border:1px solid #999;padding:4pt 7pt;text-align:left}"
    "code,pre{font-family:'Liberation Mono',monospace;font-size:10pt}blockquote{margin-left:14pt;color:#444}</style>"
)
_REMOTE = re.compile(
    r"""\s(src|href|background|poster|data)\s*=\s*(["'])\s*(?:https?:|ftp:|file:|//)[^"']*\2""", re.IGNORECASE
)
_SCRIPT = re.compile(r"<(script|iframe|object|embed|link|meta)\b[^>]*>(?:.*?</\1>)?", re.IGNORECASE | re.DOTALL)


def office(source: Path, to: str, out: Path, *, seconds: int = 90, infilter: str = "") -> Path:
    """LibreOffice changes one file into another kind. Returns the new file."""
    args = ["soffice", "--headless", "--norestore", "--nolockcheck", "--nodefault"]
    if infilter:
        args.append(f"--infilter={infilter}")
    args += ["--convert-to", FILTER.get(to, to).replace('"', ""), "--outdir", str(out), str(source)]
    done = program(args, seconds=seconds, cwd=out)
    made = out / f"{source.stem}.{to}"
    if done.returncode != 0 or not made.is_file() or made.stat().st_size == 0:
        raise ToolError("This file could not be converted. It may be damaged, or locked with a password.")
    return made


def page_from_markdown(markdown: str, title: str = "") -> str:
    """Markdown as a whole web page, plain and printable. Raw HTML inside the Markdown is shown as text, not run."""
    from markdown_it import MarkdownIt

    body = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough").render(markdown)
    head = f"<title>{html_lib.escape(title)}</title>" if title else ""
    return f'<!doctype html><html><head><meta charset="utf-8">{head}{PAGE_STYLE}</head><body>{body}</body></html>'


def harmless(page: str) -> str:
    """A web page with nothing that runs and nothing fetched from outside while it is converted."""
    return _REMOTE.sub("", _SCRIPT.sub("", page))


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def _sheets_as_text(f: InFile) -> str:
    from projectx.spine.toolbox.tools.tables import read

    parts = []
    for name, every in read(f).items():
        rows = [r for r in every if any(str(c).strip() for c in r)][:2000]
        if not rows:
            continue
        width = max(len(r) for r in rows)
        lines = ["| " + " | ".join(_cell(c) for c in [*r, *[""] * (width - len(r))]) + " |" for r in rows]
        lines.insert(1, "| " + " | ".join(["---"] * width) + " |")
        parts.append(f"## {name}\n\n" + "\n".join(lines))
    return "\n\n".join(parts)


def as_text(f: InFile, work: Path) -> str:
    """Any readable file as Markdown text."""
    if f.kind in kinds.SHEET or f.kind in ("csv", "tsv"):
        return _sheets_as_text(f)
    if f.kind in ("txt", "md"):
        return f.read().decode("utf-8-sig", "replace")
    source, kind = f.path, f.kind
    if kind in OLD_OR_OPEN:
        kind = "pptx" if kind in ("ppt", "odp") else "docx"
        source = office(f.path, kind, work)
    from markitdown import MarkItDown, StreamInfo
    from markitdown._exceptions import MarkItDownException

    try:
        with source.open("rb") as stream:
            result = MarkItDown(enable_plugins=False).convert_stream(
                stream, stream_info=StreamInfo(extension=f".{kind}")
            )
    except MarkItDownException as exc:
        raise ToolError(f"“{f.name}” could not be read. It may be damaged, or locked with a password.") from exc
    return (result.text_content or "").replace("\x0c", "\n\n").strip()


@tool(
    "doc.to_text",
    title="Read any file as text",
    blurb="PDF, Word, PowerPoint, Excel, web page, e-book or ZIP: the words inside, with headings and tables kept. "
    "This is how the AI reads a file.",
    engine=MARKITDOWN,
    also=(CALAMINE, LIBREOFFICE),
    takes=READABLE,
    files=(1, 20),
    gives="text",
    seconds=180,
    keywords=("extract text", "pdf to text", "word to text", "markdown", "read file", "ocr"),
)
def to_text(job: Job, o: NoOptions) -> Out:
    work = job.out.parent / "tmp"
    parts = []
    for f in job.files:
        body = as_text(f, work)
        job.save(f"{f.stem}.md", body.encode())
        parts.append(f"# {f.name}\n\n{body}" if len(job.files) > 1 else body)
    text = "\n\n".join(parts)
    words = len(text.split())
    if not words:
        return Out(note="No words were found. If this is a scan, use “Read the words in a picture or scan”.", text="")
    return Out(note=f"{words:,} words from {plural(len(job.files), 'file')}.", text=text, data={"words": words})


@tool(
    "doc.to_pdf",
    title="Word, Excel or PowerPoint into PDF",
    blurb="Any office file, web page or text file becomes a PDF that looks the same on every screen.",
    engine=LIBREOFFICE,
    also=(MARKDOWN_IT,),
    takes=(*OFFICE, "txt", "md", "html", "csv"),
    files=(1, 20),
    gives="files",
    seconds=240,
    keywords=("word to pdf", "docx to pdf", "excel to pdf", "ppt to pdf", "save as pdf", "export pdf"),
)
def to_pdf(job: Job, o: NoOptions) -> Out:
    work = job.out.parent / "tmp"
    for n, f in enumerate(job.files):
        source = f.path
        if f.kind in ("md", "html"):
            raw = f.read().decode("utf-8-sig", "replace")
            source = work / f"page{n}.html"
            source.write_text(page_from_markdown(raw, f.stem) if f.kind == "md" else harmless(raw), encoding="utf-8")
        target = work / f"pdf{n}"
        target.mkdir(exist_ok=True)
        made = office(source, "pdf", target, seconds=120)
        job.save(f"{f.stem}.pdf", made.read_bytes())
    return Out(note=f"{plural(len(job.files), 'file')} made into PDF.")


class ChangeIn(Options):
    to: Literal["docx", "odt", "rtf", "txt", "html", "xlsx", "ods", "csv", "pptx", "odp"] = opt(
        "docx", "Change into", "Word (docx), OpenDocument (odt, ods, odp), Excel (xlsx), PowerPoint (pptx), or plain."
    )


@tool(
    "doc.convert",
    title="Change a document's type",
    blurb="Old Word, Excel and PowerPoint files into new ones, Microsoft files into OpenDocument and back, "
    "a document into plain text or a web page.",
    engine=LIBREOFFICE,
    takes=(*OFFICE, "txt", "html", "csv"),
    files=(1, 20),
    options=ChangeIn,
    gives="files",
    seconds=240,
    keywords=("doc to docx", "xls to xlsx", "odt", "open office", "word to text", "convert document"),
)
def convert(job: Job, o: ChangeIn) -> Out:
    work = job.out.parent / "tmp"
    wanted = FAMILY[o.to]
    for n, f in enumerate(job.files):
        if FAMILY.get(f.kind) != wanted:
            raise ToolError(f"“{f.name}” is {kinds.says((f.kind,))}, which can't become {kinds.says((o.to,))}.")
        if f.kind == o.to:
            raise ToolError(f"“{f.name}” is already {kinds.says((o.to,))}.")
        source = f.path
        if f.kind == "html":
            source = work / f"page{n}.html"
            source.write_text(harmless(f.read().decode("utf-8-sig", "replace")), encoding="utf-8")
        target = work / f"to{n}"
        target.mkdir(exist_ok=True)
        to = "txt:Text (encoded):UTF8" if o.to == "txt" else o.to
        made = office(source, to, target) if o.to != "txt" else _as_txt(source, target)
        job.save(f"{f.stem}.{o.to}", made.read_bytes())
    return Out(note=f"{plural(len(job.files), 'file')} changed into {kinds.says((o.to,))}.")


def _as_txt(source: Path, target: Path) -> Path:
    args = [
        "soffice",
        "--headless",
        "--norestore",
        "--nolockcheck",
        "--convert-to",
        "txt:Text (encoded):UTF8",
        "--outdir",
        str(target),
        str(source),
    ]
    done = program(args, seconds=90, cwd=target)
    made = target / f"{source.stem}.txt"
    if done.returncode != 0 or not made.is_file():
        raise ToolError("This file could not be converted. It may be damaged, or locked with a password.")
    return made


class WriteIn(Options):
    text: str = opt(
        "", "The text", "Plain text or Markdown: # for a heading, - for a list, **bold**. Or add a text file instead.",
        long=True, max_length=400_000,
    )  # fmt: skip
    to: Literal["docx", "pdf", "odt", "html"] = opt(
        "docx", "Make a", "A Word file, a PDF, an OpenDocument file or a web page."
    )
    title: str = opt("", "File name", "Without the ending. Left empty, it is called document.", max_length=80)


@tool(
    "doc.write",
    title="Text into a Word file or PDF",
    blurb="Turns written text, with its headings, lists and tables, into a proper Word file or PDF. "
    "This is how the AI hands over something it wrote.",
    engine=LIBREOFFICE,
    also=(MARKDOWN_IT,),
    takes=("md", "txt"),
    files=(0, 1),
    options=WriteIn,
    seconds=120,
    keywords=("markdown to word", "markdown to pdf", "make a document", "text to pdf", "export"),
)
def write(job: Job, o: WriteIn) -> Out:
    text = job.one.read().decode("utf-8-sig", "replace") if job.files else o.text
    if not text.strip():
        raise ToolError("There is no text to put in the document.")
    name = kinds.safe_name(o.title or (job.one.stem if job.files else "document"), "document")
    page = page_from_markdown(text, name)
    if o.to == "html":
        job.save(f"{name}.html", page.encode())
        return Out(note="A web page of your text.")
    work = job.out.parent / "tmp"
    source = work / "document.html"
    source.write_text(page, encoding="utf-8")
    made = _web_pdf(source, work) if o.to == "pdf" else office(source, o.to, work)
    job.save(f"{name}.{o.to}", made.read_bytes())
    return Out(note=f"{len(text.split()):,} words in a {kinds.says((o.to,))} file.")


def _web_pdf(source: Path, work: Path) -> Path:
    docx = office(source, "docx", work)  # through Word first, so the PDF has real pages and margins
    return office(docx, "pdf", work)


@tool(
    "doc.pdf_to_word",
    title="PDF into a Word file",
    blurb="Makes a Word file you can edit from a PDF. Works best on plain pages of text; a busy layout comes out as "
    "separate boxes.",
    engine=LIBREOFFICE,
    takes=("pdf",),
    seconds=180,
    keywords=("pdf to docx", "edit pdf", "pdf to doc"),
)
def pdf_to_word(job: Job, o: NoOptions) -> Out:
    f = job.one
    made = office(f.path, "docx", job.out.parent / "tmp", seconds=150, infilter="writer_pdf_import")
    job.save(f"{f.stem}.docx", made.read_bytes())
    return Out(note="A Word file to edit. Check it against the PDF: layouts don't always survive.")


@tool(
    "doc.compare",
    title="What changed between two documents",
    blurb="Two versions of a contract, a proposal or any document: every line added, removed or changed.",
    engine=MARKITDOWN,
    also=(PYTHON, PDFIUM),
    takes=READABLE,
    files=(2, 2),
    gives="text",
    seconds=180,
    keywords=("redline", "diff", "versions", "track changes", "compare pdf", "compare contracts"),
)
def compare(job: Job, o: NoOptions) -> Out:
    work = job.out.parent / "tmp"
    old, new = job.files
    before = [line.rstrip() for line in as_text(old, work).splitlines() if line.strip()]
    after = [line.rstrip() for line in as_text(new, work).splitlines() if line.strip()]
    changes = list(difflib.unified_diff(before, after, fromfile=old.name, tofile=new.name, lineterm="", n=1))
    added = sum(1 for line in changes[2:] if line.startswith("+"))
    removed = sum(1 for line in changes[2:] if line.startswith("-"))
    if not added and not removed:
        return Out(note="The words in the two files are the same.", text="", data={"added": 0, "removed": 0})
    side_by_side = difflib.HtmlDiff(wrapcolumn=70).make_file(
        before, after, old.name, new.name, context=True, numlines=1
    )
    job.save("what changed.html", side_by_side.encode())
    body = "\n".join(changes)
    return Out(
        note=f"{plural(added, 'line')} added or changed, {plural(removed, 'line')} removed or replaced.",
        text=body,
        data={"added": added, "removed": removed},
    )


class WebIn(Options):
    text: str = opt(..., "The web page's code (HTML)", long=True, min_length=1, max_length=2_000_000)


@tool(
    "doc.html_to_markdown",
    title="Web page code into plain text",
    blurb="Strips a web page's code down to its words, keeping headings, lists and links.",
    engine=MARKDOWNIFY,
    options=WebIn,
    gives="text",
    keywords=("html to markdown", "html to text", "strip tags", "clean html"),
)
def html_to_markdown(job: Job, o: WebIn) -> Out:
    from bs4 import BeautifulSoup
    from markdownify import markdownify

    soup = BeautifulSoup(o.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    out = re.sub(r"\n{3,}", "\n\n", markdownify(str(soup), heading_style="ATX")).strip()
    return Out(note=f"{len(out.split()):,} words.", text=out)


class MarkdownIn(Options):
    text: str = opt(..., "The text (Markdown)", long=True, min_length=1, max_length=2_000_000)


@tool(
    "doc.markdown_to_html",
    title="Markdown into web page code",
    blurb="Text written with # headings and - lists becomes HTML for a website or an email.",
    engine=MARKDOWN_IT,
    options=MarkdownIn,
    gives="text",
    keywords=("markdown to html", "md to html"),
)
def markdown_to_html(job: Job, o: MarkdownIn) -> Out:
    from markdown_it import MarkdownIt

    out = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough").render(o.text).strip()
    return Out(note="HTML, ready to paste.", text=out)
