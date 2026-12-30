"""Every tool of the toolbox does its job on a real file, and a bad file never hurts the server.

No database here: these run the functions the way the product does, each in its own locked-down process.
"""
# ruff: noqa: E501 - CASES is a table, one tool to a line

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from collections.abc import Callable
from dataclasses import replace
from importlib.metadata import PackageNotFoundError, metadata
from pathlib import Path
from typing import Any

import pytest

from projectx.kernel.errors import ValidationFailed
from projectx.spine.toolbox import ai, engines, kinds, registry, runner, service
from projectx.spine.toolbox.registry import Tool
from projectx.spine.toolbox.runner import Result
from tests import toolbox_samples as s

Files = list[tuple[str, bytes]]
Case = tuple[dict[str, Any], Callable[[], Files], Callable[[Result], bool]]


def _names(r: Result) -> list[str]:
    return [f.name for f in r.files]


def _kinds(r: Result) -> list[str]:
    return [f.kind for f in r.files]


def _pages(r: Result, n: int = 0) -> int:
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(r.files[n].data)).pages)


def _picture(r: Result, n: int = 0) -> Any:
    from PIL import Image

    return Image.open(io.BytesIO(r.files[n].data))


def _none() -> Files:
    return []


def _pdf() -> Files:
    return [("report.pdf", s.pdf())]


def _photo() -> Files:
    return [("photo.jpg", s.jpg())]


def _sheet() -> Files:
    return [("people.xlsx", s.xlsx())]


def _video() -> Files:
    return [("clip.mp4", s.video())]


V2 = "Service agreement. The fee is 2,500 a month. Notice is 30 days. Either side may end it."
MARKDOWN = "# Proposal\n\nHello **world**.\n\n| a | b |\n|---|---|\n| 1 | 2 |"

