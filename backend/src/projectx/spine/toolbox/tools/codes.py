"""QR codes, barcodes and links. Segno makes QR codes; ZXing reads and writes barcodes."""

from __future__ import annotations

import io
import urllib.parse
from typing import Literal

from projectx.spine.toolbox.engines import PILLOW, PYTHON, SEGNO, ZXING
from projectx.spine.toolbox.registry import Job, NoOptions, Options, Out, ToolError, opt, tool
from projectx.spine.toolbox.tools._common import picture, plural


class QrIn(Options):
    holds: Literal["link or text", "Wi-Fi sign-in", "contact card", "email"] = opt("link or text", "What it holds")
    text: str = opt("", "The link or text", when={"holds": "link or text"}, max_length=2000)
    network: str = opt("", "Wi-Fi name", when={"holds": "Wi-Fi sign-in"}, max_length=64)
    wifi_password: str = opt(
        "",
        "Wi-Fi password",
        "Empty for an open network. We don't keep it.",
        when={"holds": "Wi-Fi sign-in"},
        secret=True,
        max_length=64,
    )
    name: str = opt("", "Name", when={"holds": "contact card"}, max_length=120)
    phone: str = opt("", "Phone", when={"holds": "contact card"}, max_length=40)
    email: str = opt("", "Email", when={"holds": ["contact card", "email"]}, max_length=200)
    website: str = opt("", "Website", when={"holds": "contact card"}, max_length=300)
    subject: str = opt("", "Subject", when={"holds": "email"}, max_length=200)
    type: Literal["png", "svg"] = opt("png", "File type", "PNG for screens and documents. SVG for print, at any size.")
    colour: str = opt("#000000", "Colour", "Dark colours scan best.", pattern=r"^#[0-9a-fA-F]{6}$")


@tool(
    "code.qr",
    title="Make a QR code",
    blurb="For a link, a Wi-Fi sign-in, a contact card or an email. It never expires and nobody tracks it.",
    engine=SEGNO,
    options=QrIn,
    keywords=("qr generator", "qr code", "wifi qr", "vcard", "menu qr"),
)
def qr(job: Job, o: QrIn) -> Out:
    import segno
    from segno import helpers

    try:
        if o.holds == "link or text":
            if not o.text.strip():
                raise ToolError("Write the link or text the code should hold.")
            code, what = segno.make(o.text.strip(), error="m"), "your link or text"
        elif o.holds == "Wi-Fi sign-in":
            if not o.network.strip():
                raise ToolError("Write the Wi-Fi name.")
            code = helpers.make_wifi(o.network, o.wifi_password or None, "WPA" if o.wifi_password else None)
            what = f"the Wi-Fi “{o.network}”"
        elif o.holds == "contact card":
            if not o.name.strip():
                raise ToolError("Write the name for the contact card.")
            code = helpers.make_mecard(o.name, phone=o.phone or None, email=o.email or None, url=o.website or None)
            what = f"{o.name}'s contact card"
        else:
            if not o.email.strip():
                raise ToolError("Write the email address.")
            code, what = helpers.make_email(o.email, subject=o.subject or None), f"an email to {o.email}"
    except (ValueError, segno.DataOverflowError) as exc:
        raise ToolError("That is too much for one QR code. Shorten it, or link to a page instead.") from exc
    buffer = io.BytesIO()
    code.save(buffer, kind=o.type, scale=12, border=3, dark=o.colour, light="#ffffff")
    job.save(f"qr code.{o.type}", buffer.getvalue())
    return Out(note=f"A QR code for {what}. Scan it with a phone to check before you print it.")


@tool(
    "code.read",
    title="Read a QR code or barcode",
    blurb="Says what a QR code or barcode in a picture holds, without a phone.",
    engine=ZXING,
    also=(PILLOW,),
    takes=("png", "jpg", "webp", "gif", "bmp", "tiff"),
    gives="text",
    keywords=("qr scanner", "decode qr", "barcode scanner", "scan"),
)
def read(job: Job, o: NoOptions) -> Out:
    import zxingcpp

    found = zxingcpp.read_barcodes(picture(job.one).convert("RGB"))
    if not found:
        return Out(note="No QR code or barcode was found in this picture.", text="", data={"codes": []})
    rows = [{"kind": str(getattr(c.format, "name", c.format)), "holds": c.text} for c in found]
    return Out(
        note=f"{plural(len(rows), 'code')} found.", text="\n".join(r["holds"] for r in rows), data={"codes": rows}
    )


