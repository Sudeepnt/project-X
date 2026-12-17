"""Turning raw email into the few things the departments need. Nothing here trusts the message."""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage, Message
from email.parser import BytesParser
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

MAX_TEXT = 20_000
_ROBOT = re.compile(r"^(no-?reply|do-?not-?reply|donotreply|notifications?|bounces?|mailer|alerts?)([+.\-_].*)?@", re.I)
_BOUNCER = re.compile(r"^(mailer-daemon|postmaster)@", re.I)
_QUOTE_START = re.compile(
    r"^(\s*On .{5,200} wrote:\s*|-{2,}\s*Original Message\s*-{2,}|-{2,}\s*Forwarded message\s*-{2,}|_{10,}|"
    r"\s*(El|Le|Am|Il|Em) .{5,200}(escribió|a écrit|schrieb|ha scritto|escreveu)\s*:\s*)$",
    re.I,
)
_STOP_WORDS = re.compile(
    r"^\W*(unsubscribe( me)?|stop|remove me|please remove me( from .{0,40})?|opt out|take me off .{0,40})\W*$", re.I
)
_MSGID = re.compile(r"<[^<>\s]{1,390}>")


@dataclass
class Parsed:
    kind: str  # person | automated | bounce
    message_id: str
    references: list[str]
    from_address: str
    from_name: str
    reply_to: str
    to: list[str]
    subject: str
    text: str
    sent_at: datetime | None
    attachments: list[dict[str, object]] = field(default_factory=list)
    bounced: list[str] = field(default_factory=list)  # addresses that don't exist, from a delivery report

    @property
    def fresh(self) -> str:
        return strip_quotes(self.text)


def html_to_text(value: str) -> str:
    value = re.sub(r"(?is)<(script|style|head|title)\b.*?</\1\s*>", " ", value)
    value = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6]|blockquote)\s*>", "\n", value)
    value = html.unescape(re.sub(r"(?s)<[^>]*>", " ", value))
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in value.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def strip_quotes(text: str) -> str:
    """Only what the person wrote this time: the quoted thread below it is dropped."""
    kept: list[str] = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        two = f"{line.strip()} {lines[i + 1].strip()}" if i + 1 < len(lines) else line  # "On … \n wrote:"
        if _QUOTE_START.match(line) or (line.lstrip().startswith("On ") and _QUOTE_START.match(two)):
            break
        if not line.lstrip().startswith(">"):
            kept.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip() or text.strip()


def wants_out(text: str) -> bool:
    """A reply that only says "stop" or "unsubscribe"."""
    first = next((line for line in strip_quotes(text).splitlines() if line.strip()), "")
    return bool(_STOP_WORDS.match(first))


def plain_subject(subject: str) -> str:
    """The subject without Re:, Fwd: and friends, for telling whether two mails belong together."""
    return re.sub(r"^\s*((re|fwd?|aw|wg|sv|antw)\s*(\[\d+\])?\s*:\s*)+", "", subject, flags=re.I).strip().lower()


def _body(message: EmailMessage) -> str:
    def text_of(part: EmailMessage) -> str:
        try:
            return str(part.get_content())
        except (LookupError, UnicodeError, ValueError, KeyError):  # unknown charset or a broken part
            raw = part.get_payload(decode=True)
            return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else ""

    plain = message.get_body(preferencelist=("plain",))
    text = text_of(plain).strip() if isinstance(plain, EmailMessage) else ""
    if not text:
        rich = message.get_body(preferencelist=("html",))
        text = html_to_text(text_of(rich)) if isinstance(rich, EmailMessage) else ""
    return text.replace("\r\n", "\n").replace("\x00", "")[:MAX_TEXT]


def _header(message: EmailMessage, name: str) -> str:
    try:
        return " ".join(str(message.get(name) or "").split()).replace("\x00", "")
    except (ValueError, IndexError, AttributeError, TypeError):  # the standard parser trips over some bad headers
        return ""


def _bounced(message: EmailMessage) -> list[str]:
    """Addresses a delivery report says will never work (5.x.x). A full mailbox or a slow server is not one."""
    out: list[str] = []
    for part in message.walk():
        if part.get_content_type() != "message/delivery-status":
            continue
        payload = part.get_payload()
        for block in payload if isinstance(payload, list) else []:
            if not isinstance(block, Message):
                continue
            status = str(block.get("Status") or "")
            if str(block.get("Action") or "").lower() != "failed" or not status.startswith("5"):
                continue
            if status.startswith("5.2.2"):
                continue
            who = str(block.get("Final-Recipient") or block.get("Original-Recipient") or "")
            address = parseaddr(who.rsplit(";", maxsplit=1)[-1].strip())[1].lower()
            if "@" in address:
                out.append(address)
    return list(dict.fromkeys(out))


def _original_ids(message: EmailMessage) -> list[str]:
    """The Message-ID of the mail a delivery report is about, from the copy it carries."""
    for part in message.walk():
        if part.get_content_type() in ("message/rfc822", "text/rfc822-headers"):
            payload = part.get_payload()
            inner = payload[0] if isinstance(payload, list) and payload else payload
            text = inner.as_string() if isinstance(inner, Message) else str(inner)
            found = re.search(r"(?im)^message-id:\s*(<[^<>\s]+>)", text)
            if found:
                return [found.group(1)]
    return []


def parse(raw: bytes) -> Parsed:
    parsed = BytesParser(policy=policy.default).parsebytes(raw)
    assert isinstance(parsed, EmailMessage)
    message = parsed
    from_name, from_address = parseaddr(_header(message, "From"))
    from_address = from_address.lower()[:254]
    reply_to = parseaddr(_header(message, "Reply-To"))[1].lower()[:254]
    found = _MSGID.findall(_header(message, "Message-ID"))
    message_id = found[0] if found else f"<{hashlib.sha256(raw).hexdigest()[:40]}@no-message-id>"
    references = _MSGID.findall(f"{_header(message, 'References')} {_header(message, 'In-Reply-To')}")
    try:
        sent_at = parsedate_to_datetime(_header(message, "Date"))
        sent_at = sent_at if sent_at.tzinfo else sent_at.replace(tzinfo=UTC)
    except (ValueError, TypeError):
        sent_at = None
    report = message.get_content_type() == "multipart/report" or bool(_BOUNCER.match(from_address))
    robot = (
        _header(message, "Auto-Submitted").lower() not in ("", "no")
        or _header(message, "Precedence").lower() in ("bulk", "list", "junk", "auto_reply")
        or any(_header(message, h) for h in ("List-Id", "List-Unsubscribe", "X-Autoreply", "X-Autorespond"))
        or bool(_ROBOT.match(from_address))
        or "@" not in from_address
    )
    if report:
        references = [*_original_ids(message), *references]
    attachments = []
    for part in message.iter_attachments() if message.is_multipart() else []:
        data = part.get_payload(decode=True)
        attachments.append(
            {
                "name": str(part.get_filename() or "file").replace("\x00", "")[:200],
                "mime": part.get_content_type(),
                "size_bytes": len(data) if isinstance(data, bytes) else 0,
            }
        )
    return Parsed(
        kind="bounce" if report else "automated" if robot else "person",
        message_id=message_id,
        references=list(dict.fromkeys(references))[-30:],
        from_address=from_address,
        from_name=from_name[:200],
        reply_to=reply_to,
        to=[a.lower()[:254] for _, a in getaddresses([_header(message, "To"), _header(message, "Cc")]) if a][:50],
        subject=_header(message, "Subject")[:500],
        text=_body(message),
        sent_at=sent_at,
        attachments=attachments[:30],
        bounced=_bounced(message) if report else [],
    )
