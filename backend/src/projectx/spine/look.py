"""The plain look of the pages and emails we make for a business: quiet grey paper and ink, until it has a colour of its own.

One place, so the day the look changes nothing is missed. The screens' own look is in web/src/styles.css, and the
rules behind both are in docs/DESIGN.md.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

INK, PAPER = "#171717", "#f4f4f5"
# What ink and paper were before. A business that never chose a colour may still have one of these saved.
EARLIER = ("#202123", "#f5f4f0")


def _rgb(colour: str) -> tuple[float, float, float] | None:
    value = colour.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    if len(value) != 6:
        return None
    try:
        return int(value[0:2], 16) / 255, int(value[2:4], 16) / 255, int(value[4:6], 16) / 255
    except ValueError:
        return None


def _luminance(colour: str) -> float | None:
    rgb = _rgb(colour)
    if rgb is None:
        return None
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float | None:
    """The contrast between two colours, from 1 (the same) to 21 (black on white). None when one can't be read."""
    la, lb = _luminance(a), _luminance(b)
    if la is None or lb is None:
        return None
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def on_colour(background: str) -> str:
    """Black or white, whichever reads better on this colour (used for the words on a button)."""
    return "#ffffff" if (contrast(background, "#ffffff") or 21) >= (contrast(background, "#111111") or 1) else "#111111"


def reads_on(colour: str, *backgrounds: str) -> bool:
    """Words in this colour can be read on every one of these."""
    return all((contrast(colour, b) or 0) >= 4.5 for b in backgrounds)


def is_plain(colour: str | None) -> bool:
    """Nobody chose a colour: it is our ink or paper, so it may turn over with light and dark."""
    return not colour or colour.strip().lower() in (INK, PAPER, *EARLIER)


def ink_on(background: str) -> str:
    """The plain colour that shows on this background: ink on light, paper on dark."""
    return INK if (contrast(INK, background) or 21) >= 4.5 else PAPER


@cache
def page_templates() -> Jinja2Templates:
    """The page templates, with the look's words in reach of every one of them."""
    pages = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
    pages.env.globals.update(INK=INK, PAPER=PAPER, on_colour=on_colour, is_plain=is_plain)
    return pages


def message_page(
    request: Request,
    *,
    title: str,
    body: str = "",
    business: Any = None,
    primary: str = INK,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    """One clear message for someone outside: what happened and what to do next. Never bare text or code."""
    return page_templates().TemplateResponse(
        request,
        "public/message.html",
        {"title": title, "body": body, "business": business, "primary": primary},
        status_code=status_code,
        headers=headers,
    )


def dead_link(request: Request, *, status_code: int = 404) -> HTMLResponse:
    return message_page(
        request,
        title="This link doesn't work",
        body="It may be old or only partly copied. Open it again from the message it came in, or ask the sender.",
        status_code=status_code,
    )
