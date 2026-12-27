"""Logos: free ones drawn in code in seconds, and an AI-designed one for those who choose it.

Free: four styles (monogram, badge, wordmark, stacked) in the brand's colours, as SVG that scales to any size.
Advanced: the hard-jobs model draws an original mark from a brief; the drawing is cleaned (no scripts, no links
out) before anyone sees it. Nobody is ever steered to the paid one.
"""

from __future__ import annotations

import html
from typing import Any

from projectx.spine.look import INK
from projectx.spine.safe_design import clean_svg

FONT = "-apple-system, 'Inter', 'Segoe UI', Roboto, Arial, sans-serif"


def initials(name: str) -> str:
    words = [w for w in name.replace("&", " ").split() if w[:1].isalnum()]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def _text_colour(hex_colour: str) -> str:
    h = hex_colour.lstrip("#")
    if len(h) != 6:
        return "#ffffff"
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return "#111111" if (0.299 * r + 0.587 * g + 0.114 * b) > 160 else "#ffffff"


def free_logos(name: str, primary: str = INK, accent: str | None = None) -> list[dict[str, Any]]:
    safe = html.escape(name.strip()[:60] or "Your business")
    mark = html.escape(initials(name))
    ink = _text_colour(primary)
    second = accent or INK
    width = max(240, 26 * len(safe) + 40)
    styles = {
        "monogram": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" role="img" aria-label="{safe}">'
        f'<circle cx="60" cy="60" r="56" fill="{primary}"/>'
        f'<text x="60" y="62" text-anchor="middle" dominant-baseline="middle" font-family="{FONT}" '
        f'font-size="46" font-weight="700" letter-spacing="-1" fill="{ink}">{mark}</text></svg>',
        "badge": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width + 90} 120" role="img" '
        f'aria-label="{safe}"><rect x="4" y="4" width="112" height="112" rx="28" fill="{primary}"/>'
        f'<text x="60" y="62" text-anchor="middle" dominant-baseline="middle" font-family="{FONT}" font-size="44" '
        f'font-weight="700" fill="{ink}">{mark}</text><text x="136" y="62" dominant-baseline="middle" '
        f'font-family="{FONT}" font-size="40" font-weight="650" letter-spacing="-1" fill="{second}">{safe}</text>'
        "</svg>",
        "wordmark": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 80" role="img" '
        f'aria-label="{safe}"><text x="0" y="52" font-family="{FONT}" font-size="48" font-weight="750" '
        f'letter-spacing="-2" fill="{second}">{safe}</text><rect x="0" y="66" width="56" height="6" rx="3" '
        f'fill="{primary}"/></svg>',
        "stacked": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 170" role="img" '
        f'aria-label="{safe}"><circle cx="{width / 2}" cy="48" r="44" fill="none" stroke="{primary}" '
        f'stroke-width="8"/><text x="{width / 2}" y="50" text-anchor="middle" dominant-baseline="middle" '
        f'font-family="{FONT}" font-size="34" font-weight="700" fill="{primary}">{mark}</text>'
        f'<text x="{width / 2}" y="140" text-anchor="middle" font-family="{FONT}" font-size="34" '
        f'font-weight="650" letter-spacing="-1" fill="{second}">{safe}</text></svg>',
    }
    return [{"style": k, "svg": clean_svg(v), "way": "free"} for k, v in styles.items()]
