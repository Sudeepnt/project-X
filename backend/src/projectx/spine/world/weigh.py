"""What a story is about and how much it weighs, by fixed rules. No model is asked, and text from outside is only
ever matched against word lists: nothing in it is followed as an instruction."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from projectx.kernel.money import per_whole
from projectx.spine.world import work

_NEW = re.compile(
    r"\b(?:show hn|launch hn|launch(?:es|ed|ing)?|releas(?:e|es|ed|ing)|introduc(?:e|es|ed|ing)|announc(?:e|es|ed|ing)|"
    r"unveil(?:s|ed)?|debuts?|rolls? out|rolled out|now available|goes live|open[- ]sourc(?:e|es|ed))\b",
    re.I,
)
_TOOL = re.compile(
    r"\b(?:ai|a\.i\.|agents?|assistants?|copilot|chatbots?|bots?|tools?|apps?|software|platforms?|api|models?|"
    r"automat\w*|generators?|plug-?ins?|open[- ]source|no[- ]code|saas)\b",
    re.I,
)
_PRICE_MOVE = re.compile(
    r"\b(?:cuts? (?:its |the )?prices?|price cuts?|slash(?:es|ed)|cheaper|now free|goes free|free tier|half price|"
    r"raises? (?:its |the )?prices?|price (?:rise|hike|increase)s?)\b",
    re.I,
)
_RULE = re.compile(r"\b(?:regulat\w*|new (?:law|rules?)|ban(?:s|ned)|mandator\w*|deadline|compliance rule)\b", re.I)
# Makers whose release reaches most businesses at once: one story is enough.
_BIG = re.compile(
    r"\b(?:openai|chatgpt|google|gemini|microsoft|copilot|anthropic|claude|meta|amazon|aws|apple|adobe|canva|intuit|"
    r"quickbooks|xero|zoho|salesforce|hubspot|shopify|notion|figma|slack|zoom|atlassian|stripe|wix|squarespace|sap)\b",
    re.I,
)
# Votes prove that people looked, not that a thing does paid work, and stars can be bought. Only a company's own launch
# there counts with its votes; anything else waits for a second site or for one of our people.
LAUNCH_VOTES = 60
_LAUNCH = re.compile(r"^launch hn\b", re.I)
_SHOWN = re.compile(r"^(?:show|launch) hn\b", re.I)  # by the rules of the site, something one can try
_TALK = re.compile(r"^(?:ask|tell) hn\b", re.I)  # a question or a remark: nothing came out
# Never passed on, to a client or to our people, whatever else it says: such pages buy their stars and rank high.
_UNFIT = re.compile(
    r"\bnsfw\b|\bporn|\buncensored\b|\b18\s?\+|\bhentai\b|\berotic|\bxxx\b|\bonlyfans\b|\bundress|\bdeepfake|"
    r"\badult[- ](?:content|oriented|art|image|video|creator|site)|\bcasino|\bbetting\b|\bgambling\b|\busdt\b",
    re.I,
)
READ_OF_SUMMARY = 400  # what a thing is for stands at the start; further on people tell their story
_SHOW = re.compile(r"^(?:show|launch|ask|tell) hn:?\s*", re.I)
_MONEY = re.compile(
    r"(?P<sign>US\$|A\$|C\$|S\$|\$|€|£|₹|Rs\.?|USD|EUR|GBP|INR)\s?(?P<n>(?>\d[\d,]*(?:\.\d{1,2})?))(?P<k>k\b)?"
    r"(?!\s?(?:m|mn|million|bn?|billion|tn|trillion|lakhs?|crores?|cr)\b)"  # money raised or a market's size
    r"(?:\s*(?:/|per|a|an)\s*(?P<per>user|seat|month|mo|year|yr)\b(?:\s*(?:/|per|a)\s*(?P<per2>month|mo|year|yr)\b)?)?",
    re.I,
)
_SIGNS = {
    "$": "USD", "us$": "USD", "usd": "USD", "a$": "AUD", "c$": "CAD", "s$": "SGD", "€": "EUR", "eur": "EUR",
    "£": "GBP", "gbp": "GBP", "₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR",
}  # fmt: skip


@dataclass
class Found:
    """One thing a source told us, as it said it."""

    title: str
    url: str
    summary: str = ""
    published_on: date | None = None
    votes: int = 0  # points, stars: how many people cared
    where: str = ""  # the paper or site, when the source is a search over many
    kind: str = ""  # when the source already knows (a feed of rules)


@dataclass
class Weight:
    kind: str
    name: str
    work: list[str]
    strength: str  # strong | possible | none
    signals: dict[str, Any] = field(default_factory=dict)


def clean(text: str, limit: int) -> str:
    """Plain text on one line: tags, control characters and direction tricks taken out."""
    text = re.sub(r"<[^>]{0,500}>", " ", text)
    text = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069]", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def plain_title(title: str) -> str:
    """The title as anyone reads it, without the habits of the site it was found on."""
    return _SHOW.sub("", title).strip() or title


def name_in(title: str) -> str:
    """What the story is about: the name before the dash, or before "launches"."""
    t = _SHOW.sub("", title).strip()
    head = re.split(r"\s+[\u2013\u2014-]\s+|:\s+|\s+\|\s+|,\s+", t, maxsplit=1)[0]
    verb = _NEW.search(head)
    if verb and verb.start() > 1:
        head = head[: verb.start()]
    return clean(head, 120).lower().strip(" .\"'“”")


def price_in(text: str) -> tuple[str, int | None, str | None, str]:
    """The first price in this text as it is shown, in minor units, its currency and what it is for."""
    m = _MONEY.search(text)
    if m is None:
        return (
            ("Free", 0, None, "")
            if re.search(r"\b(?:is|for|now|completely|100%) free\b", text, re.I)
            else ("", None, None, "")
        )
    currency = _SIGNS.get(m["sign"].lower())
    amount = float(m["n"].replace(",", "")) * (1000 if m["k"] else 1)
    word = (m["per2"] or m["per"] or "").lower()
    per = {"month": "month", "mo": "month", "year": "year", "yr": "year"}.get(word, "")
    if (m["per"] or "").lower() in ("user", "seat") and not per:
        per = "month"
    minor = round(amount * per_whole(currency)) if currency else None
    return clean(m.group(0), 60), minor, currency, per


_ASKS = re.compile(r"(?:\b(?:for|from|at|costs?|only|just|price[ds]?|pay)\b|:)\s*(?:only |just |of )?$", re.I)


def asks_for(text: str) -> tuple[str, int | None, str | None, str]:
    """What a story says the thing costs: a price with its time ("$20 a month") or one it is offered for ("for $20").
    Any other sum in a story (money raised, a prize, what it saves) is not its price."""
    for m in _MONEY.finditer(text):
        if m["per"] or _ASKS.search(text[max(0, m.start() - 24) : m.start()]):
            return price_in(text[m.start() :])
    return price_in(_MONEY.sub(" ", text))


def prices_on(text: str) -> list[str]:
    """Every price a page shows, once each, in order: what a watched page is compared by."""
    return list(dict.fromkeys(clean(m.group(0), 60) for m in _MONEY.finditer(text)))[:40]


def maker_in(title: str) -> bool:
    """A maker everyone knows brings something out: its name stands first and it does the launching. "Works with
    Claude", "a Figma-like builder" and "Google Maps scraper" are somebody else's things."""
    if _SHOW.match(title):  # there the maker is whoever posted it
        return False
    said = title.strip(" \"'\u201c\u2018")
    return bool(_BIG.match(said)) and bool(_NEW.search(said) or _PRICE_MOVE.search(said))


