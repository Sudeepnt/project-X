"""Clean what a model draws before anyone sees it: SVG logos and CSS for websites.

Model output is outside text. It may only draw: no scripts, no event handlers, no links out, no fetching anything
(fonts, images, imports) from elsewhere, nothing that could run or track. Anything not on the short lists below
is removed, and SVG that still doesn't parse is refused.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from defusedxml import ElementTree as SafeET

SVG_NS = "http://www.w3.org/2000/svg"
SVG_TAGS = {
    "svg",
    "g",
    "path",
    "circle",
    "rect",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "text",
    "tspan",
    "defs",
    "linearGradient",
    "radialGradient",
    "stop",
    "title",
    "clipPath",
}
SVG_ATTRS = {
    "viewBox",
    "width",
    "height",
    "x",
    "y",
    "x1",
    "y1",
    "x2",
    "y2",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "d",
    "points",
    "fill",
    "stroke",
    "stroke-width",
    "stroke-linecap",
    "stroke-linejoin",
    "opacity",
    "fill-opacity",
    "stroke-opacity",
    "transform",
    "font-family",
    "font-size",
    "font-weight",
    "letter-spacing",
    "text-anchor",
    "dominant-baseline",
    "offset",
    "stop-color",
    "stop-opacity",
    "id",
    "gradientUnits",
    "clip-path",
    "fill-rule",
    "clip-rule",
    "xmlns",
    "role",
    "aria-label",
}
_URL_REF = re.compile(r"url\(\s*['\"]?(?!#)", re.IGNORECASE)  # only same-document references like url(#grad)


class UnsafeDesign(ValueError):
    pass


def clean_svg(text: str, max_bytes: int = 60_000) -> str:
    raw = text.strip()
    start, end = raw.find("<svg"), raw.rfind("</svg>")
    if start < 0 or end < 0:
        raise UnsafeDesign("No SVG drawing in the answer")
    raw = raw[start : end + len("</svg>")]
    if len(raw.encode()) > max_bytes:
        raise UnsafeDesign("The drawing is too large")
    try:
        root = SafeET.fromstring(raw)
    except Exception as exc:
        raise UnsafeDesign("The drawing isn't valid SVG") from exc

    def local(tag: str) -> str:
        return tag.split("}", 1)[-1]

    def scrub(node: ET.Element) -> None:
        for child in list(node):
            if local(child.tag) not in SVG_TAGS:
                node.remove(child)
                continue
            scrub(child)
        for name in list(node.attrib):
            value = node.attrib[name]
            if local(name) not in SVG_ATTRS or _URL_REF.search(value) or "javascript:" in value.lower():
                del node.attrib[name]

    if local(root.tag) != "svg":
        raise UnsafeDesign("The drawing must be an <svg>")
    scrub(root)
    ET.register_namespace("", SVG_NS)
    return ET.tostring(root, encoding="unicode")


_CSS_BANNED = re.compile(r"@import|url\s*\(|expression\s*\(|javascript:|behavior\s*:|-moz-binding|</", re.IGNORECASE)


def clean_css(text: str, max_bytes: int = 30_000) -> str:
    """CSS that can style the page but not load, run or reach anything."""
    css = text.strip()
    if css.startswith("```"):
        css = css.strip("`").removeprefix("css").strip()
    if len(css.encode()) > max_bytes:
        raise UnsafeDesign("The styles are too long")
    if _CSS_BANNED.search(css):
        raise UnsafeDesign("The styles try to load or run something")
    if css.count("{") != css.count("}"):
        raise UnsafeDesign("The styles aren't balanced")
    return css
