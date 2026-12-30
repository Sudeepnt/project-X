# The toolbox: everyday tools, built in

A business should not have to leave Project X to join two PDFs, turn a Word file into a PDF, shrink a picture, read a
scan, make a QR code or cut a video. The toolbox is those tools, 78 of them, in one place. The same functions serve
three callers:

- **a person**, on the Toolbox page (`/b/<id>/toolbox`);
- **the AI**, which is told each function's name, what it does and what it takes, and calls the function instead of
  doing the work in its head;
- **our own code**, wherever a department needs a file read or changed.

The code is `backend/src/projectx/spine/toolbox/` and `web/src/components/toolbox/`.

## Nothing is written from scratch

Each function is a few lines over a library or program that many people already rely on. `engines.py` names each one,
who makes it, its licence and what it is written in; a test fails if the licence written there is not the one the
installed package declares. Our own employees see the same list on the desk ("What they are built on").

| For | Built on | By | Written in |
|---|---|---|---|
| PDF structure: join, split, lock, fill | pypdf | the pypdf developers | Python |
| Drawing PDF pages, reading their words | PDFium | Google | C++ |
| Reading any file as text | MarkItDown | Microsoft | Python |
| Word, Excel, PowerPoint into PDF and into one another | LibreOffice | The Document Foundation | C++ |
| Pictures | Pillow | the Pillow team | C |
| Shrinking PNGs | oxipng | the oxipng developers | **Rust** |
| SVG into PNG | resvg | the Linebender project | **Rust** |
| Picture into SVG | VTracer | Vision Cortex | **Rust** |
| Reading spreadsheets | calamine | the calamine developers | **Rust** |
| Writing spreadsheets | XlsxWriter | the XlsxWriter project | Python |
| QR codes | Segno | the Segno project | Python |
| Reading and writing barcodes | ZXing-C++ | the ZXing authors (started at Google) | C++ |
| Words in a scan (OCR) | Tesseract | the Tesseract authors (grown at HP and Google) | C++ |
| Video and sound | FFmpeg | the FFmpeg developers | C |
| Units | Pint | the Pint developers | Python |
| Public holidays | holidays | the holidays contributors | Python |

Left out on purpose: PyMuPDF and Ghostscript (their licence, AGPL, would oblige us to publish our own code), and
iPhone photos (HEIC) until the licence of the encoder that ships with the reader is checked.

## The tools

- **PDF (16):** join, split, keep or reorder pages, turn, make smaller, lock, unlock, pages as pictures, pictures
  into a PDF, take the words out, stamp a word across, page numbers, what is in it, remove hidden details, list a
  form's boxes, fill a form.
- **Pictures (14):** change type, resize, make smaller, crop, every social size, remove hidden details, turn,
  write your name on them, SVG to PNG, picture to SVG, website icon set, main colours, what is in it, read the words
  in a picture or scan.
- **Documents (8):** read any file as text, office files into PDF, change a document's type, text into a Word file
  or PDF, PDF into Word, what changed between two documents, web page code into text, Markdown into web page code.
- **Spreadsheets and data (7):** Excel to CSV, CSV or JSON to Excel, to JSON, a quick look inside, tidy, stack
  several into one, JSON and YAML.
- **Text (11):** count, capitals, compare, tidy, pull out emails and links, find and replace, encode, fingerprint,
  passwords and IDs, filler text, check JSON.
- **QR codes and links (5):** make a QR code, read one, make a barcode, campaign tags on a link, strip tracking.
- **Numbers and dates (8):** units, percentages, margin and price, tax, loan payment, days between dates, a date
  some days from now, a time in other time zones.
- **Video and sound (6):** change type, make smaller, cut a part, video to GIF, a still picture, what is in it.
- **ZIP (3):** make, open, look inside.

## How a function runs

1. `registry.py` is the one list. A function is a plain Python function decorated with `@tool`. It takes the files it
   was given and its own options, already checked, and returns a sentence, words, facts, or files.
2. `runner.py` runs it. A function that opens no file runs at once. One that opens a file from outside, or starts a
   program, runs in **a process of its own** (`child.py`): no keys, no database, no settings; limits on time, memory
   and file size; and no network at all where the machine lets an ordinary process switch it off. A crash, a hang or a
   file built to fill the memory ends that process, not the product.
3. `service.py` is everything around it for a business: a daily ceiling, the folder where what was made is kept
   (`toolbox/<business>/`, a week), the record of each use (`tool_runs`, a month), and one line in the permanent
   record when a file was worked on. The files a person hands in are never kept. A password typed into a tool is used
   and never written down, and a tool that takes a password is never put in the queue.