class BarcodeIn(Options):
    text: str = opt(..., "The number or text", min_length=1, max_length=80)
    kind: Literal["Code128", "EAN13", "UPCA", "Code39", "ITF"] = opt(
        "Code128", "Kind of barcode", "Code 128 takes any text. EAN-13 and UPC-A are the numbers on things in shops."
    )


@tool(
    "code.barcode",
    title="Make a barcode",
    blurb="A barcode for a product, a parcel or a shelf label, as a picture to print.",
    engine=ZXING,
    also=(PILLOW,),
    options=BarcodeIn,
    keywords=("barcode generator", "ean", "upc", "label"),
)
def barcode(job: Job, o: BarcodeIn) -> Out:
    import zxingcpp
    from PIL import Image

    try:
        made = zxingcpp.create_barcode(o.text.strip(), zxingcpp.barcode_format_from_str(o.kind))
        pixels = made.to_image(scale=4)
    except (ValueError, RuntimeError) as exc:
        raise ToolError(
            f"“{o.text}” can't be written as this kind of barcode ({o.kind}). Check the number of digits."
        ) from exc
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, "PNG")
    job.save(f"barcode {o.text.strip()[:30]}.png", buffer.getvalue())
    return Out(note=f"A barcode ({o.kind}) for {o.text.strip()}.")


class TagsIn(Options):
    link: str = opt(..., "The link", "The page you send people to.", min_length=4, max_length=2000)
    source: str = opt(
        ..., "Where the link is shown", "newsletter, instagram, a partner's name.", min_length=1, max_length=100
    )
    medium: str = opt("", "Kind of place", "email, social, paid, qr.", max_length=100)
    campaign: str = opt("", "Campaign", "What this push is called: spring-sale.", max_length=100)


@tool(
    "link.tags",
    title="Add campaign tags to a link",
    blurb="Marks a link so your numbers can tell which newsletter, post or ad each visitor came from.",
    engine=PYTHON,
    options=TagsIn,
    gives="text",
    keywords=("utm", "utm builder", "tracking link", "campaign url"),
)
def tags(job: Job, o: TagsIn) -> Out:
    link = o.link.strip()
    if "://" not in link:
        link = "https://" + link
    parts = urllib.parse.urlsplit(link)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ToolError("That doesn't look like a web link.")
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if not k.startswith("utm_")]
    query += [
        (f"utm_{k}", v.strip().lower().replace(" ", "-"))
        for k, v in (("source", o.source), ("medium", o.medium), ("campaign", o.campaign))
        if v.strip()
    ]
    return Out(
        note="Use this link in that one place only.",
        text=urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query))),
    )


_TRACKERS = (
    "utm_",
    "fbclid",
    "gclid",
    "gbraid",
    "wbraid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "yclid",
    "_hsenc",
    "_hsmi",
    "ref_src",
    "si",
)


class LinkIn(Options):
    link: str = opt(..., "The link", min_length=4, max_length=4000)


@tool(
    "link.clean",
    title="Remove tracking from a link",
    blurb="Cuts the long tail that sites add to follow you (utm, fbclid and the like), leaving the plain link.",
    engine=PYTHON,
    options=LinkIn,
    gives="text",
    keywords=("clean url", "strip utm", "remove fbclid", "short link"),
)
def clean(job: Job, o: LinkIn) -> Out:
    parts = urllib.parse.urlsplit(o.link.strip())
    if not parts.netloc:
        raise ToolError("That doesn't look like a web link.")
    before = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in before if not any(k == t or (t.endswith("_") and k.startswith(t)) for t in _TRACKERS)]
    out = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(kept)))
    return Out(note=f"{plural(len(before) - len(kept), 'tracking tag')} removed.", text=out)