CASES: dict[str, Case] = {
    # ---- PDF
    "pdf.merge": ({}, lambda: [("a.pdf", s.pdf()), ("b.pdf", s.pdf(2))], lambda r: _pages(r) == 5),
    "pdf.split": ({"into": "ranges", "ranges": "1-2, 3"}, _pdf, lambda r: [_pages(r, 0), _pages(r, 1)] == [2, 1]),
    "pdf.pick": ({"pages": "3,1"}, _pdf, lambda r: _pages(r) == 2),
    "pdf.rotate": ({"turn": "left", "pages": "1"}, _pdf, lambda r: _pages(r) == 3 and "1 page turned" in r.note),
    "pdf.compress": ({}, _pdf, lambda r: _kinds(r) == ["pdf"]),
    "pdf.lock": ({"password": "s3cret!"}, _pdf, lambda r: b"/Encrypt" in r.files[0].data),
    "pdf.unlock": ({"password": "s3cret!"}, lambda: [("l.pdf", s.locked_pdf())], lambda r: b"/Encrypt" not in r.files[0].data),
    "pdf.to_pictures": ({"type": "jpg"}, _pdf, lambda r: _kinds(r) == ["jpg"] * 3),
    "pdf.from_pictures": ({"page": "a4"}, lambda: [("a.png", s.png()), ("b.jpg", s.jpg())], lambda r: _pages(r) == 2),
    "pdf.text": ({}, _pdf, lambda r: "coffee beans" in (r.text or "") and r.data == {"pages": 3, "words": 24}),
    "pdf.stamp": ({"words": "DRAFT गोपनीय"}, _pdf, lambda r: _pages(r) == 3),
    "pdf.number": ({"style": "1 of 9"}, _pdf, lambda r: _pages(r) == 3),
    "pdf.info": ({}, _pdf, lambda r: (r.data or {}).get("pages") == 3 and (r.data or {}).get("paper") == "A4"),
    "pdf.clean": ({}, _pdf, lambda r: b"Vera Quillon" not in r.files[0].data and "author" in r.note),
    "pdf.form_fields": ({}, lambda: [("f.pdf", s.form_pdf())], lambda r: (r.data or {})["fields"][0]["name"] == "Full name"),
    "pdf.fill": ({"values": "Full name = Asha Rao"}, lambda: [("f.pdf", s.form_pdf())], lambda r: b"Asha Rao" in r.files[0].data),
    # ---- pictures
    "picture.convert": ({"to": "webp"}, lambda: [("a.png", s.png()), ("b.jpg", s.jpg())], lambda r: _kinds(r) == ["webp"] * 2),
    "picture.resize": ({"width": 300}, _photo, lambda r: _picture(r).size == (300, 225)),
    "picture.shrink": ({"how_small": "smallest"}, _photo, lambda r: len(r.files[0].data) < len(s.jpg())),
    "picture.crop": ({"shape": "tall_9_16"}, _photo, lambda r: _picture(r).size == (506, 900)),
    "picture.social": ({}, _photo, lambda r: len(r.files) == 7 and _picture(r).size == (1080, 1350)),
    "picture.clean": ({}, _photo, lambda r: not _picture(r).getexif() and b"Phone 9" not in r.files[0].data),
    "picture.turn": ({"turn": "right"}, lambda: [("a.png", s.png())], lambda r: _picture(r).size == (480, 640)),
    "picture.watermark": ({"words": "© Acme", "where": "all_over"}, _photo, lambda r: _kinds(r) == ["jpg"]),
    "picture.from_svg": ({"width": 400}, lambda: [("logo.svg", s.SVG)], lambda r: _picture(r).size == (400, 240)),
    "picture.to_svg": ({}, lambda: [("a.png", s.png())], lambda r: _kinds(r) == ["svg"] and b"<path" in r.files[0].data),
    "picture.favicon": ({}, lambda: [("a.png", s.png(600, 600))], lambda r: "favicon.ico" in _names(r) and len(r.files) == 5),
    "picture.colours": ({"how_many": 3}, lambda: [("a.png", s.png())], lambda r: len((r.data or {})["colours"]) == 3),
    "picture.info": ({}, _photo, lambda r: (r.data or {})["has_location"] is True and (r.data or {})["camera"] == "Acme Phone 9"),
    "picture.read_text": ({}, lambda: [("scan.png", s.words_picture())], lambda r: "Total due 2,000.00" in (r.text or "")),
    # ---- documents
    "doc.to_text": (
        {},
        lambda: [("a.pdf", s.pdf()), ("c.docx", s.docx()), ("s.pptx", s.pptx()), ("x.xlsx", s.xlsx())],
        lambda r: all(w in (r.text or "") for w in ("coffee beans", "Notice is 30 days", "Plan for March", "| Asha | 31 | Pune |")),
    ),
    "doc.to_pdf": ({}, lambda: [("c.docx", s.docx()), ("x.xlsx", s.xlsx()), ("n.md", b"# Hi\n\n- one\n")], lambda r: _kinds(r) == ["pdf"] * 3),
    "doc.convert": ({"to": "odt"}, lambda: [("c.docx", s.docx())], lambda r: _kinds(r) == ["odt"]),
    "doc.write": ({"text": MARKDOWN, "to": "docx", "title": "Proposal"}, _none, lambda r: _names(r) == ["Proposal.docx"] and _kinds(r) == ["docx"]),
    "doc.pdf_to_word": ({}, _pdf, lambda r: _kinds(r) == ["docx"]),
    "doc.compare": ({}, lambda: [("v1.docx", s.docx()), ("v2.docx", s.docx(V2))], lambda r: r.data == {"added": 2, "removed": 1}),
    "doc.html_to_markdown": ({"text": "<h1>Hi</h1><p>A <b>bold</b> word</p><script>x()</script>"}, _none, lambda r: r.text == "# Hi\n\nA **bold** word"),
    "doc.markdown_to_html": ({"text": "# Hi\n\n<script>x</script>"}, _none, lambda r: "<h1>Hi</h1>" in (r.text or "") and "<script>" not in (r.text or "")),
    # ---- spreadsheets and data
    "table.to_csv": ({}, _sheet, lambda r: _names(r) == ["people - People.csv", "people - Totals.csv"] and b"Chlo\xc3\xa9,28,Lyon" in r.files[0].data),
    "table.to_excel": ({}, lambda: [("p.csv", s.CSV), ("d.json", b'[{"a": 1, "b": "=1+1"}]')], lambda r: _kinds(r) == ["xlsx"] and b"=1+1" not in r.files[0].data),
    "table.to_json": ({}, _sheet, lambda r: json.loads(r.files[0].data)["People"][0] == {"name": "Asha ", "age": 31, "city": "Pune"}),
    "table.look": ({}, _sheet, lambda r: (r.data or {})["sheets"][0]["columns"][1] == {"name": "age", "holds": "number", "empty": 0}),
    "table.clean": ({}, _sheet, lambda r: r.note == "1 empty row and 1 repeated row removed."),
    "table.join": ({}, lambda: [("p.csv", s.CSV), ("q.csv", s.CSV)], lambda r: "4 rows from 2 files" in r.note),
    "data.convert": ({"to": "yaml"}, lambda: [("d.json", b'{"a": [1, 2]}')], lambda r: r.files[0].data == b"a:\n- 1\n- 2\n"),
    # ---- text
    "text.count": ({"text": "One two three. Four five!"}, _none, lambda r: (r.data or {})["words"] == 5 and (r.data or {})["sentences"] == 2),
    "text.case": ({"text": "the QUICK brown fox", "to": "Title Case"}, _none, lambda r: r.text == "The Quick Brown Fox"),
    "text.compare": ({"before": "a\nb\nc", "after": "a\nB\nc\nd"}, _none, lambda r: r.data == {"added": 2, "removed": 1}),
    "text.tidy": ({"text": "b\na\nb", "do": "remove repeated lines"}, _none, lambda r: r.text == "b\na"),
    "text.find": ({"text": "Write to a@b.co or c@d.org, a@b.co", "find": "email addresses"}, _none, lambda r: r.text == "a@b.co\nc@d.org"),
    "text.replace": ({"text": "Cat cat scat", "find": "cat", "put": "dog", "whole_words": True}, _none, lambda r: r.text == "dog dog scat"),
    "text.encode": ({"text": "héllo", "how": "to Base64"}, _none, lambda r: r.text == "aMOpbGxv"),
    "text.checksum": ({"text": "abc"}, _none, lambda r: r.note == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
    "text.random": ({"make": "password", "length": 24, "how_many": 2}, _none, lambda r: [len(x) for x in (r.text or "").split()] == [24, 24]),
    "text.filler": ({"paragraphs": 2}, _none, lambda r: (r.text or "").count("\n\n") == 1),
    "text.json": ({"text": '{"a":1}'}, _none, lambda r: r.text == '{\n  "a": 1\n}'),
    # ---- QR codes and links
    "code.qr": ({"holds": "Wi-Fi sign-in", "network": "Office", "wifi_password": "hunter22"}, _none, lambda r: _kinds(r) == ["png"]),
    "code.read": ({}, lambda: [("qr.png", s.qr())], lambda r: r.text == "https://example.com/menu"),
    "code.barcode": ({"text": "5901234123457", "kind": "EAN13"}, _none, lambda r: _kinds(r) == ["png"]),
    "link.tags": (
        {"link": "example.com/page?x=1", "source": "Newsletter", "campaign": "Spring Sale"},
        _none,
        lambda r: r.text == "https://example.com/page?x=1&utm_source=newsletter&utm_campaign=spring-sale",
    ),
    "link.clean": ({"link": "https://example.com/p?id=4&utm_source=x&fbclid=abc"}, _none, lambda r: r.text == "https://example.com/p?id=4"),
    # ---- numbers and dates
    "number.units": ({"amount": 5, "unit": "km", "into": "mile"}, _none, lambda r: r.text == "3.1069 mile"),
    "number.percent": ({"work_out": "change from X to Y, in %", "x": 80, "y": 100}, _none, lambda r: r.text == "From 80 to 100 is a rise of 25%"),
    "number.margin": ({"cost": 60, "know": "the margin I want", "margin": 40}, _none, lambda r: (r.data or {})["price"] == "100"),
    "number.tax": ({"amount": 1180, "rate": 18, "amount_is": "with tax in it"}, _none, lambda r: (r.data or {})["before_tax"] == "1,000"),
    "number.loan": ({"amount": 100000, "yearly_rate": 12, "months": 12}, _none, lambda r: (r.data or {})["each_month"] == "8,884.88"),
    "date.between": ({"start": "2027-01-01", "end": "2027-01-31", "country": "IN"}, _none, lambda r: (r.data or {})["working_days"] == 19),
    "date.add": ({"start": "2027-01-22", "days": 3, "only_working_days": True, "country": "IN"}, _none, lambda r: (r.data or {})["date"] == "2027-01-28"),
    "date.zones": (
        {"when": "2027-01-15T15:30", "here": "Asia/Kolkata", "there": "Europe/London"},
        _none,
        lambda r: (r.data or {})["times"] == [{"place": "Europe/London", "time": "Fri 15 Jan, 10:00", "from_utc": "+00:00"}],
    ),
    # ---- ZIP
    "zip.make": ({"name": "bundle"}, lambda: [("a.pdf", s.pdf()), ("a.pdf", s.pdf())], lambda r: zipfile.ZipFile(io.BytesIO(r.files[0].data)).namelist() == ["a.pdf", "a (2).pdf"]),
    "zip.open": ({}, lambda: [("z.zip", s.zip_of({"dir/a.txt": b"hi", "../../evil.txt": b"x"}))], lambda r: _names(r) == ["dir - a.txt", "evil.txt"]),
    "zip.look": ({}, lambda: [("z.zip", s.zip_of({"a.txt": b"hi"}))], lambda r: (r.data or {})["files"] == [{"file": "a.txt", "size": "2 bytes"}]),
    # ---- video and sound
    "media.convert": ({"to": "mp3"}, _video, lambda r: _kinds(r) == ["mp3"]),
    "media.shrink": ({}, _video, lambda r: _kinds(r) == ["mp4"]),
    "media.cut": ({"start": "0:01", "end": "0:02"}, _video, lambda r: _kinds(r) == ["mp4"] and "1 second kept" in r.note),
    "media.gif": ({"seconds": 2, "width": "320"}, _video, lambda r: _kinds(r) == ["gif"]),
    "media.still": ({"at": "0:01"}, _video, lambda r: _kinds(r) == ["jpg"]),
    "media.info": ({}, _video, lambda r: (r.data or {})["length"] == "0:03" and (r.data or {})["picture"] == "320 x 240"),
}  # fmt: skip


async def _run(key: str, options: dict[str, Any], files: Files) -> Result:
    tool = registry.get(key)
    assert tool is not None, key
    given = [runner.given(name, data) for name, data in files]
    return await runner.run(tool, runner.check(tool, options, given), given)


@pytest.fixture
def several_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "AT_ONCE", 4)
    runner._slots.clear()


