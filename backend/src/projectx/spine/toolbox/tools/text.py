"""Text: count, change case, compare, tidy, find things in it, encode, make passwords. Python's own library does all
of it, and none of it opens a file, so these run at once."""

from __future__ import annotations

import base64
import binascii
import difflib
import hashlib
import html
import json
import re
import secrets
import string
import urllib.parse
import uuid
from typing import Literal

from projectx.spine.toolbox import kinds
from projectx.spine.toolbox.engines import PYTHON
from projectx.spine.toolbox.registry import Job, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import plural, size

BIG = 2_000_000


def _text(title: str = "The text", hint: str = "") -> str:
    return opt(..., title, hint, long=True, min_length=1, max_length=BIG)  # type: ignore[no-any-return]


class TextIn(Options):
    text: str = _text()


@tool(
    "text.count",
    title="Count words and characters",
    blurb="Words, characters, sentences and how long it takes to read or to say aloud.",
    engine=PYTHON,
    options=TextIn,
    gives="facts",
    keywords=("word count", "character count", "reading time", "length"),
)
def count(job: Job, o: TextIn) -> Out:
    words = len(o.text.split())
    data = {
        "words": words,
        "characters": len(o.text),
        "characters_without_spaces": len(re.sub(r"\s", "", o.text)),
        "sentences": len(re.findall(r"[^.!?।]+[.!?।]+|\S[^.!?।]*$", o.text.strip())),
        "paragraphs": len([p for p in re.split(r"\n\s*\n", o.text) if p.strip()]),
        "lines": len(o.text.splitlines()),
        "minutes_to_read": round(words / 230, 1),
        "minutes_to_say": round(words / 140, 1),
    }
    return Out(note=f"{words:,} words, {len(o.text):,} characters.", data=data)


class CaseIn(Options):
    text: str = _text()
    to: Literal["UPPER CASE", "lower case", "Title Case", "Sentence case", "snake_case", "kebab-case", "camelCase"] = (
        opt("Sentence case", "Change to")
    )


_SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to", "with"}


@tool(
    "text.case",
    title="Change capital letters",
    blurb="ALL CAPITALS into normal writing, a headline into Title Case, or words into a name with no spaces.",
    engine=PYTHON,
    options=CaseIn,
    gives="text",
    keywords=("uppercase", "lowercase", "title case", "capitalise", "slug", "caps lock"),
)
def case(job: Job, o: CaseIn) -> Out:
    t = o.text
    if o.to == "UPPER CASE":
        out = t.upper()
    elif o.to == "lower case":
        out = t.lower()
    elif o.to == "Title Case":
        words = re.split(r"(\s+)", t.lower())
        out = "".join(w if (w.isspace() or (i and w in _SMALL)) else w[:1].upper() + w[1:] for i, w in enumerate(words))
    elif o.to == "Sentence case":
        out = re.sub(r"(^\s*|[.!?]\s+|\n\s*)(\w)", lambda m: m.group(1) + m.group(2).upper(), t.lower())
    else:
        parts = [p.lower() for p in re.findall(r"[^\W_]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", t), re.UNICODE)]
        if o.to == "camelCase":
            out = "".join(p if i == 0 else p.capitalize() for i, p in enumerate(parts))
        else:
            out = ("_" if o.to == "snake_case" else "-").join(parts)
    return Out(note=f"Changed to {o.to}.", text=out)


class CompareIn(Options):
    before: str = _text("The first version")
    after: str = _text("The second version")


@tool(
    "text.compare",
    title="What changed between two texts",
    blurb="Paste two versions; see every line that was added, removed or changed.",
    engine=PYTHON,
    options=CompareIn,
    gives="text",
    keywords=("diff", "difference", "versions", "changes"),
)
def compare(job: Job, o: CompareIn) -> Out:
    lines = list(difflib.unified_diff(o.before.splitlines(), o.after.splitlines(), "first", "second", lineterm="", n=1))
    added = sum(1 for line in lines[2:] if line.startswith("+"))
    removed = sum(1 for line in lines[2:] if line.startswith("-"))
    if not lines:
        return Out(note="The two texts are the same.", text="", data={"added": 0, "removed": 0})
    return Out(
        note=f"{plural(added, 'line')} added or changed, {plural(removed, 'line')} removed or replaced.",
        text="\n".join(lines),
        data={"added": added, "removed": removed},
    )


_FANCY = str.maketrans(
    {"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'", "\u2013": "-", "\u2014": "-", "\u2026": "...",
     "\u00a0": " ", "\u200b": ""}
)  # fmt: skip


class TidyIn(Options):
    text: str = _text()
    do: Literal[
        "remove extra spaces", "remove empty lines", "remove repeated lines", "sort lines A to Z", "make it one line",
        "plain quotes and dashes",
    ] = opt("remove extra spaces", "What to do")  # fmt: skip


