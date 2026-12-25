"""Every way a living website may change for a visitor, in one list.

A nudge is a named, small, honest change: a line of words, a button, or published content shown in a different
order. Each one says who sees it, where it goes, its default words, how often at most it may appear, and, when its
words state a fact, which record must prove that fact (no proof, no line). There is no nudge kind for a countdown,
a stock or viewer count, a pop-up or a price: such a thing cannot be switched on because it does not exist here.
A new nudge is a new entry in `NUDGES` (and, when it states a fact, a new entry in `FACTS` in `live.py`).

Words reach a visitor only after the founder approved them (`published["live"]` on the site). The fixed privacy
lines in `SYSTEM_LINES` are the same on every site; they are listed on the approval card with the rest.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from projectx.kernel.errors import ValidationFailed

NOTICE_VERSION = "2026-12"
MAX_VARIANTS = 3
MAX_TEXT = 160
MAX_BUTTON = 40


@dataclass(frozen=True)
class Nudge:
    key: str
    title: str  # plain words for the founder
    what: str  # what a visitor sees, in one sentence
    slot: str  # strip (a line under the menu) | bar (a line at the foot of the screen) | hero_button | contact | order
    who: str  # returning | returning_interested | interested | enquired | everyone
    text: str = ""  # default words; empty when the nudge has no words of its own
    button: str = ""
    goes_to: str = ""  # "contact": the button opens the contact page, about the offer when there is one
    fact: str | None = None  # the measured fact the words state; the line shows only while records prove it
    push: bool = False  # one of these at most is shown at a time (the one nudge toward getting in touch)
    priority: int = 0
    max_visits: int = 0  # in how many visits it may appear at most (0: no limit)
    max_views_per_visit: int = 0  # how many pages of one visit may show it (0: no limit)
    on: bool = True  # switched on unless the founder switches it off

    @property
    def has_words(self) -> bool:
        return bool(self.text or self.button)

    @property
    def placeholders(self) -> frozenset[str]:
        allowed = {"business"}
        if self.who in ("returning_interested", "interested"):
            allowed.add("offer")
        if self.fact:
            allowed.add(self.fact)
        return frozenset(allowed)


NUDGES: tuple[Nudge, ...] = (
    Nudge(
        key="thanks",
        title="Thank someone who already wrote",
        what="A visitor who sent the contact form sees a thank-you line instead of being asked again.",
        slot="strip",
        who="enquired",
        text="Thank you for your message. We will reply to the address you gave.",
        push=True,
        priority=100,
        max_visits=3,
        max_views_per_visit=2,
    ),
    Nudge(
        key="welcome_back_offer",
        title="Welcome back, with what they looked at",
        what="A returning visitor sees a line naming the service they looked at, with a button to ask about it.",
        slot="strip",
        who="returning_interested",
        text="Welcome back. Still thinking about {offer}?",
        button="Ask about {offer}",
        goes_to="contact",
        push=True,
        priority=90,
        max_visits=5,
        max_views_per_visit=2,
    ),
    Nudge(
        key="welcome_back",
        title="Welcome back",
        what="A returning visitor who has not looked closely at anything sees a short welcome and a button.",
        slot="strip",
        who="returning",
        text="Welcome back. Tell us what you are looking for.",
        button="Get in touch",
        goes_to="contact",
        push=True,
        priority=80,
        max_visits=3,
        max_views_per_visit=1,
    ),
    Nudge(
        key="next_step",
        title="A next step after reading about a service",
        what="After a visitor has read about a service, a small line at the foot of the screen offers to ask about it.",
        slot="bar",
        who="interested",
        text="Interested in {offer}?",
        button="Ask about {offer}",
        goes_to="contact",
        push=True,
        priority=70,
        max_visits=3,
        max_views_per_visit=3,
    ),
    Nudge(
        key="ask_about",
        title="The main button names their service",
        what="The big button at the top asks about the service the visitor looked at.",
        slot="hero_button",
        who="interested",
        button="Ask about {offer}",
        goes_to="contact",
    ),
    Nudge(
        key="reply_time",
        title="How fast you answer (measured)",
        what="Next to the contact form, a line saying how fast you usually answer, taken from your own records. "
        "It shows only while the records prove it.",
        slot="contact",
        who="everyone",
        text="We usually answer within {reply_time}.",
        fact="reply_time",
    ),
    Nudge(
        key="offer_first",
        title="Their service comes first",
        what="The service a visitor looked at is shown first, and for a returning visitor the services sit right "
        "under the headline. No new words.",
        slot="order",
        who="interested",
    ),
    Nudge(
        key="proof_up",
        title="What customers say, next to their service",
        what="What your customers say (already on your site) moves up next to the services, and a quote that names "
        "the visitor's service comes first. No new words.",
        slot="order",
        who="interested",
    ),
)
BY_KEY: dict[str, Nudge] = {n.key: n for n in NUDGES}

# The privacy lines every living site carries. They are not editable: a notice that can be reworded can be made to
# mislead. A change here is a new NOTICE_VERSION, which the visitor record keeps beside each answer.
SYSTEM_LINES: dict[str, str] = {
    "ask": "May this site remember what you look at here, so it can help you find it again?",
    "yes": "Yes",
    "no": "No thanks",
    "notice": "This site remembers what you looked at here, so it can help you find it again.",
    "memory": "What this site remembers",
    "memory_none": "This site remembers nothing about you.",
    "memory_signal": "Your browser asks sites not to remember you. This site remembers nothing about you.",
    "memory_pages": "Pages you opened",
    "memory_offers": "What you looked at",
    "memory_visits": "Visits",
    "memory_first": "First visit",
    "memory_last": "Last visit",
    "memory_wrote": "You sent a message on",
    "forget": "Forget me",
    "remember": "Remember me on this site",
    "forgotten": "Done. This site has forgotten you.",
    "hide": "Hide",
    "ask_card": "Ask about this",
    "about": "About: {offer}",
    "form_note": "What you looked at on this site is kept with your message, so we can help you better.",
}

# Words that pretend something is scarce or urgent, or that change the price for the person reading. A line holding
# one is refused when it is saved, whoever wrote it.
_BANNED = re.compile(
    r"\b(hurry|last chance|limited time|limited offer|selling fast|sells? out|almost gone|ends? (soon|today|tonight)|"
    r"today only|only \S+ (left|remaining|spots?|places?|seats?)|\S+ (people|others|visitors) (are )?(viewing|looking)|"
    r"viewing (this|now)|act now|don'?t miss|while (stocks?|supplies) last|countdown|expires?|"
    r"discount|coupon|promo(tion)? code|\d+\s?% off|special price|price for you|just for you)\b",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(r"\{([a-z_]*)\}")
_NUMBER = re.compile(r"\d")


def check_words(nudge: Nudge, text: str, button: str) -> None:
    """Refuse words a living site must never say. A line holds no number at all: a price, a count or a date in a
    line shown to some visitors and not others is how a site starts treating people differently. The only numbers
    a line can carry are measured ones, through a placeholder such as {reply_time}."""
    for label, words, limit in (("line", text, MAX_TEXT), ("button", button, MAX_BUTTON)):
        if len(words) > limit:
            raise ValidationFailed(f"“{nudge.title}”: the {label} can be up to {limit} characters")
        if "<" in words or ">" in words:
            raise ValidationFailed(f"“{nudge.title}”: plain words only, no code")
        found = _BANNED.search(words)
        if found:
            raise ValidationFailed(
                f"“{nudge.title}”: “{found.group(0)}” is not allowed. A living site never says something is scarce, "
                "urgent or cheaper for one visitor."
            )
        for name in _PLACEHOLDER.findall(words):
            if name not in nudge.placeholders:
                allowed = ", ".join("{" + p + "}" for p in sorted(nudge.placeholders))
                raise ValidationFailed(f"“{nudge.title}”: {{{name}}} can't be used here. You can use: {allowed}")
        if "{" in _PLACEHOLDER.sub("", words) or "}" in _PLACEHOLDER.sub("", words):
            raise ValidationFailed(f"“{nudge.title}”: check the curly brackets")
        if _NUMBER.search(_PLACEHOLDER.sub("", words)):
            raise ValidationFailed(
                f"“{nudge.title}”: a line can't hold a number. Prices and figures stay on your pages, where every "
                "visitor sees the same ones."
            )
    if nudge.text and not text.strip():
        raise ValidationFailed(f"“{nudge.title}” needs its line of words")
    if nudge.button and not button.strip():
        raise ValidationFailed(f"“{nudge.title}” needs the words on its button")
    if not nudge.text and text.strip():
        raise ValidationFailed(f"“{nudge.title}” has a button only, no line")
    if not nudge.button and button.strip():
        raise ValidationFailed(f"“{nudge.title}” has no button")
    if nudge.fact and "{" + nudge.fact + "}" not in text:
        raise ValidationFailed(f"“{nudge.title}” must hold {{{nudge.fact}}}: the measured part can't be typed by hand")


def default_lines() -> dict[str, list[dict[str, str]]]:
    return {n.key: [{"id": "a", "text": n.text, "button": n.button}] for n in NUDGES if n.has_words}


def fill(words: str, values: dict[str, Any]) -> str:
    """Put the offer's name (and other known values) into approved words. An unknown placeholder leaves the line
    unusable (empty), never half-filled."""
    missing = [name for name in _PLACEHOLDER.findall(words) if not values.get(name)]
    if missing:
        return ""
    return _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), words)