def test_every_tool_has_a_case_here() -> None:
    assert sorted(t.key for t in registry.all_tools() if t.key not in CASES) == [], "add each to CASES"
    assert sorted(set(CASES) - {t.key for t in registry.all_tools()}) == []


async def test_every_tool_does_its_job_on_a_real_file(several_at_once: None) -> None:
    here = [t for t in registry.all_tools() if not t.missing()]

    async def one(tool: Tool) -> tuple[str, Result]:
        options, files, _ = CASES[tool.key]
        return tool.key, await _run(tool.key, options, files())

    results = await asyncio.gather(*(one(t) for t in here))
    failed = {key: r.error for key, r in results if not r.ok}
    assert failed == {}
    wrong = [f"{key}: {r.note!r} {r.text!r} {r.data!r} {_names(r)}" for key, r in results if not CASES[key][2](r)]
    assert wrong == []
    for key, r in results:
        assert r.note, f"{key} says nothing about what it did"


def test_what_a_tool_asks_for_reads_well_on_a_screen_and_to_a_model() -> None:
    for tool in registry.all_tools():
        assert tool.title[0].isupper() and not tool.title.endswith("."), tool.key
        assert tool.blurb.endswith("."), tool.key
        assert tool.engine in engines.ALL and all(e in engines.ALL for e in tool.also), tool.key
        assert (tool.files[1] > 0) == bool(tool.takes), tool.key
        schema = tool.options.model_json_schema()
        for name, prop in schema.get("properties", {}).items():
            assert prop.get("title") and prop["title"][0].isupper(), f"{tool.key}.{name}"
            for other in prop.get("when") or {}:
                assert other in schema["properties"], f"{tool.key}.{name} waits on an option that isn't there"
        d = ai.definition(tool)
        assert d["name"] == tool.key.replace(".", "_") and len(d["name"]) <= 64
        assert d["input_schema"]["type"] == "object"
        assert ("files" in d["input_schema"]["properties"]) == bool(tool.takes)
    names = [t.name for t in registry.all_tools()]
    assert len(names) == len(set(names))


