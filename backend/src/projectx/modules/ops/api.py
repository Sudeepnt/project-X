"""Operations endpoints: tickets, help articles, projects and tasks."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select, update

from projectx.api.deps import AdminDep, BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.modules.gtm.crm.lifecycle import Cause, upsert_contact
from projectx.modules.ops import service as ops
from projectx.modules.ops import support
from projectx.modules.ops.conversation import add_message, due, help_page_url, support_settings
from projectx.modules.ops.models import Article, Project, Task, Ticket, TicketMessage
from projectx.modules.ops.views import article_view, customer_names
from projectx.spine.bench import service as bench
from projectx.spine.ledger.service import Actor
from projectx.spine.twin.models import Contact

router = APIRouter(prefix="/api/v1/b/{business_id}/ops", tags=["ops"])


class TicketIn(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20_000)
    contact_id: uuid.UUID | None = None
    # Someone who isn't on record yet: they become a contact, so an answer can reach them.
    name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    channel: str = Field(default="email", max_length=20)


class ArticleIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=50_000)
    published: bool = True


class CsatIn(BaseModel):
    score: int = Field(ge=1, le=5)


async def _tickets(ctx: BusinessDep, tickets: list[Ticket]) -> list[dict[str, Any]]:
    """Tickets with the customer's name and who has each, so a screen needs no second call per row."""
    names = await customer_names(ctx.session, [t.contact_id for t in tickets])
    ours = await support.with_us(ctx.session, [t.id for t in tickets])
    return [
        {
            **ops.ticket_view(t),
            "customer_name": names.get(t.contact_id) if t.contact_id else None,
            "with_projectx": t.id in ours,
        }
        for t in tickets
    ]