@tool(
    "text.tidy",
    title="Tidy up text",
    blurb="Removes double spaces, empty lines or repeated lines, sorts lines, or swaps curly quotes for plain ones.",
    engine=PYTHON,
    options=TidyIn,
    gives="text",
    keywords=("remove duplicates", "trim", "whitespace", "sort", "clean text", "line breaks"),
)
def tidy(job: Job, o: TidyIn) -> Out:
    lines = o.text.splitlines()
    if o.do == "remove extra spaces":
        out = "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in lines)
        out = re.sub(r"\n{3,}", "\n\n", out).strip()
    elif o.do == "remove empty lines":
        out = "\n".join(line for line in lines if line.strip())
    elif o.do == "remove repeated lines":
        out = "\n".join(dict.fromkeys(lines))
    elif o.do == "sort lines A to Z":
        out = "\n".join(sorted(lines, key=str.casefold))
    elif o.do == "make it one line":
        out = " ".join(line.strip() for line in lines if line.strip())
    else:
        out = o.text.translate(_FANCY)
    return Out(note=f"{len(o.text):,} characters in, {len(out):,} out.", text=out)


_FIND = {
    "email addresses": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "web links": re.compile(r"https?://[^\s<>\"')\]]+|www\.[^\s<>\"')\]]+"),
    "phone numbers": re.compile(r"(?<![\w.])\+?\d[\d\s().-]{7,17}\d(?![\w.])"),
    "amounts of money": re.compile(
        r"(?:[₹$€£¥]|Rs\.?|USD|EUR|INR|GBP)\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:USD|EUR|INR|GBP|rupees|dollars|euros)",
        re.IGNORECASE,
    ),
}


class FindIn(Options):
    text: str = _text()
    find: Literal["email addresses", "web links", "phone numbers", "amounts of money"] = opt(
        "email addresses", "Pull out every"
    )


@tool(
    "text.find",
    title="Pull emails, links or phone numbers out of text",
    blurb="Finds every email address, web link, phone number or amount of money in a long text, each one once.",
    engine=PYTHON,
    options=FindIn,
    gives="text",
    keywords=("extract emails", "extract links", "scrape", "find phone numbers"),
)
def find(job: Job, o: FindIn) -> Out:
    found = list(dict.fromkeys(m.group(0).strip(" .,;") for m in _FIND[o.find].finditer(o.text)))
    return Out(
        note=f"{len(found)} found." if found else f"No {o.find} found.",
        text="\n".join(found),
        data={"found": len(found)},
    )


class ReplaceIn(Options):
    text: str = _text()
    find: str = opt(..., "Find", min_length=1, max_length=2000)
    put: str = opt("", "Put in its place", "Leave empty to remove it.", max_length=5000)
    whole_words: bool = opt(False, "Whole words only")
    exact_capitals: bool = opt(False, "Capital letters must match")


@tool(
    "text.replace",
    title="Find and replace",
    blurb="Swaps one word or phrase for another everywhere in a text, and says how many times.",
    engine=PYTHON,
    options=ReplaceIn,
    gives="text",
    keywords=("swap", "search and replace", "substitute"),
)
def replace(job: Job, o: ReplaceIn) -> Out:
    pattern = re.escape(o.find)
    if o.whole_words:
        pattern = rf"(?<!\w){pattern}(?!\w)"
    out, times = re.subn(pattern, lambda _: o.put, o.text, flags=0 if o.exact_capitals else re.IGNORECASE)
    return Out(
        note=f"Replaced {plural(times, 'time')}." if times else f"“{o.find}” is not in the text.",
        text=out,
        data={"replaced": times},
    )


class EncodeIn(Options):
    text: str = _text()
    how: Literal["to Base64", "from Base64", "for a web address", "from a web address", "for HTML", "from HTML"] = opt(
        "to Base64", "Which way"
    )


@tool(
    "text.encode",
    title="Encode or decode text",
    blurb="Base64, the %20 writing of web addresses, and the &amp; writing of HTML, in both directions.",
    engine=PYTHON,
    options=EncodeIn,
    gives="text",
    keywords=("base64", "url encode", "url decode", "html entities", "escape", "percent encoding"),
)
def encode(job: Job, o: EncodeIn) -> Out:
    t = o.text
    try:
        out = {
            "to Base64": lambda: base64.b64encode(t.encode()).decode(),
            "from Base64": lambda: base64.b64decode(re.sub(r"\s", "", t), validate=True).decode("utf-8"),
            "for a web address": lambda: urllib.parse.quote(t, safe=""),
            "from a web address": lambda: urllib.parse.unquote(t),
            "for HTML": lambda: html.escape(t),
            "from HTML": lambda: html.unescape(t),
        }[o.how]()
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ToolError("This is not Base64 text, so it can't be decoded.") from exc
    return Out(note=f"Done: {o.how}.", text=out)


class FingerprintIn(Options):
    text: str = opt("", "Text", "Or add a file instead.", long=True, max_length=BIG)