def test_the_licence_we_name_is_the_one_the_package_declares() -> None:
    packages = {
        "pypdf": "pypdf", "pillow": "pillow", "markitdown": "markitdown", "calamine": "python-calamine",
        "xlsxwriter": "xlsxwriter", "zxing": "zxing-cpp", "pint": "pint", "holidays": "holidays", "fpdf2": "fpdf2",
        "resvg": "resvg-py", "vtracer": "vtracer", "oxipng": "pyoxipng", "segno": "segno",
    }  # fmt: skip
    for engine in engines.ALL:
        package = packages.get(engine.key)
        if package is None:
            continue
        try:
            meta = metadata(package)
        except PackageNotFoundError:
            pytest.fail(f"{engine.name} is named as an engine but {package} is not installed")
        declared = " ".join(
            [
                meta.get("License-Expression") or "",
                (meta.get("License") or "")[:60],
                *(meta.get_all("Classifier") or []),
            ]
        ).lower()
        first = engine.licence.lower().split(" ")[0].split("-")[0]  # "bsd", "mit", "apache", "lgpl"
        assert first in declared, f"{engine.name}: we say {engine.licence}, the package says {declared[:120]}"


def test_a_secret_is_never_written_down_and_never_waits_in_a_queue() -> None:
    lock = registry.get("pdf.lock")
    assert lock is not None
    assert service.secret_options(lock) == {"password"}
    kept = service._kept(lock, lock.options.model_validate({"password": "s3cret!"}))
    assert kept == {}
    for tool in registry.all_tools():
        if service.secret_options(tool):
            assert not service.queued(tool), f"{tool.key} has a secret, so it may not be put in the queue"
    long = registry.get("text.count")
    assert long is not None
    assert (
        len(service._kept(long, long.options.model_validate({"text": "x" * 5000}))["text"]) == service.OPTION_KEPT + 1
    )