@router.get("/tickets")
async def list_tickets(
    ctx: BusinessDep,
    status: str = "open,waiting",
    q: str = "",
    who: Literal["", "me", "nobody", "projectx"] = "",
    kind: str = "",
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """What waits for an answer first, soonest reply-by first; then the rest, newest first when only solved ones are
    asked for. `q` looks in the subject, the words, the customer and the number. Cut with a cursor."""
    n = clamp_limit(limit or 200)
    solved_only = status == "solved"
    order = (
        func.coalesce(Ticket.solved_at, Ticket.updated_at)
        if solved_only
        else func.coalesce(Ticket.sla_due_at, Ticket.created_at)
    )
    stmt = select(Ticket, order.label("at")).where(Ticket.status.in_(status.split(",")))
    words = q.strip()[:100]
    if words:
        found = [
            Ticket.subject.icontains(words, autoescape=True),
            Ticket.body.icontains(words, autoescape=True),
            Ticket.contact_id.in_(
                select(Contact.id).where(
                    or_(*(c.icontains(words, autoescape=True) for c in (Contact.name, Contact.email, Contact.company)))
                )
            ),
        ]
        number = words.lstrip("#")
        if number.isdigit() and len(number) < 10:
            found.append(Ticket.number == int(number))
        stmt = stmt.where(or_(*found))
    if kind:
        stmt = stmt.where(Ticket.kind.in_(kind.split(",")))
    if who == "me":
        stmt = stmt.where(Ticket.assignee_id == ctx.user.id)
    elif who == "nobody":
        stmt = stmt.where(Ticket.assignee_id.is_(None))
    elif who == "projectx":
        stmt = stmt.where(support.is_with_us())
    if cursor:
        ts, last_id = decode_cursor(cursor)
        later = order < ts if solved_only else order > ts
        after = Ticket.id < last_id if solved_only else Ticket.id > last_id
        stmt = stmt.where(or_(later, (order == ts) & after))
    by = (order.desc(), Ticket.id.desc()) if solved_only else (order, Ticket.id)
    rows = list((await ctx.session.execute(stmt.order_by(*by).limit(n + 1))).all())
    more = len(rows) > n
    rows = rows[:n]
    return {
        "items": await _tickets(ctx, [row[0] for row in rows]),
        "counts": await support.counts(ctx.session, ctx.user.id),
        "next_cursor": encode_cursor(rows[-1][1], rows[-1][0].id) if more else None,
    }


@router.post("/tickets", status_code=201)
async def new_ticket(body: TicketIn, ctx: EditorDep) -> dict[str, Any]:
    if body.contact_id is not None and await ctx.session.get(Contact, body.contact_id) is None:
        raise NotFound("Customer not found")
    contact_id = body.contact_id
    if contact_id is None and body.email:
        contact, _ = await upsert_contact(
            ctx.session,
            ctx.business,
            source="support",
            cause=Cause("support", ctx.user.id, Actor.user(ctx.user.id)),
            email=str(body.email),
            name=body.name,
        )
        contact_id = contact.id
    t = await ops.open_ticket(
        ctx.session,
        ctx.business,
        subject=body.subject,
        body=body.body,
        contact_id=contact_id,
        channel=body.channel,
        actor=Actor.user(ctx.user.id),
    )
    return (await _tickets(ctx, [t]))[0]


async def _ticket(ctx: BusinessDep, ticket_id: uuid.UUID) -> Ticket:
    t = await ctx.session.get(Ticket, ticket_id, with_for_update=True)
    if t is None:
        raise NotFound("Ticket not found")
    return t


@router.get("/tickets/{ticket_id}")
async def get_ticket(ticket_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return await _full(ctx, await _ticket(ctx, ticket_id))


async def _full(ctx: BusinessDep, t: Ticket) -> dict[str, Any]:
    await ctx.session.flush()
    return await support.full_view(ctx.session, ctx.services.settings, ctx.business, t)


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    solved: bool = False  # and nothing more is needed
    by_hand: bool = False  # already told them, on the phone or in a chat: only write it down


@router.post("/tickets/{ticket_id}/reply")
async def reply(ticket_id: uuid.UUID, body: ReplyIn, ctx: EditorDep) -> dict[str, Any]:
    """Answer the customer in your own words. It goes out as your decision; a drafted answer that waited is dropped."""
    t = await _ticket(ctx, ticket_id)
    await support.reply(
        ctx.session,
        ctx.business,
        t,
        text=body.text,
        user_id=ctx.user.id,
        author_name=ctx.user.name,
        by_hand=body.by_hand,
        solved=body.solved,
    )
    return await _full(ctx, t)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


@router.post("/tickets/{ticket_id}/note")
async def note(ticket_id: uuid.UUID, body: NoteIn, ctx: EditorDep) -> dict[str, Any]:
    """For your own people. The customer never sees it."""
    t = await _ticket(ctx, ticket_id)
    await add_message(
        ctx.session,
        t,
        direction="note",
        author="person",
        author_name=ctx.user.name,
        user_id=ctx.user.id,
        body=body.text.strip(),
        channel="note",
    )
    return await _full(ctx, t)


class TicketChange(BaseModel):
    priority: Literal["urgent", "high", "normal", "low"] | None = None
    kind: Literal["question", "problem", "feature", "bug", "billing"] | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=300)
    assignee_id: uuid.UUID | None = None  # sent as null: anyone
    contact_id: uuid.UUID | None = None  # who asked, when that wasn't known


@router.patch("/tickets/{ticket_id}")
async def change_ticket(ticket_id: uuid.UUID, body: TicketChange, ctx: EditorDep) -> dict[str, Any]:
    t = await _ticket(ctx, ticket_id)
    if body.priority is not None and body.priority != t.priority:
        t.priority = body.priority
        if t.status == "open":
            t.sla_due_at, t.sla_warned = due(ctx.business, t), False
    if body.kind is not None:
        t.kind = body.kind
    if body.subject is not None:
        t.subject = body.subject.strip()
    if "assignee_id" in body.model_fields_set:
        await support.give_to(ctx.session, t, body.assignee_id, by=ctx.user.id)
    if body.contact_id is not None and body.contact_id != t.contact_id:
        if await ctx.session.get(Contact, body.contact_id) is None:
            raise NotFound("Customer not found")
        t.contact_id = body.contact_id
        await ctx.session.execute(
            update(TicketMessage).where(TicketMessage.ticket_id == t.id).values(contact_id=body.contact_id)
        )
    return await _full(ctx, t)


class HandIn(BaseModel):
    always: bool = False  # and from now on every question that needs a person
    when_paid: bool = False  # the balance is empty and they are adding to it: it goes once the money is in


@router.post("/tickets/{ticket_id}/hand")
async def hand(ticket_id: uuid.UUID, body: HandIn, ctx: EditorDep) -> dict[str, Any]:
    """Send it to a Project X person, who answers for you (paid by the checks in the plan, then the help balance)."""
    if body.always:
        ctx.require("admin")  # a standing rule is a setting
    t = await _ticket(ctx, ticket_id)
    scopes = [ops.REPLY.key] if body.always else []
    before = await bench.rules_at(ctx.session, ctx.business_id, scopes)
    await support.hand_to_us(ctx.session, t, ctx.user.id, always=body.always, when_paid=body.when_paid)
    return {**await _full(ctx, t), "rule_scope": ops.REPLY.key if body.always else None, "before": before}


@router.post("/tickets/{ticket_id}/take-back")
async def take_back(ticket_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    t = await _ticket(ctx, ticket_id)
    await support.take_back(ctx.session, t, ctx.user.id)
    return await _full(ctx, t)


@router.post("/tickets/{ticket_id}/draft")
async def write_a_draft(ticket_id: uuid.UUID, ctx: EditorDep) -> dict[str, str]:
    """An answer to start from, out of your help articles. Nothing is sent. 404 when no article covers it."""
    return {"text": await support.draft(ctx.services, ctx.business_id, ticket_id)}


@router.post("/tickets/{ticket_id}/reopen")
async def reopen(ticket_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    t = await _ticket(ctx, ticket_id)
    await support.reopen(ctx.session, ctx.business, t)
    return await _full(ctx, t)


@router.post("/tickets/{ticket_id}/solve")
async def solve(ticket_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    t = await _ticket(ctx, ticket_id)
    await support.solved(ctx.session, ctx.business_id, t, actor=Actor.user(ctx.user.id))
    return await _full(ctx, t)


@router.post("/tickets/{ticket_id}/csat")
async def csat(ticket_id: uuid.UUID, body: CsatIn, ctx: EditorDep) -> dict[str, Any]:
    t = await _ticket(ctx, ticket_id)
    t.csat = body.score
    return await _full(ctx, t)


# ---------------------------------------------------------------- how support is set up, and how it goes


@router.get("/support")
async def support_overview(ctx: BusinessDep) -> dict[str, Any]:
    """The last thirty days in numbers."""
    return await support.overview(ctx.session, ctx.business)


async def _setup(ctx: BusinessDep) -> dict[str, Any]:
    from projectx.spine.mailbox.service import sending_box

    box = await sending_box(ctx.session)
    published = await ctx.session.scalar(select(func.count()).select_from(Article).where(Article.published.is_(True)))
    rule = await bench.rule_for(ctx.session, ctx.business_id, ops.REPLY.key, support.PACK)
    return {
        **support_settings(ctx.business),
        "help_page_url": help_page_url(ctx.services.settings, ctx.business),
        "mailbox": box.address if box is not None else None,
        "published_articles": int(published or 0),
        "who": {
            "to": rule.handler if rule else "founder",
            "assignee_id": str(rule.assignee_id) if rule and rule.assignee_id else None,
        },
    }


@router.get("/support/setup")
async def setup(ctx: BusinessDep) -> dict[str, Any]:
    return await _setup(ctx)


class ReplyHours(BaseModel):
    urgent: int = Field(ge=1, le=720)
    high: int = Field(ge=1, le=720)
    normal: int = Field(ge=1, le=720)
    low: int = Field(ge=1, le=720)


class SetupIn(BaseModel):
    help_page: bool | None = None
    welcome: str | None = Field(default=None, max_length=300)
    sign_off: str | None = Field(default=None, max_length=300)
    reply_hours: ReplyHours | None = None
    close_after_days: int | None = Field(default=None, ge=0, le=90)


@router.patch("/support/setup")
async def change_setup(body: SetupIn, ctx: AdminDep) -> dict[str, Any]:
    given = body.model_dump(exclude_none=True)
    settings = dict(ctx.business.settings or {})
    settings["support"] = {**(settings.get("support") or {}), **given}
    ctx.business.settings = settings
    if "reply_hours" in given:  # a new promise counts for what still waits
        for t in await ctx.session.scalars(select(Ticket).where(Ticket.status == "open")):
            t.sla_due_at = due(ctx.business, t)
    await ctx.session.flush()
    return await _setup(ctx)


@router.get("/articles")
async def articles(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(Article).order_by(Article.title))).scalars()
    return {"items": [article_view(a) for a in rows]}


@router.post("/articles", status_code=201)
async def add_article(body: ArticleIn, ctx: EditorDep) -> dict[str, Any]:
    a = Article(business_id=ctx.business_id, title=body.title, body=body.body, published=body.published)
    ctx.session.add(a)
    await ctx.session.flush()
    return article_view(a)


@router.get("/projects")
async def projects(ctx: BusinessDep, status: str = "active,on_hold") -> dict[str, Any]:
    rows = list(
        (
            await ctx.session.execute(
                select(Project).where(Project.status.in_(status.split(","))).order_by(Project.started_on.desc())
            )
        ).scalars()
    )
    tasks = list((await ctx.session.execute(select(Task).where(Task.project_id.in_([p.id for p in rows])))).scalars())
    names = await customer_names(ctx.session, [p.contact_id for p in rows])
    return {
        "items": [
            {
                **ops.project_view(p, [t for t in tasks if t.project_id == p.id]),
                "customer_name": names.get(p.contact_id) if p.contact_id else None,
            }
            for p in rows
        ]
    }


@router.post("/tasks/{task_id}/done")
async def task_done(task_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    task = await ctx.session.get(Task, task_id, with_for_update=True)
    if task is None:
        raise NotFound("Task not found")
    project = await ops.complete_task(ctx.session, ctx.business, task, actor=Actor.user(ctx.user.id))
    tasks = list((await ctx.session.execute(select(Task).where(Task.project_id == project.id))).scalars())
    return ops.project_view(project, tasks)
