"""What is on the agents' desks: the real words of the latest pieces of work in a department, each in one small,
plain shape a screen can draw (a post, a letter, a conversation, a list with a total, a web page, steps).

Only the business reads this. Nothing is typed for show: a screen holds the words of a record that exists, and says
when it was last touched.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.money import format_money
from projectx.kernel.time import utcnow
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.pictures import with_pictures
from projectx.spine.floor import agents
from projectx.spine.floor.board import Reader, action_title, actions_of
from projectx.spine.tenancy.models import Business

SHOWN = 4
RECENT = timedelta(days=14)
WORDS = 900
ROWS = 5
STATE = {
    "pending": "Waits for a yes",
    "approved": "Being carried out",
    "executed": "Done",
    "done": "Done",
    "rejected": "Turned down",
    "undone": "Undone",
    "failed": "Did not work",
}


def _text(v: Any) -> str:
    return v.strip()[:WORDS] if isinstance(v, str) else ""


def _lines(things: Any, currency: str) -> list[dict[str, str]]:
    out = []
    for row in things if isinstance(things, list) else []:
        if isinstance(row, dict) and row.get("description"):
            amount = row.get("amount_minor")
            out.append(
                {
                    "label": str(row["description"])[:80],
                    "value": format_money(amount, currency) if isinstance(amount, int) else "",
                }
            )
    return out[:ROWS]


def drawn(preview: Any, payload: Any = None) -> dict[str, Any] | None:
    """A card's preview as one small screen; None when it has nothing to read."""
    p = preview if isinstance(preview, dict) else {}
    own = payload if isinstance(payload, dict) else {}
    variants = p.get("variants")
    first = variants[0] if isinstance(variants, list) and variants and isinstance(variants[0], dict) else None
    post = first or (p if p.get("platform") and p.get("text") else None)
    if post is not None:
        media = post.get("media")
        picture = next((m.get("url") for m in media if isinstance(m, dict) and m.get("url")), None) if media else None
        return {
            "shape": "post",
            "platform": post.get("platform"),
            "text": _text(post.get("text")),
            "picture": picture,
            "also": max(len(variants) - 1, 0) if isinstance(variants, list) else 0,
        }
    if p.get("reply"):
        said = [{"from": "them", "text": _text(p["incoming"])}] if _text(p.get("incoming")) else []
        return {"shape": "chat", "messages": [*said, {"from": "us", "text": _text(p["reply"])}]}
    for name in ("invoice", "quote"):
        paper = p.get(name)
        if isinstance(paper, dict) and isinstance(paper.get("lines"), list):
            currency = str(paper.get("currency") or "USD")
            total = paper.get("total_minor")
            return {
                "shape": "paper",
                "title": f"{name.capitalize()} {paper.get('number') or ''}".strip(),
                "rows": _lines(paper["lines"], currency),
                "total": format_money(total, currency) if isinstance(total, int) else None,
            }
    if isinstance(p.get("quotes"), list) and p["quotes"]:
        rows = [
            {
                "label": str(q.get("vendor") or "A seller")[:80],
                "value": format_money(q["amount_minor"], str(q.get("currency") or p.get("currency") or "USD"))
                if isinstance(q.get("amount_minor"), int)
                else "",
            }
            for q in p["quotes"]
            if isinstance(q, dict)
        ]
        return {"shape": "paper", "title": "Prices from sellers", "rows": rows[:ROWS], "total": None}
    if isinstance(p.get("steps"), list) and p["steps"]:
        return {"shape": "steps", "steps": len(p["steps"]), "done": 0}
    if p.get("url"):
        pages = p.get("pages")
        return {
            "shape": "page",
            "url": str(p["url"])[:200],
            "lines": [str(x)[:80] for x in pages if isinstance(x, str)][:ROWS] if isinstance(pages, list) else [],
        }
    if _text(p.get("body")):
        return {"shape": "letter", "subject": _text(p.get("subject"))[:200], "text": _text(p["body"])}
    for source, names in ((p, ("text", "notes", "positioning", "method")), (own, ("text", "body"))):
        for name in names:
            if _text(source.get(name)):
                return {"shape": "note", "text": _text(source[name])}
    return None