def test_a_file_is_told_by_its_bytes_not_its_name() -> None:
    assert kinds.kind_of("holiday.jpg", s.pdf()) == "pdf"
    assert kinds.kind_of("x.docx", s.docx()) == "docx" and kinds.kind_of("x.zip", s.xlsx()) == "xlsx"
    assert kinds.kind_of("x.bin", s.png()) == "png" and kinds.kind_of("notes.md", b"# hi") == "md"
    assert kinds.kind_of("program.pdf", b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00") is None
    assert kinds.safe_name("../../etc/passwd") == "passwd" and kinds.safe_name("a<b>:c.pdf") == "a_b__c.pdf"
    with pytest.raises(ValidationFailed, match="not a kind of file"):
        runner.given("program.pdf", b"MZ\x90\x00" + b"\x00" * 64)
    with pytest.raises(ValidationFailed, match="is empty"):
        runner.given("a.pdf", b"")


def test_the_wrong_file_or_option_is_refused_in_plain_words() -> None:
    merge, lock, qr = registry.get("pdf.merge"), registry.get("pdf.lock"), registry.get("code.qr")
    assert merge and lock and qr
    pdf, png = runner.given("a.pdf", s.pdf()), runner.given("a.png", s.png())
    with pytest.raises(ValidationFailed, match="needs 2 to 30 files; it got 1"):
        runner.check(merge, {}, [pdf])
    with pytest.raises(ValidationFailed, match=r"“a\.png” is PNG"):
        runner.check(merge, {}, [pdf, png])
    with pytest.raises(ValidationFailed, match=r"“Password” \(password\) needs at least 4 characters\."):
        runner.check(lock, {"password": "abc"}, [pdf])
    with pytest.raises(ValidationFailed, match="There is no option called “shell” for this tool"):
        runner.check(lock, {"password": "abcd", "shell": "rm -rf"}, [pdf])
    tax = registry.get("number.tax")
    assert tax is not None
    for wrong, said in (
        ({}, "“Amount” (amount) is needed."),
        ({"amount": "lots"}, "“Amount” (amount) must be a number."),
        ({"amount": -5}, "“Amount” (amount) must be 0 or more."),
        (
            {"amount": 5, "amount_is": "maybe"},
            "“The amount is” (amount_is) must be one of: 'before tax' or 'with tax in it'.",
        ),
    ):
        with pytest.raises(ValidationFailed) as caught:
            runner.check(tax, wrong, [])
        assert caught.value.detail == said
    with pytest.raises(ValidationFailed, match="takes no file"):
        runner.check(qr, {"text": "x"}, [pdf])


async def test_a_broken_or_hostile_file_fails_politely(several_at_once: None) -> None:
    broken = b"%PDF-1.7\n" + b"\x00garbage" * 200
    results = await asyncio.gather(
        _run("pdf.pick", {"pages": "1"}, [("a.pdf", broken)]),
        _run("pdf.unlock", {"password": "wrong"}, [("l.pdf", s.locked_pdf())]),
        _run("pdf.merge", {}, [("a.pdf", s.pdf()), ("l.pdf", s.locked_pdf())]),
        _run("pdf.pick", {"pages": "9"}, [("a.pdf", s.pdf())]),
        _run("picture.resize", {"width": 100}, [("a.png", b"\x89PNG\r\n\x1a\n" + b"junk" * 50)]),
        _run("number.units", {"amount": 1, "unit": "kg", "into": "metre"}, []),
        _run("text.json", {"text": '{"a": 1,}'}, []),
    )
    said = [r.error for r in results]
    assert all(not r.ok for r in results)
    assert said[0] == "“a.pdf” could not be opened as a PDF. It may be damaged."
    assert said[1] == "That is not the password for “l.pdf”."
    assert said[2] == "“l.pdf” is locked with a password. Use “Remove a PDF's password” first."
    assert said[3] == "This file has 3 pages; “9” is outside that."
    assert said[4] == "“a.png” could not be opened as a picture."
    assert said[5] == "“kg” and “metre” measure different things, so one can't become the other."
    assert (said[6] or "").startswith("Not valid JSON:") and "line 1" in (said[6] or "")


def test_a_zip_made_to_blow_up_is_not_opened(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from projectx.spine.toolbox.registry import Job, NoOptions, ToolError
    from projectx.spine.toolbox.tools import archives

    bomb = s.zip_of({"big.txt": b"0" * (3 * 1024 * 1024)})  # 3 MB that packs into a few KB
    assert len(bomb) < 10_000
    monkeypatch.setattr(archives, "MAX_UNPACKED", 1024 * 1024)
    (tmp_path / "out").mkdir()
    job = Job(files=runner.in_files([runner.given("z.zip", bomb)], tmp_path), out=tmp_path / "out")
    with pytest.raises(ToolError, match="unpacks to more than 1 MB"):
        archives.open_zip(job, NoOptions())
    assert list((tmp_path / "out").iterdir()) == []


async def test_a_tool_that_hangs_is_stopped_and_its_process_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    tool = registry.get("pdf.info")
    assert tool is not None
    hanging = replace(tool, seconds=-14)  # the wait is seconds + 15: one second
    monkeypatch.setattr(runner, "child_command", lambda folder: ["sleep", "30"])
    given = [runner.given("a.pdf", s.pdf())]
    result = await runner.run(hanging, runner.check(tool, {}, given), given)
    assert not result.ok and result.error == runner.TOO_SLOW
    assert 900 <= result.took_ms < 5000


def test_the_process_is_told_nothing_it_does_not_need(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PX_SECRET_KEY", "do-not-leak")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    env = runner.child_env(tmp_path)
    assert set(env) == {"PATH", "HOME", "LANG", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "OMP_NUM_THREADS"}
    assert env["HOME"] == str(tmp_path)
    assert "do-not-leak" not in json.dumps(env) and "proxy" not in json.dumps(env).lower()
    assert runner.child_command(tmp_path)[-3:-1] == ["-m", "projectx.spine.toolbox.child"]


def test_page_ranges_read_the_way_people_write_them() -> None:
    from projectx.spine.toolbox.registry import ToolError
    from projectx.spine.toolbox.tools._common import pages

    assert pages("", 4) == [0, 1, 2, 3]
    assert pages("1-2, 4", 4) == [0, 1, 3] and pages("3-", 5) == [2, 3, 4] and pages("3-1", 5) == [2, 1, 0]
    for bad in ("0", "5", "a-b", "1-9"):
        with pytest.raises(ToolError):
            pages(bad, 4)
