"""Where a business's customers get help without signing in: its help page (articles, and a question of their own) and
the page of one question, where they read the answers, write back, and say whether it is solved.

The help page is open only when the business opened it. A question's page is reached by its address alone, which only
the customer is sent; it holds what was said to them, never notes, names of staff, or anything else of the business.
"""

from __future__ import annotations

import html
import time
import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import client_ip
from projectx.kernel import keys
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.modules.gtm.crm.lifecycle import Cause, upsert_contact
from projectx.modules.gtm.growth.public import _form_token, form_token_valid
from projectx.modules.ops import service as ops
from projectx.modules.ops import support
from projectx.modules.ops.conversation import PAGE_OPEN_DAYS, page_ids, page_url, support_settings
from projectx.modules.ops.models import Article, Ticket
from projectx.services import Services
from projectx.spine.identity.security import hash_ip, throttle
from projectx.spine.ledger.service import Actor
from projectx.spine.lifecycle import queue_email
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact

router = APIRouter(prefix="/api/v1/public", tags=["support: customers"])
HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def _services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"


async def _slow_down(session: AsyncSession, services: Services, request: Request, what: str, limit: int) -> None:
    address = hash_ip(client_ip(request), keys.signing(services.settings, "address"))
    await throttle(session, f"{what}:{address}", limit=limit, window=HOUR)


# ---------------------------------------------------------------- the help page


async def _open_page(services: Services, slug: str) -> Business:
    async with services.db.session() as session:
        business = await session.scalar(select(Business).where(Business.slug == slug[:60], Business.status == "active"))
    if business is None or not support_settings(business)["help_page"]:
        raise NotFound("This help page isn't open")
    return business


@router.get("/help/{slug}")
async def help_page(slug: str, request: Request) -> dict[str, Any]:
    services = _services(request)
    business = await _open_page(services, slug)
    async with services.db.tenant(business.id) as session:
        rows = await session.scalars(select(Article).where(Article.published.is_(True)).order_by(Article.title))
        articles = [{"id": str(a.id), "title": a.title, "body": a.body} for a in rows]
    chosen = support_settings(business)
    ts = int(time.time())
    return {
        "business": business.name,
        "welcome": chosen["welcome"],
        "articles": articles,
        "reply_within_hours": chosen["reply_hours"]["normal"],
        "form": {"ts": ts, "token": _form_token(keys.signing(services.settings, "form"), business.id, ts)},
    }


class AskIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    subject: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=5000)
    # People never see this field; programs that fill in every form do.
    website: str = Field(default="", max_length=300)
    ts: int = 0  # from `form`: a page sent back within two seconds, or a day later, wasn't filled in by a person
    token: str = Field(default="", max_length=64)


@router.post("/help/{slug}/ask", status_code=201)
async def ask(slug: str, body: AskIn, request: Request) -> dict[str, Any]:
    """A customer's question. It gets a page of its own; only the mail has its address, so whoever wrote in another
    person's name never reads the answer."""
    services = _services(request)
    business_id = (await _open_page(services, slug)).id
    genuine = form_token_valid(services.settings, body.token, business_id, body.ts)
    if body.website or not genuine or not 2 <= time.time() - body.ts <= 86_400:
        return {"number": None}  # a program: say thanks, keep nothing
    email = str(body.email).lower()
    async with services.db.tenant(business_id) as session:
        await _slow_down(session, services, request, "help-ask", 10)
        await throttle(session, f"help-ask-to:{business_id}:{email}", limit=5, window=DAY)
        business = await session.get(Business, business_id)
        assert business is not None
        contact, _ = await upsert_contact(
            session,
            business,
            source="help_page",
            cause=Cause("help_page", business_id, Actor.public()),
            email=email,
            name=body.name.strip(),
        )
        ticket = await ops.open_ticket(
            session,
            business,
            subject=body.subject.strip(),
            body=body.text.strip(),
            contact_id=contact.id,
            channel="help_page",
            actor=Actor.public(),
            author_name=body.name.strip(),
        )
        await _we_have_it(session, business, ticket, email, page_url(services.settings, ticket))
        return {"number": ticket.number}