@tool(
    "text.checksum",
    title="Fingerprint of a file or text",
    blurb="A short code (SHA-256) that changes if even one letter changes. Two files with the same code are the same.",
    engine=PYTHON,
    takes=kinds.ANY,
    files=(0, 1),
    options=FingerprintIn,
    gives="facts",
    keywords=("sha256", "hash", "md5", "verify download", "same file"),
)
def checksum(job: Job, o: FingerprintIn) -> Out:
    if not job.files and not o.text:
        raise ToolError("Add a file, or write some text.")
    data = job.one.read() if job.files else o.text.encode()
    sha = hashlib.sha256(data).hexdigest()
    return Out(
        note=sha,
        data={
            "sha256": sha,
            "sha1": hashlib.sha1(data, usedforsecurity=False).hexdigest(),
            "md5": hashlib.md5(data, usedforsecurity=False).hexdigest(),
            "size": size(len(data)),
        },
    )


class RandomIn(Options):
    make: Literal["password", "PIN", "ID (UUID)", "number"] = opt("password", "Make a")
    length: int = opt(20, "How long", when={"make": ["password", "PIN"]}, ge=4, le=128)
    symbols: bool = opt(True, "Use symbols such as ! and #", when={"make": "password"})
    lowest: int = opt(1, "From", when={"make": "number"}, ge=-(10**12), le=10**12)
    highest: int = opt(100, "To", when={"make": "number"}, ge=-(10**12), le=10**12)
    how_many: int = opt(1, "How many", ge=1, le=100)


@tool(
    "text.random",
    title="Make a password, PIN or ID",
    blurb="Strong passwords, PINs, unique IDs and random numbers, made by chance and never kept.",
    engine=PYTHON,
    options=RandomIn,
    gives="text",
    keywords=("password generator", "uuid", "random number", "secure password", "guid"),
)
def random(job: Job, o: RandomIn) -> Out:
    def one() -> str:
        if o.make == "password":
            letters = string.ascii_letters + string.digits + ("!@#$%^&*-_=+?" if o.symbols else "")
            while True:
                made = "".join(secrets.choice(letters) for _ in range(o.length))
                if any(c.islower() for c in made) and any(c.isupper() for c in made) and any(c.isdigit() for c in made):
                    return made
        if o.make == "PIN":
            return "".join(secrets.choice(string.digits) for _ in range(o.length))
        if o.make == "ID (UUID)":
            return str(uuid.uuid4())
        if o.lowest > o.highest:
            raise ToolError("“From” must not be larger than “To”.")
        return str(o.lowest + secrets.randbelow(o.highest - o.lowest + 1))

    return Out(note="Made by chance. We don't keep these.", text="\n".join(one() for _ in range(o.how_many)))


_LOREM_TEXT = (
    "lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore et dolore magna "
    "aliqua ut enim ad minim veniam quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat "
    "duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur excepteur "
    "sint occaecat cupidatat non proident sunt in culpa qui officia deserunt mollit anim id est laborum"
)
_LOREM = _LOREM_TEXT.split()


class FillerIn(Options):
    paragraphs: int = opt(3, "Paragraphs", ge=1, le=40)


@tool(
    "text.filler",
    title="Filler text for a design",
    blurb="“Lorem ipsum” placeholder paragraphs, for a layout that has no real words yet.",
    engine=PYTHON,
    options=FillerIn,
    gives="text",
    keywords=("lorem ipsum", "placeholder", "dummy text"),
)
def filler(job: Job, o: FillerIn) -> Out:
    out = []
    at = 0
    for p in range(o.paragraphs):
        sentences = []
        for s in range(4 + p % 3):
            n = 8 + (p * 5 + s * 3) % 9
            words = [_LOREM[(at + i) % len(_LOREM)] for i in range(n)]
            at += n
            sentences.append(" ".join(words).capitalize() + ".")
        out.append(" ".join(sentences))
    if out:
        out[0] = "Lorem ipsum dolor sit amet. " + out[0]
    return Out(note=f"{plural(o.paragraphs, 'paragraph')}.", text="\n\n".join(out))


class JsonIn(Options):
    text: str = _text("The JSON")
    do: Literal["lay it out neatly", "squeeze it into one line", "only check it"] = opt(
        "lay it out neatly", "What to do"
    )


@tool(
    "text.json",
    title="Check and tidy JSON",
    blurb="Says whether a piece of JSON is valid and where the mistake is, and lays it out so a person can read it.",
    engine=PYTHON,
    options=JsonIn,
    gives="text",
    keywords=("json formatter", "json validator", "pretty print", "minify", "beautify"),
)
def tidy_json(job: Job, o: JsonIn) -> Out:
    try:
        loaded = json.loads(o.text)
    except json.JSONDecodeError as exc:
        raise ToolError(f"Not valid JSON: {exc.msg}, at line {exc.lineno}, character {exc.colno}.") from exc
    if o.do == "only check it":
        kind = "a record" if isinstance(loaded, dict) else "a list" if isinstance(loaded, list) else "a single value"
        return Out(note=f"Valid JSON: {kind}.", text="")
    out = (
        json.dumps(loaded, indent=2, ensure_ascii=False)
        if o.do == "lay it out neatly"
        else json.dumps(loaded, separators=(",", ":"), ensure_ascii=False)
    )
    return Out(note="Valid JSON.", text=out)
