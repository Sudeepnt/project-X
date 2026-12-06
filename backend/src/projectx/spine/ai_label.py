"""AI disclosure (blueprint §12 "People not knowing they face an AI": "Every agent message is labelled as coming from
an agent"; §15 "Label agent messages").

Anything an agent writes to a person outside the business (an email, a WhatsApp or social reply, a letter) carries a
plain line saying so, plus a machine-readable header on email. The line is added where the message is queued or sent,
so no department can forget it, and adding it twice is harmless. A business cannot switch it off. Documents the
system produces from records (an invoice, a payslip, a sign-in link) are not agent conversation and stay as they are;
the village labels its own messages (``VillageMessage.label``).
"""

from __future__ import annotations

import html as htmllib

MARK = "Written by an AI agent"
HEADER = {"X-AI-Generated": "true"}


def line(business_name: str) -> str:
    return f"{MARK} working for {business_name}. A person on the team can read your reply."


SHORT = "AI agent for"


def is_labelled(text: str) -> bool:
    return MARK in text or SHORT in text


def text_message(business_name: str, text: str, *, short: bool = False) -> str:
    """For plain-text channels (WhatsApp, letters); ``short`` for channels with tight limits (public replies)."""
    if is_labelled(text):
        return text
    return f"{text.rstrip()} — {SHORT} {business_name}" if short else f"{text.rstrip()}\n\n— {line(business_name)}"


def email(business_name: str, html: str, text: str) -> tuple[str, str]:
    """(html, text) with the label added once at the end."""
    out_text = text_message(business_name, text)
    out_html = html
    if not is_labelled(html):
        note = f'<p style="color:#6b7280;font-size:12px">{htmllib.escape(line(business_name))}</p>'
        out_html = f"{html}{note}"
    return out_html, out_text