async def _we_have_it(session: AsyncSession, business: Business, ticket: Ticket, email: str, link: str) -> None:
    say = f"We have your question “{ticket.subject}” and will answer you here by email. It is number {ticket.number}."
    more = "You can read it, or add to it, on its own page:"
    await queue_email(
        session,
        to=email,
        subject=f"We have your question: {ticket.subject}"[:300],
        html=f"<p>{html.escape(say)}</p><p>{more} <a href='{html.escape(link)}'>open it here</a>.</p>",
        text=f"{say}\n\n{more} {link}",
        headers={"Auto-Submitted": "auto-replied"},  # so another program doesn't answer it
        business_id=business.id,
        ref=("ticket", ticket.id),
    )


# ---------------------------------------------------------------- one question


async def _theirs(session: AsyncSession, ticket_id: uuid.UUID) -> Ticket:
    ticket = await session.get(Ticket, ticket_id, with_for_update=True)
    contact = await session.get(Contact, ticket.contact_id) if ticket is not None and ticket.contact_id else None
    old = (
        ticket is not None
        and ticket.solved_at is not None
        and ticket.solved_at < utcnow() - timedelta(days=PAGE_OPEN_DAYS)
    )
    if ticket is None or old or (contact is not None and contact.erased_at):
        raise NotFound("This page is no longer here")
    return ticket


def _ids(services: Services, token: str) -> tuple[uuid.UUID, uuid.UUID]:
    ids = page_ids(services.settings, token)
    if ids is None:
        raise NotFound("This page is no longer here")
    return ids


async def _view(session: AsyncSession, ticket: Ticket) -> dict[str, Any]:
    business = await session.get(Business, ticket.business_id)
    assert business is not None
    said = await support.messages(session, ticket, notes=False)
    return {
        "business": business.name,
        "help_page": f"/help/{business.slug}" if support_settings(business)["help_page"] else None,
        "number": ticket.number,
        "subject": ticket.subject,
        "status": ticket.status,
        "rating": ticket.csat,
        "messages": [
            {
                "id": m["id"],
                "from": "you" if m["direction"] == "in" else "them",
                "text": m["body"],
                "ai": m["author"] == "ai",
                "at": m["at"],
            }
            for m in said
            if m["state"] == "sent"  # an answer that hasn't gone out isn't theirs to read yet
        ],
    }


@router.get("/ticket/{token}")
async def ticket_page(token: str, request: Request, response: Response) -> dict[str, Any]:
    services = _services(request)
    _private(response)
    business_id, ticket_id = _ids(services, token)
    async with services.db.tenant(business_id) as session:
        return await _view(session, await _theirs(session, ticket_id))


class SayIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


@router.post("/ticket/{token}/reply")
async def write_back(token: str, body: SayIn, request: Request, response: Response) -> dict[str, Any]:
    services = _services(request)
    _private(response)
    business_id, ticket_id = _ids(services, token)
    if not body.text.strip():
        raise ValidationFailed("Write something first")
    async with services.db.tenant(business_id) as session:
        await _slow_down(session, services, request, "ticket-reply", 20)
        ticket = await _theirs(session, ticket_id)
        business = await session.get(Business, business_id)
        assert business is not None
        contact = await session.get(Contact, ticket.contact_id) if ticket.contact_id else None
        await ops.customer_wrote(
            session,
            business,
            ticket,
            body.text.strip(),
            channel="help_page",
            author_name=(contact.name or "") if contact is not None else "",
        )
        if ticket.assignee_id is not None:
            await notify(
                session,
                business_id,
                user_id=ticket.assignee_id,
                kind="ops.assigned",
                title=f"They wrote back: “{ticket.subject[:150]}”",
                link=f"/support/{ticket.id}",
            )
        return await _view(session, ticket)


class SolvedIn(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)


@router.post("/ticket/{token}/solved")
async def it_is_solved(token: str, body: SolvedIn, request: Request, response: Response) -> dict[str, Any]:
    """The customer says it is solved, and may say how happy they are (now or later)."""
    services = _services(request)
    _private(response)
    business_id, ticket_id = _ids(services, token)
    async with services.db.tenant(business_id) as session:
        await _slow_down(session, services, request, "ticket-solved", 30)
        ticket = await _theirs(session, ticket_id)
        if body.rating is not None:
            ticket.csat = body.rating
        await support.solved(session, business_id, ticket, actor=Actor.public())
        await session.flush()
        return await _view(session, ticket)
