"""Spreadsheets and data: Excel, CSV and JSON into one another, a quick look inside, and tidying up. calamine (Rust)
reads spreadsheets; XlsxWriter writes them."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
from typing import Any, Literal

from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.engines import CALAMINE, ORJSON, PYTHON, PYYAML, XLSXWRITER
from projectx.spine.toolbox.registry import InFile, Job, NoOptions, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import plural

Rows = list[list[Any]]
MAX_CELLS = 5_000_000
SEPARATOR = {"comma": ",", "semicolon": ";", "tab": "\t"}


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    from charset_normalizer import from_bytes

    best = from_bytes(data).best()
    return str(best) if best is not None else data.decode("latin-1")


def _plain(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return int(value)
    if isinstance(value, dt.datetime) and value.time() == dt.time(0):
        return value.date().isoformat()
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return str(value)
    return value


def read(f: InFile) -> dict[str, Rows]:
    """Every sheet of a spreadsheet, or the one table of a CSV, as rows of plain values."""
    if f.kind in ("csv", "tsv", "txt"):
        text = _decode(f.read())
        try:
            dialect: Any = csv.Sniffer().sniff(text[:20000], delimiters=",;\t|") if f.kind != "tsv" else csv.excel_tab
        except csv.Error:
            dialect = csv.excel
        rows: Rows = [list(r) for r in csv.reader(io.StringIO(text), dialect)]
        sheets = {f.stem[:31] or "Sheet1": rows}
    else:
        import warnings

        from python_calamine import CalamineError, CalamineWorkbook

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)  # about merged cells, which we don't use
                book = CalamineWorkbook.from_path(str(f.path))
            sheets = {
                name: [
                    [_plain(c) for c in row] for row in book.get_sheet_by_name(name).to_python(skip_empty_area=False)
                ]
                for name in book.sheet_names
            }
        except (CalamineError, OSError, ValueError) as exc:
            raise ToolError(f"“{f.name}” could not be opened as a spreadsheet. It may be damaged or locked.") from exc
    if sum(len(r) for rows in sheets.values() for r in rows) > MAX_CELLS:
        raise ToolError(f"“{f.name}” is too big for this tool: more than {MAX_CELLS:,} cells.")
    return sheets


def _csv(rows: Rows, separator: str = ",") -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=separator, lineterminator="\n")
    writer.writerows([["" if c is None else c for c in r] for r in rows])
    return ("\ufeff" + buffer.getvalue()).encode()  # the mark makes Excel read accents and ₹ correctly


def _number(value: Any) -> Any:
    """Text that is plainly a number becomes one; anything doubtful (a phone number, 007) stays text."""
    if not isinstance(value, str):
        return value
    v = value.strip()
    if not v or len(v) > 15 or (v[0] == "0" and len(v) > 1 and v[1] != ".") or v[0] == "+":
        return value
    try:
        return int(v) if v.lstrip("-").isdigit() else float(v) if v.replace(".", "", 1).lstrip("-").isdigit() else value
    except ValueError:
        return value


def _excel(sheets: dict[str, Rows]) -> bytes:
    import xlsxwriter

    buffer = io.BytesIO()
    book = xlsxwriter.Workbook(buffer, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    bold = book.add_format({"bold": True})
    used: set[str] = set()
    for title, rows in sheets.items():
        name = "".join(c for c in title if c not in "[]:*?/\\")[:31] or "Sheet"
        while name.lower() in used:
            name = f"{name[:28]} 2"
        used.add(name.lower())
        sheet = book.add_worksheet(name)
        for y, row in enumerate(rows):
            for x, value in enumerate(row):
                # A cell that starts with = is written as words, never as something Excel works out
                if value is None or value == "":
                    continue
                cell = _number(value)
                if isinstance(cell, str):
                    sheet.write_string(y, x, cell, bold if y == 0 else None)
                else:
                    sheet.write(y, x, cell, bold if y == 0 else None)
        if rows:
            sheet.freeze_panes(1, 0)
            sheet.autofit(400)
    book.close()
    return buffer.getvalue()


def _flat(value: Any) -> Any:
    return json.dumps(value, ensure_ascii=False) if isinstance(value, dict | list) else value


def _records(rows: Rows) -> list[dict[str, Any]]:
    rows = [r for r in rows if any(str(c).strip() for c in r if c is not None)]
    if not rows:
        return []
    heads = [str(h).strip() or f"column_{n + 1}" for n, h in enumerate(rows[0])]
    return [{h: (r[n] if n < len(r) else None) for n, h in enumerate(heads)} for r in rows[1:]]


class ToCsvIn(Options):
    separator: Literal["comma", "semicolon", "tab"] = opt(
        "comma", "Between the columns", "Comma for most programs. Semicolon for Excel in much of Europe."
    )


@tool(
    "table.to_csv",
    title="Excel into CSV",
    blurb="A spreadsheet becomes a plain CSV file that any program can read. Each sheet becomes its own file.",
    engine=CALAMINE,
    takes=kinds.SHEET,
    files=(1, 20),
    options=ToCsvIn,
    gives="files",
    keywords=("xlsx to csv", "xls to csv", "export csv"),
)
def to_csv(job: Job, o: ToCsvIn) -> Out:
    made = 0
    for f in job.files:
        sheets = {n: r for n, r in read(f).items() if r}
        for name, rows in sheets.items():
            job.save(
                f"{f.stem}.csv" if len(sheets) == 1 else f"{f.stem} - {name}.csv", _csv(rows, SEPARATOR[o.separator])
            )
            made += 1
    return Out(note=f"{plural(made, 'sheet')} made into CSV.")


@tool(
    "table.to_excel",
    title="CSV or JSON into Excel",
    blurb="Plain data becomes an Excel file with a bold first row and columns wide enough to read. "
    "Several files become sheets of one workbook.",
    engine=XLSXWRITER,
    takes=("csv", "tsv", "json"),
    files=(1, 20),
    keywords=("csv to xlsx", "csv to excel", "json to excel", "open csv in excel"),
)
def to_excel(job: Job, o: NoOptions) -> Out:
    sheets: dict[str, Rows] = {}
    for f in job.files:
        if f.kind == "json":
            try:
                loaded = json.loads(_decode(f.read()))
            except json.JSONDecodeError as exc:
                raise ToolError(f"“{f.name}” is not valid JSON (line {exc.lineno}).") from exc
            items = (
                loaded
                if isinstance(loaded, list)
                else next((v for v in loaded.values() if isinstance(v, list)), [loaded])
                if isinstance(loaded, dict)
                else [loaded]
            )
            heads: list[str] = []
            for item in items:
                for key in item if isinstance(item, dict) else ():
                    if key not in heads:
                        heads.append(str(key))
            rows: Rows = [
                heads or ["value"],
                *[[_flat(i.get(h)) for h in heads] if isinstance(i, dict) else [_flat(i)] for i in items],
            ]
        else:
            rows = next(iter(read(f).values()))
        sheets[f.stem if f.stem not in sheets else f"{f.stem} {len(sheets) + 1}"] = rows
    name = job.one.stem if len(job.files) == 1 else "workbook"
    job.save(f"{name}.xlsx", _excel(sheets))
    return Out(note=f"{plural(len(sheets), 'sheet')}, {sum(len(r) for r in sheets.values()):,} rows.")


@tool(
    "table.to_json",
    title="Excel or CSV into JSON",
    blurb="Each row becomes a record named by the first row's headings: the form programs and the AI like best.",
    engine=CALAMINE,
    also=(ORJSON,),
    takes=kinds.TABLE,
    gives="file",
    keywords=("csv to json", "xlsx to json", "rows to records"),
)
def to_json(job: Job, o: NoOptions) -> Out:
    import orjson

    f = job.one
    sheets = {name: _records(rows) for name, rows in read(f).items()}
    sheets = {n: r for n, r in sheets.items() if r}
    out: Any = next(iter(sheets.values())) if len(sheets) == 1 else sheets
    job.save(f"{f.stem}.json", orjson.dumps(out, option=orjson.OPT_INDENT_2 | orjson.OPT_NON_STR_KEYS, default=str))
    return Out(note=f"{sum(len(r) for r in sheets.values()):,} records.")


def _type(values: list[Any]) -> str:
    seen = {type(_number(v)).__name__ for v in values if v not in (None, "")}
    if not seen:
        return "empty"
    if seen <= {"int", "float"}:
        return "number"
    return "text" if len(seen) == 1 else "mixed"


@tool(
    "table.look",
    title="A quick look inside a spreadsheet",
    blurb="Its sheets, how many rows, what each column holds and the first few rows, without opening Excel. "
    "The AI uses this before it works with your data.",
    engine=CALAMINE,
    takes=kinds.TABLE,
    gives="facts",
    keywords=("preview", "summary", "columns", "profile", "inspect"),
)
def look(job: Job, o: NoOptions) -> Out:
    f = job.one
    out: list[dict[str, Any]] = []
    for name, every in read(f).items():
        rows = [r for r in every if any(str(c).strip() for c in r if c is not None)]
        if not rows:
            continue
        width = max(len(r) for r in rows)
        heads = [str(h).strip() or f"column {n + 1}" for n, h in enumerate([*rows[0], *[""] * (width - len(rows[0]))])]
        columns = []
        for n, head in enumerate(heads):
            values = [r[n] if n < len(r) else None for r in rows[1:]]
            columns.append({"name": head, "holds": _type(values), "empty": sum(1 for v in values if v in (None, ""))})
        out.append(
            {
                "sheet": name,
                "rows": len(rows) - 1,
                "columns": columns,
                "first_rows": [[str(c)[:80] for c in r] for r in rows[1:6]],
            }
        )
    if not out:
        return Out(note="This file has no data in it.", data={"sheets": []})
    return Out(
        note="; ".join(f"{s['sheet']}: {s['rows']:,} rows, {len(s['columns'])} columns" for s in out[:6]),
        data={"sheets": out},
    )


class TidyIn(Options):
    drop_repeated_rows: bool = opt(True, "Remove rows that appear twice")


@tool(
    "table.clean",
    title="Tidy a spreadsheet",
    blurb="Removes empty rows and columns and stray spaces, and rows that appear twice.",
    engine=CALAMINE,
    also=(XLSXWRITER,),
    takes=kinds.TABLE,
    options=TidyIn,
    keywords=("deduplicate", "remove duplicates", "trim", "clean data", "blank rows"),
)
def clean(job: Job, o: TidyIn) -> Out:
    f = job.one
    done: dict[str, Rows] = {}
    gone = repeated = 0
    for name, every in read(f).items():
        rows = [[c.strip() if isinstance(c, str) else c for c in r] for r in every]
        kept = [r for r in rows if any(c not in (None, "") for c in r)]
        gone += len(rows) - len(kept)
        width = max((len(r) for r in kept), default=0)
        kept = [[*r, *[None] * (width - len(r))] for r in kept]
        keep = [n for n in range(width) if any(r[n] not in (None, "") for r in kept)]
        kept = [[r[n] for n in keep] for r in kept]
        if o.drop_repeated_rows:
            seen: set[tuple[str, ...]] = set()
            unique = []
            for r in kept:
                key = tuple(str(c) for c in r)
                if key not in seen:
                    seen.add(key)
                    unique.append(r)
            repeated += len(kept) - len(unique)
            kept = unique
        if kept:
            done[name] = kept
    if not done:
        raise ToolError("This file has no data in it.")
    if f.kind in ("csv", "tsv"):
        job.save(f"{f.stem} (tidy).csv", _csv(next(iter(done.values()))))
    else:
        job.save(f"{f.stem} (tidy).xlsx", _excel(done))
    return Out(note=f"{plural(gone, 'empty row')} and {plural(repeated, 'repeated row')} removed.")


class StackIn(Options):
    say_which_file: bool = opt(True, "Add a column saying which file each row came from")


@tool(
    "table.join",
    title="Stack spreadsheets into one",
    blurb="Several files with the same columns (one a month, one a branch) become one table.",
    engine=CALAMINE,
    also=(XLSXWRITER,),
    takes=kinds.TABLE,
    files=(2, 30),
    options=StackIn,
    keywords=("merge csv", "combine excel", "append", "concatenate"),
)
def join(job: Job, o: StackIn) -> Out:
    heads: list[str] = []
    all_records: list[tuple[str, dict[str, Any]]] = []
    for f in job.files:
        for record in _records(next(iter(read(f).values()))):
            for key in record:
                if key not in heads:
                    heads.append(key)
            all_records.append((f.name, record))
    if not all_records:
        raise ToolError("These files have no rows.")
    top = [*heads, "from file"] if o.say_which_file else heads
    rows: Rows = [
        top,
        *[[r.get(h) for h in heads] + ([source] if o.say_which_file else []) for source, r in all_records],
    ]
    job.save("stacked.xlsx", _excel({"All rows": rows}))
    return Out(note=f"{len(all_records):,} rows from {plural(len(job.files), 'file')}, {len(heads)} columns.")


class DataIn(Options):
    to: Literal["json", "yaml"] = opt("json", "Change into")


@tool(
    "data.convert",
    title="JSON into YAML and back",
    blurb="The two ways settings and data files are written, one into the other, neatly laid out.",
    engine=PYYAML,
    also=(PYTHON,),
    takes=("json", "yaml"),
    options=DataIn,
    keywords=("yaml to json", "json to yaml", "yml", "format json", "pretty"),
)
def convert(job: Job, o: DataIn) -> Out:
    import yaml

    f = job.one
    text = _decode(f.read())
    try:
        loaded = json.loads(text) if f.kind == "json" else yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ToolError(f"“{f.name}” has a mistake in it and can't be read: {str(exc).splitlines()[0][:160]}") from exc
    if o.to == "json":
        out = json.dumps(loaded, indent=2, ensure_ascii=False, default=str)
    else:
        out = yaml.safe_dump(loaded, sort_keys=False, allow_unicode=True)
    job.save(f"{f.stem}.{o.to}", out.encode())
    return Out(note=f"Written as {kinds.says((o.to,))}.")
