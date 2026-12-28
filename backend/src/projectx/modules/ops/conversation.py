"""The two sides of a ticket: what the customer wrote, what we answered, and notes only the business's people see.

The low-level half of support, which `service.py` (mail, sorting, drafting) and `support.py` (people answering) both
stand on: the business's support settings, the running number, adding a message, and the customer's own page.
"""

from __future__ import annotations

import html
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel import keys
from projectx.kernel.time import utcnow
from projectx.modules.ops.models import Ticket, TicketMessage
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from projectx.settings import Settings

SLA_HOURS: Final[dict[str, int]] = {"urgent": 2, "high": 8, "normal": 24, "low": 72}
CLOSE_AFTER_DAYS = 7  # a question the customer went quiet on; writing again opens it again
PAGE_OPEN_DAYS = 90  # the customer's own page stays readable this long after it was solved
EARLIER = "\n\n--- earlier ---\n"
MAX_BODY = 20_000


def support_settings(business: Business) -> dict[str, Any]:
    """What this business chose for support, with the defaults filled in."""
    own = (business.settings or {}).get("support") or {}
    hours = {**SLA_HOURS, **{k: int(v) for k, v in (own.get("reply_hours") or {}).items() if k in SLA_HOURS}}
    return {
        "help_page": bool(own.get("help_page", False)),
        "welcome": str(own.get("welcome") or ""),
        "sign_off": str(own.get("sign_off") or ""),
        "reply_hours": hours,
        "close_after_days": int(own.get("close_after_days", CLOSE_AFTER_DAYS)),
    }


def due(business: Business, ticket: Ticket) -> datetime:
    """When an answer is promised: from the oldest thing they wrote that nobody has answered."""
    since = ticket.waiting_since or ticket.created_at or utcnow()
    hours: dict[str, int] = support_settings(business)["reply_hours"]
    return since + timedelta(hours=hours.get(ticket.priority, SLA_HOURS["normal"]))


async def next_number(session: AsyncSession, business_id: uuid.UUID) -> int:
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"ticket-no:{business_id}"))))
    return int(await session.scalar(select(func.coalesce(func.max(Ticket.number), 0))) or 0) + 1


async def add_message(
    session: AsyncSession,
    ticket: Ticket,
    *,
    direction: str,
    author: str,
    body: str,
    author_name: str = "",
    user_id: uuid.UUID | None = None,
    channel: str = "email",
    mail_id: uuid.UUID | None = None,
    decision_id: uuid.UUID | None = None,
    at: datetime | None = None,
) -> TicketMessage:
    now = at or utcnow()
    message = TicketMessage(
        business_id=ticket.business_id,
        ticket_id=ticket.id,
        contact_id=ticket.contact_id,
        direction=direction,
        author=author,
        author_name=author_name[:120],
        user_id=user_id,
        body=body[:MAX_BODY],
        channel=channel[:20],
        mail_id=mail_id,
        decision_id=decision_id,
        created_at=now,
    )
    session.add(message)
    if direction != "note":
        ticket.last_message_at = now
    await session.flush()
    return message


def mark_answered(ticket: Ticket) -> None:
    """Something went to the customer: the ball is with them. A late yes never reopens what was closed meanwhile."""
    ticket.first_response_at = ticket.first_response_at or utcnow()
    ticket.waiting_since = None
    if ticket.status != "solved":
        ticket.status = "waiting"


def email_words(business: Business, text: str, link: str | None) -> tuple[str, str]:
    """(html, text) of an answer: the words, the sign-off the business chose, and the way back to the conversation."""
    sign_off = support_settings(business)["sign_off"].strip()
    words = f"{text.strip()}\n\n{sign_off}" if sign_off else text.strip()
    blocks = "".join(
        f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>" for block in words.split("\n\n") if block.strip()
    )
    if link:
        tail = "See the whole conversation, answer there, or tell us it is solved:"
        blocks += f'<p style="font-size:13px;color:#667085">{tail} <a href="{html.escape(link)}">open it here</a>.</p>'
        words += f"\n\n{tail} {link}"
    return blocks, words


# ---------------------------------------------------------------- the customer's own page


def page_url(settings: Settings, ticket: Ticket) -> str:
    """The customer's page for one ticket. The address itself is the key, so it goes to them and nobody else."""
    from projectx.modules.finance.payments import _sign

    token = _sign(keys.signing(settings, "link"), "ticket", ticket.business_id, ticket.id)
    return f"{settings.base_url}/ticket/{token}"


def page_ids(settings: Settings, token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    from projectx.modules.finance.payments import _unsign

    return _unsign(keys.checking(settings, "link"), "ticket", token)


def help_page_url(settings: Settings, business: Business) -> str:
    return f"{settings.base_url}/help/{business.slug}"