def weigh(f: Found, source: str, stories: int = 1) -> Weight:
    """What it is about, and whether it is plainly a new thing that does work people sell.

    Wrong is worse than late here: a client may lower a price because of it. So only a title that says the work in
    words that mean nothing else, about something a known maker, a company's own launch or two separate sites stand
    behind, is told without one of our people reading it first."""
    text = f"{f.title}. {f.summary}"
    big = maker_in(f.title)
    in_title = work.kinds_told(f.title) or (work.kinds_in(f.title) if big else [])
    # a title that says nothing of the work: one passing word below it isn't enough, two are worth a look
    kinds = in_title or work.kinds_told(f.summary[:READ_OF_SUMMARY], times=2)
    is_new = bool(_NEW.search(text))
    is_tool = bool(_TOOL.search(text)) or bool(in_title and _SHOWN.match(f.title))
    launched = bool(_LAUNCH.match(f.title)) and f.votes >= LAUNCH_VOTES
    kind = f.kind or (
        "price" if _PRICE_MOVE.search(f.title) else "rule" if _RULE.search(f.title) and not is_tool else "release"
    )
    signals: dict[str, Any] = {"votes": f.votes, "stories": stories, "big_maker": big, "where": f.where[:80]}
    name = name_in(f.title)
    unfit = bool(_TALK.match(f.title)) or bool(_UNFIT.search(f"{text} {f.url}"))
    if unfit:
        return Weight(kind, name, [], "none", {**signals, "unfit": True})
    if not kinds or (kind == "release" and not (is_tool and (is_new or source == "github"))):
        return Weight(kind, name, kinds[:3], "none", signals)
    sure = bool(work.kinds_told(f.title)) and (launched or big or stories >= 2)
    strong = sure and kind in ("release", "price")
    return Weight(kind, name, kinds[:3], "strong" if strong else "possible", signals)
