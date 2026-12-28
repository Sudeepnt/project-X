"""People answering customers: write and send an answer, a private note, who has it, hand it to our people, and how
support is going.

A person's own answer goes through the policy engine as their decision, like everything that leaves the business, and
is sent as theirs. The AI's drafts still wait on their card. Whoever answers, the conversation has it once.
"""

from __future__ import annotations

import statistics
import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, NotFound, PolicyBlocked, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.modules.ops import service as ops
from projectx.modules.ops.conversation import add_message, due, mark_answered, page_url, support_settings
from projectx.modules.ops.models import Article, Ticket, TicketMessage
from projectx.modules.ops.views import customer_names
from projectx.spine.bench import service as bench
from projectx.spine.bench.models import HelpItem
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.models import Decision
from projectx.spine.gateway.contracts import ChatMessage, GatewayError, ModelRequest
from projectx.spine.identity.models import User
from projectx.spine.ledger.service import Actor
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business, Membership
from projectx.spine.tenancy.service import role_at_least
from projectx.spine.twin.models import Contact

if TYPE_CHECKING:
    from projectx.services import Services
    from projectx.settings import Settings

PACK = "ops.support"
LOOK_BACK_DAYS = 30
WEEKS = 8


# ---------------------------------------------------------------- who has it


async def open_help(session: AsyncSession, ticket: Ticket) -> HelpItem | None:
    """The open piece of work for a person about this ticket: its card, or the ticket itself."""
    about = HelpItem.decision_id == ticket.decision_id if ticket.decision_id else None
    this = (HelpItem.subject_type == "ticket") & (HelpItem.subject_id == ticket.id)
    item: HelpItem | None = await session.scalar(
        select(HelpItem)
        .where(
            HelpItem.business_id == ticket.business_id,
            HelpItem.status.in_(bench.OPEN),
            this if about is None else (this | about),
        )
        .order_by((HelpItem.handler == "projectx").desc(), HelpItem.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    return item


def is_with_us() -> ColumnElement[bool]:
    """For any query over tickets: a Project X person has this one."""
    return exists().where(
        HelpItem.business_id == Ticket.business_id,
        HelpItem.handler == "projectx",
        HelpItem.status.in_(bench.OPEN),
        ((HelpItem.subject_type == "ticket") & (HelpItem.subject_id == Ticket.id))
        | (HelpItem.decision_id == Ticket.decision_id),
    )


async def with_us(session: AsyncSession, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not ids:
        return set()
    return set(await session.scalars(select(Ticket.id).where(Ticket.id.in_(ids), is_with_us())))


async def by_standing_choice(session: AsyncSession, ticket: Ticket) -> HelpItem | None:
    """No draft to approve. When this business always sends its questions to somebody, this one goes there too."""
    rule = await bench.rule_for(session, ticket.business_id, ops.REPLY.key, PACK)
    if rule is None or rule.handler == "founder" or await open_help(session, ticket) is not None:
        return None
    if rule.handler == "team":
        if ticket.assignee_id is None and rule.assignee_id is not None:
            await give_to(session, ticket, rule.assignee_id, by=None)
        return None
    return await _raise(session, ticket, actor=Actor.agent(PACK))


async def _raise(session: AsyncSession, ticket: Ticket, *, actor: Actor, send_to: str | None = None) -> HelpItem:
    item = await bench.raise_item(
        session,
        ticket.business_id,
        source="founder" if send_to else "agent",
        kind="answer",
        title=f"Answer “{ticket.subject[:150]}”",
        action_type=ops.REPLY.key,
        pack=PACK,
        subject=("ticket", ticket.id),
        due_at=ticket.sla_due_at,
        priority=25 if ticket.priority in ("urgent", "high") else 45,
        actor=actor,
        send_to=send_to,
    )
    return item


async def give_to(session: AsyncSession, ticket: Ticket, user_id: uuid.UUID | None, *, by: uuid.UUID | None) -> None:
    """One member of the business has it from now on; None puts it back for anyone."""
    if user_id is not None:
        membership = await session.get(Membership, (user_id, ticket.business_id))
        if membership is None or not role_at_least(membership.role, "editor"):
            raise ValidationFailed("That person needs to be on the team as an editor or above to answer customers")
    if ticket.assignee_id == user_id:
        return
    ticket.assignee_id = user_id
    if user_id is not None and user_id != by:
        await notify(
            session,
            ticket.business_id,
            user_id=user_id,
            kind="ops.assigned",
            title=f"Over to you: “{ticket.subject[:150]}”",
            body=ticket.summary,
            link=f"/support/{ticket.id}",
        )


async def hand_to_us(
    session: AsyncSession, ticket: Ticket, by: uuid.UUID, *, always: bool = False, when_paid: bool = False
) -> HelpItem:
    """Send it to a Project X person: with its drafted answer if there is one, else to write the answer.
    `when_paid`: the balance is empty and they are adding to it, so it goes over once the money is in."""
    if ticket.status == "solved":
        raise Conflict("This question is solved. Open it again first.")
    if always:
        await bench.set_rule(session, ticket.business_id, ops.REPLY.key, "projectx", None, by)
    item = await open_help(session, ticket)
    if item is None:
        item = await _raise(session, ticket, actor=Actor.user(by), send_to="projectx")
    elif item.handler != "projectx":
        await bench.route(session, item, "projectx", routed_by="founder", actor=Actor.user(by))
    if (
        item.handler != "projectx" and not when_paid
    ):  # the help balance can't pay for it: it stayed here, and they were told why
        raise Conflict(
            "Your help balance is empty, so this stays with you. Add to it, then send it again.", code="wallet_empty"
        )
    return item


async def take_back(session: AsyncSession, ticket: Ticket, by: uuid.UUID) -> None:
    item = await open_help(session, ticket)
    if item is None or item.handler != "projectx":
        return
    if item.decision_id is not None:  # the drafted answer waits for them again
        await bench.route(session, item, "founder", routed_by="founder", actor=Actor.user(by), quiet=True)
    else:
        await bench._finish(session, item, None, "cancelled")


# ---------------------------------------------------------------- answering


async def reply(
    session: AsyncSession,
    business: Business,
    ticket: Ticket,
    *,
    text: str,
    user_id: uuid.UUID,
    author_name: str,
    from_us: bool = False,
    by_hand: bool = False,
    solved: bool = False,
) -> TicketMessage:
    """A person's answer. `by_hand`: they already told the customer (on the phone, in a chat); it is only written
    down. `from_us`: a Project X person answers on the business's behalf."""
    words = text.strip()
    if not words:
        raise ValidationFailed("Write the answer first")
    contact = await session.get(Contact, ticket.contact_id) if ticket.contact_id else None
    if not by_hand and (contact is None or not contact.email or contact.erased_at):
        raise ValidationFailed(
            "There is no email address for this customer. Add one, or tell them yourself and write down what you said."
        )
    author = "projectx" if from_us else "person"
    card = await session.get(Decision, ticket.decision_id) if ticket.decision_id else None
    decision_id = None
    if ticket.reply_draft and words == ticket.reply_draft.strip():
        author = "ai"  # the AI's words, sent by a person as they are: the customer is told so
    if author == "ai" and not by_hand and not from_us and card is not None and card.status == "pending":
        # The draft that waits, sent as it is: this is their yes to its card, and counts as one.
        decision_id = (await decisions.approve(session, business.id, card.id, user_id)).id
    elif not by_hand:
        outcome = await decisions.propose(
            session,
            business.id,
            decisions.Proposal(
                action_type=ops.REPLY.key,
                title=f"Answer “{ticket.subject[:150]}”",
                summary=words[:500],
                payload={"ticket_id": str(ticket.id), "text": words},
                subject=("ticket", ticket.id),
                requested_by=f"user:{user_id}",
                own_words_of=user_id,
            ),
        )
        decision_id = outcome.decision_id
        if decision_id is None:
            reasons = outcome.verdict.reasons
            raise PolicyBlocked(reasons[0].message if reasons else "Your rules don't allow this to be sent")
    if card is None or decision_id != card.id:
        await ops.withdraw_draft(session, ticket, "A person answered the customer.")
    message = await add_message(
        session,
        ticket,
        direction="out",
        author=author,
        author_name=author_name,
        user_id=user_id,
        body=words,
        channel=ticket.channel if by_hand else "email",
        decision_id=decision_id,
    )
    ticket.reply_draft = None
    item = await open_help(session, ticket)
    if item is not None:
        await bench._finish(session, item, user_id, "done", note="Answered the customer.")
    mark_answered(ticket)
    if solved:
        await ops.solve(session, business.id, ticket, actor=Actor.user(user_id))
    return message


async def reopen(session: AsyncSession, business: Business, ticket: Ticket) -> None:
    if ticket.status != "solved":
        return
    ticket.status, ticket.solved_at, ticket.waiting_since = "open", None, utcnow()
    ticket.sla_due_at, ticket.sla_warned = due(business, ticket), False


async def solved(session: AsyncSession, business_id: uuid.UUID, ticket: Ticket, *, actor: Actor) -> None:
    """Closed, by anyone. Work about it that waited for a person has nothing left to do."""
    await ops.solve(session, business_id, ticket, actor=actor)
    item = await open_help(session, ticket)
    if item is not None:
        await bench._finish(session, item, None, "cancelled")


# ---------------------------------------------------------------- a draft when a person asks for one


async def draft(services: Services, business_id: uuid.UUID, ticket_id: uuid.UUID) -> str:
    """An answer to start from, written only from the business's help articles. Nothing is sent and no card is made."""
    async with services.db.tenant(business_id) as session:
        ticket = await session.get(Ticket, ticket_id)
        if ticket is None:
            raise NotFound("Question not found")
        text = f"{ticket.subject}\n\n{ticket.body}"[:6000]
        article = await ops.best_article(session, text)
        found = (article.id, article.title, article.body[:6000]) if article else None
    nothing = NotFound("None of your help articles answers this. Write the answer yourself, then save it as one.")
    if found is None:
        raise nothing
    try:
        answer = (
            await services.gateway.run(
                business_id,
                ModelRequest(
                    task="ops.answer",
                    system=ops.ANSWER_SYSTEM,
                    messages=[ChatMessage("user", f"ARTICLE: {found[1]}\n{found[2]}\n\nCUSTOMER:\n{text}")],
                    output_schema=ops.Answer,
                    max_tokens=600,
                    rung="small",
                    max_rung="mid",
                    second_look=ops.ANSWER_CHECK,
                    context={"text": text, "article": found[2]},
                ),
            )
        ).parsed_as(ops.Answer)
    except GatewayError as exc:
        raise Conflict("The writing helper is busy. Try again in a moment.") from exc
    if not answer.can_answer or not answer.reply.strip() or not ops._quoted(answer.quote, found[2]):
        raise nothing
    async with services.db.tenant(business_id) as session:
        ticket = await session.get(Ticket, ticket_id, with_for_update=True)
        assert ticket is not None
        card = await session.get(Decision, ticket.decision_id) if ticket.decision_id else None
        if card is None or card.status != "pending":  # a card that waits keeps its own words
            ticket.reply_draft, ticket.article_id = answer.reply.strip(), found[0]
    return answer.reply.strip()


# ---------------------------------------------------------------- what the screens read


def _iso(at: datetime | None) -> str | None:
    return at.isoformat() if at else None


SENT = ("executed", "done", "undone")


async def messages(
    session: AsyncSession, ticket: Ticket, *, notes: bool = True, limit: int = 300
) -> list[dict[str, Any]]:
    """The conversation, oldest first. An answer is "sending" until it has really gone, or "failed"."""
    rows = list(
        await session.scalars(
            select(TicketMessage)
            .where(TicketMessage.ticket_id == ticket.id, *(() if notes else (TicketMessage.direction != "note",)))
            .order_by(TicketMessage.created_at.desc(), TicketMessage.id.desc())
            .limit(limit)
        )
    )[::-1]
    ids = {m.decision_id for m in rows if m.decision_id}
    states: dict[uuid.UUID, str] = {}
    if ids:
        found = await session.execute(select(Decision.id, Decision.status).where(Decision.id.in_(ids)))
        states = {row[0]: row[1] for row in found.all()}
    people = {m.user_id for m in rows if m.user_id and not m.author_name}
    names: dict[uuid.UUID, str] = {}
    if people:
        found = await session.execute(select(User.id, User.name).where(User.id.in_(people)))
        names = {row[0]: row[1] for row in found.all()}

    def state(m: TicketMessage) -> str:
        if m.decision_id is None or m.decision_id not in states:
            return "sent"
        status = states[m.decision_id]
        return "sent" if status in SENT else "failed" if status in ("failed", "cancelled", "expired") else "sending"

    return [
        {
            "id": str(m.id),
            "direction": m.direction,
            "author": m.author,
            "author_name": m.author_name or (names.get(m.user_id, "") if m.user_id else ""),
            "user_id": str(m.user_id) if m.user_id else None,
            "body": m.body,
            "channel": m.channel,
            "state": state(m),
            "decision_id": str(m.decision_id) if m.decision_id else None,
            "at": _iso(m.created_at),
        }
        for m in rows
    ]


async def full_view(session: AsyncSession, settings: Settings, business: Business, ticket: Ticket) -> dict[str, Any]:
    """One question with everything its page shows."""
    contact = await session.get(Contact, ticket.contact_id) if ticket.contact_id else None
    if contact is not None and contact.erased_at:
        contact = None
    names = await customer_names(session, [ticket.contact_id])
    earlier: list[Any] = []
    if contact is not None:
        earlier = list(
            await session.scalars(
                select(Ticket)
                .where(Ticket.contact_id == contact.id, Ticket.id != ticket.id)
                .order_by(Ticket.created_at.desc())
                .limit(5)
            )
        )
    article = await session.get(Article, ticket.article_id) if ticket.article_id else None
    card = await session.get(Decision, ticket.decision_id) if ticket.decision_id else None
    item = await open_help(session, ticket)
    with_us = None
    if item is not None and item.handler == "projectx":
        with_us = {"item_id": str(item.id), "in_hand": item.status == "claimed", "always": item.routed_by == "rule"}
    returned = None
    if item is not None and item.routed_by == "returned":
        returned = item.returned_reason
    rule = await bench.rule_for(session, business.id, ops.REPLY.key, PACK)
    return {
        **ops.ticket_view(ticket),
        "customer_name": names.get(ticket.contact_id) if ticket.contact_id else None,
        "customer": {
            "id": str(contact.id),
            "name": contact.name,
            "email": contact.email,
            "company": contact.company,
            "stage": contact.stage,
            "lifetime_value_minor": contact.lifetime_value_minor,
            "since": _iso(contact.created_at),
        }
        if contact is not None
        else None,
        "earlier": [
            {
                "id": str(t.id),
                "number": t.number,
                "subject": t.subject,
                "status": t.status,
                "created_at": _iso(t.created_at),
            }
            for t in earlier
        ],
        "messages": await messages(session, ticket),
        "article": {"id": str(article.id), "title": article.title} if article is not None else None,
        "draft_waits": card is not None and card.status == "pending",
        "with_us": with_us,
        "returned": returned,
        "always_ours": rule is not None and rule.handler == "projectx",
        "customer_link": page_url(settings, ticket),
    }


async def for_operator(session: AsyncSession, ticket_id: uuid.UUID) -> dict[str, Any] | None:
    """What a Project X person who has this in hand works from: the conversation and what it is about. The customer's
    first name only; no address, no history, no notes (those are for the business's own people)."""
    ticket = await session.get(Ticket, ticket_id)
    if ticket is None:
        return None
    contact = await session.get(Contact, ticket.contact_id) if ticket.contact_id else None
    business = await session.get(Business, ticket.business_id)
    assert business is not None
    found = await ops.best_article(session, f"{ticket.subject}\n\n{ticket.body}"[:6000])
    return {
        "number": ticket.number,
        "subject": ticket.subject,
        "status": ticket.status,
        "kind": ticket.kind,
        "priority": ticket.priority,
        "sentiment": ticket.sentiment,
        "due_at": _iso(ticket.sla_due_at) if ticket.status == "open" else None,
        "customer": (contact.name or "").split(" ")[0] if contact is not None and not contact.erased_at else "",
        "can_email": bool(contact is not None and contact.email and not contact.erased_at),
        "sign_off": support_settings(business)["sign_off"],
        "article": {"title": found.title, "body": found.body[:6000]} if found is not None else None,
        "messages": [
            {k: m[k] for k in ("id", "direction", "author", "body", "state", "at")}
            for m in await messages(session, ticket, notes=False)
        ],
    }


# ---------------------------------------------------------------- how it is going


def _middle(values: list[float]) -> int | None:
    return round(statistics.median(values)) if values else None


async def counts(session: AsyncSession, user_id: uuid.UUID | None = None) -> dict[str, int]:
    """The numbers on the list's tabs."""
    now = utcnow()
    row = (
        await session.execute(
            select(
                func.count().filter(Ticket.status == "open"),
                func.count().filter(Ticket.status == "waiting"),
                func.count().filter(Ticket.status == "open", Ticket.sla_due_at < now),
                func.count().filter(Ticket.status != "solved", Ticket.assignee_id == user_id),
            )
        )
    ).one()
    n = {"open": int(row[0]), "waiting": int(row[1]), "late": int(row[2])}
    return n if user_id is None else {**n, "mine": int(row[3])}


async def overview(session: AsyncSession, business: Business) -> dict[str, Any]:
    """The last thirty days: how fast, how happy, what about, where from, and week by week."""
    now = utcnow()
    since = now - timedelta(days=LOOK_BACK_DAYS)
    rows = (
        await session.execute(
            select(Ticket.kind, Ticket.channel, Ticket.created_at, Ticket.first_response_at, Ticket.solved_at).where(
                Ticket.created_at >= since
            )
        )
    ).all()
    first = [(r.first_response_at - r.created_at).total_seconds() / 60 for r in rows if r.first_response_at]
    solving = [(r.solved_at - r.created_at).total_seconds() / 3600 for r in rows if r.solved_at]
    happy, rated = (
        await session.execute(select(func.avg(Ticket.csat), func.count(Ticket.csat)).where(Ticket.solved_at >= since))
    ).one()
    answers = await session.execute(
        select(TicketMessage.author, func.count())
        .where(TicketMessage.direction == "out", TicketMessage.created_at >= since)
        .group_by(TicketMessage.author)
    )
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    edges = [start - timedelta(weeks=i) for i in range(WEEKS - 1, -1, -1)]
    came: Counter[datetime] = Counter()
    done: Counter[datetime] = Counter()
    for column, tally in ((Ticket.created_at, came), (Ticket.solved_at, done)):
        for at in await session.scalars(select(column).where(column >= edges[0])):
            if at is not None:
                tally[at.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=at.weekday())] += 1
    return {
        "days": LOOK_BACK_DAYS,
        "came_in": len(rows),
        "solved": len(solving),
        **await counts(session),
        "first_reply_minutes": _middle(first),
        "solve_hours": _middle(solving),
        "happiness": round(float(happy), 2) if happy is not None else None,
        "rated": int(rated or 0),
        "about": [{"key": k, "count": n} for k, n in Counter(r.kind for r in rows).most_common()],
        "came_by": [{"key": k, "count": n} for k, n in Counter(r.channel for r in rows).most_common()],
        "answered_by": [{"key": author, "count": int(n)} for author, n in answers.all()],
        "weeks": [{"week": e.date().isoformat(), "came_in": came[e], "solved": done[e]} for e in edges],
    }


# ---------------------------------------------------------------- questions that went quiet


async def close_quiet(services: Services, business_id: uuid.UUID) -> int:
    """We answered and heard nothing for a week (the business picks the days, or never): solved. If the customer
    writes again it opens again by itself."""
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        days = support_settings(business)["close_after_days"] if business is not None else 0
        if not days:
            return 0
        quiet = list(
            await session.scalars(
                select(Ticket)
                .where(
                    Ticket.status == "waiting",
                    func.coalesce(Ticket.last_message_at, Ticket.updated_at) < utcnow() - timedelta(days=days),
                )
                .limit(500)
                .with_for_update(skip_locked=True)
            )
        )
        for ticket in quiet:
            await solved(session, business_id, ticket, actor=ops.AGENT)
        return len(quiet)