async def screens(
    session: AsyncSession, business: Business, reader: Reader, module: str, blobs: Any, now: datetime | None = None
) -> list[dict[str, Any]]:
    """The latest work of up to four different agents of a department, newest first."""
    now = now or utcnow()
    out: list[tuple[datetime, dict[str, Any]]] = []

    def add(key: str, agent: str, title: str, state: str, at: datetime, look: dict[str, Any], **more: Any) -> None:
        out.append(
            (
                at,
                {
                    "key": key,
                    "agent": agent,
                    "agent_title": agents.title(agent),
                    "title": title,
                    "state": state,
                    "at": at.isoformat(),
                    "live": False,
                    "decision_id": None,
                    "ref": None,
                    **look,
                    **more,
                },
            )
        )

    for d in await session.scalars(
        select(Decision)
        .where(
            Decision.business_id == business.id,
            Decision.action_type.in_(actions_of(module)),
            Decision.status.in_(tuple(STATE)),
            Decision.updated_at >= now - RECENT,
            *reader.own,
        )
        .order_by(Decision.updated_at.desc())
        .limit(60)
    ):
        agent = agents.of_action(d.action_type) or agents.ASSISTANT
        if any(s["agent"] == agent for _, s in out):
            continue
        look = drawn(with_pictures(d.preview, blobs), d.payload)
        if look is not None:
            add(
                f"decision:{d.id}",
                agent,
                action_title(d.action_type),
                STATE[d.status],
                d.updated_at,
                look,
                decision_id=str(d.id),
                live=d.status == "approved",
            )
    if module == "ops":
        await _conversation(session, business.id, add, out)
    if module == "strategy":
        await _question(session, business.id, add)
    if module == agents.OWN:
        await _browser(session, business.id, add)
    out.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in out[:SHOWN]]


async def _conversation(session: AsyncSession, business_id: uuid.UUID, add: Any, out: list[Any]) -> None:
    from projectx.modules.ops.models import Ticket, TicketMessage

    latest = await session.scalar(
        select(TicketMessage)
        .where(TicketMessage.business_id == business_id, TicketMessage.direction != "note")
        .order_by(TicketMessage.created_at.desc())
        .limit(1)
    )
    if latest is None:
        return
    ticket = await session.get(Ticket, latest.ticket_id)
    said = list(
        await session.scalars(
            select(TicketMessage)
            .where(TicketMessage.ticket_id == latest.ticket_id, TicketMessage.direction != "note")
            .order_by(TicketMessage.created_at.desc())
            .limit(4)
        )
    )
    # The conversation says more than the one answer that waits inside it.
    out[:] = [x for x in out if x[1]["agent"] != "ops.support"]
    add(
        f"ticket:{latest.ticket_id}",
        "ops.support",
        ticket.subject if ticket else "A customer's question",
        "Waits for an answer" if latest.direction == "in" else "Answered",
        latest.created_at,
        {
            "shape": "chat",
            "messages": [
                {"from": "them" if m.direction == "in" else "us", "text": _text(m.body)[:300]} for m in reversed(said)
            ],
        },
        ref={"kind": "ticket", "id": str(latest.ticket_id)},
    )


async def _question(session: AsyncSession, business_id: uuid.UUID, add: Any) -> None:
    from projectx.modules.strategy.models import SimQuestion

    q = await session.scalar(
        select(SimQuestion)
        .where(SimQuestion.business_id == business_id, SimQuestion.text != "")
        .order_by(SimQuestion.created_at.desc())
        .limit(1)
    )
    if q is None:
        return
    lines = q.answer.get("lines") if isinstance(q.answer, dict) else None
    answer = " ".join(str(x) for x in lines[:2]) if isinstance(lines, list) else q.reply
    running = q.status in ("queued", "running")
    add(
        f"question:{q.id}",
        "strategy.scenarios",
        "A what-if",
        "Running the simulation" if running else "Answered",
        q.finished_at or q.created_at,
        {
            "shape": "chat",
            "messages": [
                {"from": "them", "text": q.text[:300]},
                *([{"from": "us", "text": answer[:400]}] if answer and not running else []),
            ],
        },
        live=running,
    )


async def _browser(session: AsyncSession, business_id: uuid.UUID, add: Any) -> None:
    from projectx.spine.browser.models import BrowserRun, BrowserScript

    row = (
        await session.execute(
            select(BrowserRun, BrowserScript)
            .join(BrowserScript, BrowserScript.id == BrowserRun.script_id)
            .where(BrowserRun.business_id == business_id)
            .order_by(BrowserRun.updated_at.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        return
    run, script = row
    add(
        f"browser_run:{run.id}",
        "spine.browser",
        script.name,
        {"running": "Working now", "done": "Done", "waiting": "Waits for a yes", "failed": "Did not work"}.get(
            run.status, "Stopped"
        ),
        run.updated_at,
        {
            "shape": "steps",
            "host": str(script.allowed_hosts[0]) if script.allowed_hosts else "",
            "steps": len(script.steps),
            "done": len(run.log),
        },
        live=run.status == "running",
    )