4. Quick work answers in the request. Heavy work (more than a minute allowed) goes to the job queue, and the page
   waits for it.

A file is told by its bytes, not its name (`kinds.py`). A web page or drawing a tool made is only ever downloaded,
never shown by our own address, because a browser would run what is inside it.

## How the AI uses it

A model is good with words and poor at exact work. So it is not asked to add up, count days or change a file.

- `ai.definitions()` gives every function as a name, a description and a JSON Schema of its inputs: the shape every
  current model API takes for tools, and the shape the Model Context Protocol uses.
  `GET /api/v1/b/<id>/toolbox/functions`.
- `ai.call()` runs one. A wrong call is answered with what was wrong, never refused, so the model corrects itself.
  `POST /api/v1/b/<id>/toolbox/functions/<name>`. Files are passed by the id an earlier result gave, so one
  function's output is the next one's input.
- **The assistant** (`spine/assistant`) has a step called `use_tool`. Asked "what is 1,180 before 18% tax", it calls
  `number_tax`. Its prompt lists the functions that need no file.
- **Connected apps** (`spine/apps/actions.py`): a PDF, Word or PowerPoint file in Google Drive is fetched and read by
  `doc.to_text`, so the AI gets words, not bytes.
- **Any department's code:** `await service.run_now(services, business_id, "doc.write", {...}, who=Who("ai", None, "<agent>"))`.

Every use records who it was: a person, the AI (and which part of the team), or our own code.

## Adding a tool

Write the function in `tools/`, decorate it, and add its case to `CASES` in `tests/test_toolbox_tools.py` (a test
fails until you do). That is all: the page draws its form from the options, and the AI is told about it.

```python
class TurnIn(Options):
    turn: Literal["right", "left", "upside_down"] = opt("right", "Which way")
    pages: str = opt("", "Which pages", "Leave empty for every page. Or like 1-3, 7.")

@tool("pdf.rotate", title="Turn PDF pages", blurb="Turn pages that are sideways or upside down.",
      engine=PYPDF, takes=("pdf",), options=TurnIn, keywords=("rotate", "sideways"))
def rotate(job: Job, o: TurnIn) -> Out:
    ...
    job.save("turned.pdf", data)
    return Out(note="2 pages turned.")
```

`opt(default, label, hint)` is one option: the label a person sees and the hint under it (the AI reads both).
`secret=True`: never kept or shown back. `long=True`: a box of several lines. `when={"into": "ranges"}`: only asked
while another option has that value. Raise `ToolError("…")` for anything the person can understand and fix.

## A function in another language

What a function does is fixed by its key, its version and its inputs, not by what is behind it. The contract of the
separate process is small and has nothing of Python in it:

- it is started with one folder;
- `job.json` says which function, with which options, on which files in `in/`, and the limits;
- it writes its results to `out/` and `result.json` (`ok`, `note`, `text`, `data`, `files`, or `error`).

So one function, or all of them, can be moved to a small program written in Rust or anything else, and nothing that
calls it changes: not the page, not the AI, not the record. Today the heavy lifting in four groups of tools is already
done by Rust code others wrote and maintain (the table above), which costs us no toolchain of our own. The desk page
"How they run" lists the functions by the machine time they cost, most first: that is the list to pick from when
moving one to a faster engine is worth it.

## For our own employees

`/desk/toolbox`: the same tools to use (what they make comes straight back and nothing is kept), how each ran in the
last 30 days across every business (counts and times only, never a file or a word), what this server is missing, and
what each tool is built on. `tool_use` holds those counts, with no business in it.

## What the server needs

The Docker image installs LibreOffice (without its windows), FFmpeg and Tesseract. Where a program is missing, its
tools show as "Not set up here yet" and say which program they need; everything else works.

## Where this is heading, and what is left

This is the "functions" layer of a system like Palantir Foundry: typed, versioned functions that people, the AI and
other code call the same way. What it does not do yet, on purpose:

- **Bind functions to the things of the business.** Today a function takes files and options. When the model of the
  business (the ontology) is ready, a function also declares which kinds of thing it takes and gives ("a contract",
  "an invoice"), and becomes an action on that thing. The place for it is `Tool`: one more field.
- **Serve the list to AI tools outside Project X** over the Model Context Protocol. The list is already in that
  shape; what is missing is a key for an outside caller.
- Live exchange rates, speech to text, web page to PDF, iPhone photos (HEIC): each is one function when wanted.
