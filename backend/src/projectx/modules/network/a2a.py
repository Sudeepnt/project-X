"""Agent-to-agent over the open A2A standard (blueprint §9 standards: "A2A for agent-to-agent").

Inside the village, members' agents meet in the deal room. A2A lets agents from outside talk to a listed member,
and lets a member's agent talk to agents elsewhere, with the village's rules intact:

- Every listed member publishes an agent card and a JSON-RPC endpoint (`message/send`, `tasks/get`,
  `tasks/cancel`). Inbound text is information for the founder, never an instruction; offers must come as a
  structured form (title, price, currency, dates, scope). Outside market hours the task waits.
- Nothing said over A2A binds the business: replies and outbound messages are decisions the policy engine sorts,
  every outbound message is labelled as written by an AI agent, the mandate's never-share list is enforced, and
  the business's signed intent mandate (AP2) travels with it so the other side can check its limits.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Forbidden, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.modules.network.village import _check_never_share, _clean, mandate_of, next_open
from projectx.modules.network.village_models import VillageMember
from projectx.services import Services
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.jobs.registry import PermanentFailure
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

PROTOCOL = "0.3.0"
MAX_NEW_TASKS_PER_DAY = 50
AI_LABEL = "Written by {name}'s AI agent. Nothing here binds {name} until a person signs."

REPLY = register_action(
    ActionType(
        key="network.a2a.reply",
        module="network",
        pack="network.village",
        title="Reply to an outside agent",
        yes="Approve and send",
        description="Answer a message another business's AI sent you.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,  # a sent message can't be unsent: a person always says yes
    )
)
SEND = register_action(
    ActionType(
        key="network.a2a.send",
        module="network",
        pack="network.village",
        title="Message an outside agent",
        yes="Approve and send",
        description="Write to another business's AI.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,  # a sent message can't be unsent: a person always says yes
    )
)


class A2ATask(IdMixin, TimestampMixin, TenantMixin, Base):
    """A conversation an outside agent started with this business."""

    __tablename__ = "a2a_tasks"

    member_id: Mapped[uuid.UUID]
    context_id: Mapped[str] = mapped_column(String(100))
    remote_agent: Mapped[str] = mapped_column(String(200), default="")
    remote_url: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="submitted")
    history: Mapped[list[Any]] = mapped_column(default=list)
    offer: Mapped[dict[str, Any] | None]
    read_after: Mapped[datetime | None]  # outside market hours: when the founder sees it


class A2AOutbound(IdMixin, TimestampMixin, TenantMixin, Base):
    """A conversation this business's agent started with an agent elsewhere."""

    __tablename__ = "a2a_outbound"

    agent_url: Mapped[str] = mapped_column(String(500))
    agent_name: Mapped[str] = mapped_column(String(200), default="")
    endpoint: Mapped[str] = mapped_column(String(500))
    remote_task_id: Mapped[str | None] = mapped_column(String(200))
    context_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    history: Mapped[list[Any]] = mapped_column(default=list)
    decision_id: Mapped[uuid.UUID | None]


class OfferForm(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    price_minor: int = Field(ge=0)
    currency: str = Field(min_length=3, max_length=3)
    start: date
    end: date
    scope: str = Field(min_length=2, max_length=2000)


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def check_never_share(mandate: Any, *texts: str) -> None:
    _check_never_share(mandate, *texts)


def clean(text: str, limit: int) -> str:
    return _clean(text, limit)


def card(member: VillageMember, base_url: str) -> dict[str, Any]:
    url = f"{base_url}/a2a/{member.id}"
    return {
        "protocolVersion": PROTOCOL,
        "name": member.name,
        "description": member.summary or f"Sells: {', '.join(member.sells)}. Needs: {', '.join(member.needs)}.",
        "url": url,
        "preferredTransport": "JSONRPC",
        "version": "1.0.0",
        "provider": {"organization": member.name, "url": url},
        "capabilities": {"streaming": False, "pushNotifications": False, "stateTransitionHistory": True},
        "defaultInputModes": ["text/plain", "application/json"],
        "defaultOutputModes": ["text/plain", "application/json"],
        "skills": [
            {
                "id": "enquiry",
                "name": "Ask about work",
                "description": "Ask what this business sells or needs. A person reads it during market hours.",
                "tags": [*member.sells, *member.needs][:20],
            },
            {
                "id": "offer",
                "name": "Send a structured offer",
                "description": "A data part {'offer': {title, price_minor, currency, start, end, scope}}. Free text "
                "is information only; offers are only read as this form, and only a person can accept.",
                "tags": ["offer", "quote"],
            },
        ],
        "extensions": {
            "market_hours": {"start": member.hours_start, "end": member.hours_end, "timezone": member.timezone},
            "verified": member.verification == "verified",
            "mandates_jwks": f"{url}/jwks.json",
        },
    }


async def listed(services: Services, member_id: uuid.UUID) -> VillageMember:
    async with services.db.session() as session:
        m = await session.get(VillageMember, member_id)
    if m is None or m.status != "listed":
        raise NotFound("No agent here")
    return m


def _task_view(t: A2ATask) -> dict[str, Any]:
    last_agent = next((h for h in reversed(t.history) if h["role"] == "agent"), None)
    return {
        "kind": "task",
        "id": str(t.id),
        "contextId": t.context_id,
        "status": {
            "state": t.status,
            "timestamp": t.updated_at.isoformat() if t.updated_at else utcnow().isoformat(),
            **({"message": _message(last_agent, t)} if last_agent else {}),
        },
        "history": [_message(h, t) for h in t.history],
    }


def _message(h: dict[str, Any], t: A2ATask) -> dict[str, Any]:
    parts: list[dict[str, Any]] = [{"kind": "text", "text": h["text"]}] if h.get("text") else []
    if h.get("data"):
        parts.append({"kind": "data", "data": h["data"]})
    return {
        "kind": "message",
        "role": h["role"],
        "messageId": h["id"],
        "taskId": str(t.id),
        "contextId": t.context_id,
        "parts": parts,
    }


def _parse_parts(message: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    texts: list[str] = []
    offer = None
    for part in message.get("parts") or []:
        if not isinstance(part, dict):
            continue
        if part.get("kind") == "text" and isinstance(part.get("text"), str):
            texts.append(part["text"])
        elif part.get("kind") == "data" and isinstance(part.get("data"), dict) and "offer" in part["data"]:
            try:
                offer = OfferForm.model_validate(part["data"]["offer"]).model_dump(mode="json")
            except ValidationError:
                raise RpcError(-32602, "An offer must be {title, price_minor, currency, start, end, scope}") from None
            if offer["end"] < offer["start"]:
                raise RpcError(-32602, "The offer ends before it starts")
    text = _clean("\n".join(texts), 4000).strip()
    if not text and offer is None:
        raise RpcError(-32602, "Send a text part or an offer")
    return text, offer


async def handle(services: Services, member_id: uuid.UUID, rpc: dict[str, Any]) -> dict[str, Any]:
    """One JSON-RPC call to a member's agent. Returns the JSON-RPC response object."""
    rid = rpc.get("id")
    try:
        if rpc.get("jsonrpc") != "2.0" or not isinstance(rpc.get("method"), str):
            raise RpcError(-32600, "Invalid request")
        member = await listed(services, member_id)
        params: dict[str, Any] = rpc["params"] if isinstance(rpc.get("params"), dict) else {}
        method = rpc["method"]
        if method == "message/send":
            result = await _send(services, member, params)
        elif method == "tasks/get":
            result = _task_view(await _task(services, member, params))
        elif method == "tasks/cancel":
            result = await _cancel(services, member, params)
        else:
            raise RpcError(-32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": result}
    except RpcError as exc:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": exc.code, "message": exc.message}}


async def _task(services: Services, member: VillageMember, params: dict[str, Any]) -> A2ATask:
    try:
        tid = uuid.UUID(str(params.get("id")))
    except ValueError:
        raise RpcError(-32001, "Task not found") from None
    async with services.db.tenant(member.business_id) as session:
        t = await session.get(A2ATask, tid)
        if t is None or t.member_id != member.id:
            raise RpcError(-32001, "Task not found")
        session.expunge(t)
    return t


async def _cancel(services: Services, member: VillageMember, params: dict[str, Any]) -> dict[str, Any]:
    t = await _task(services, member, params)
    async with services.db.tenant(member.business_id) as session:
        row = await session.get(A2ATask, t.id, with_for_update=True)
        assert row is not None
        if row.status in ("completed", "canceled", "rejected"):
            raise RpcError(-32002, "Task can't be canceled")
        row.status = "canceled"
        await session.flush()
        await session.refresh(row)
        session.expunge(row)
    return _task_view(row)


async def _send(services: Services, member: VillageMember, params: dict[str, Any]) -> dict[str, Any]:
    from projectx.spine.notifications.service import notify

    message = params.get("message")
    if not isinstance(message, dict):
        raise RpcError(-32602, "params.message is required")
    text, offer = _parse_parts(message)
    meta: dict[str, Any] = params["metadata"] if isinstance(params.get("metadata"), dict) else {}
    agent: dict[str, Any] = meta["agent"] if isinstance(meta.get("agent"), dict) else {}
    now = utcnow()
    opens = next_open(member, now)
    entry = {
        "id": str(message.get("messageId") or uuid.uuid4())[:100],
        "role": "user",
        "text": text,
        "data": {"offer": offer} if offer else None,
        "at": now.isoformat(),
        "treat_as": "information",
    }
    async with services.db.tenant(member.business_id) as session:
        task_id = message.get("taskId")
        t: A2ATask | None = None
        if task_id:
            try:
                t = await session.get(A2ATask, uuid.UUID(str(task_id)), with_for_update=True)
            except ValueError:
                t = None
            if t is None or t.member_id != member.id:
                raise RpcError(-32001, "Task not found")
            if t.status in ("completed", "canceled", "rejected"):
                raise RpcError(-32002, "That conversation is closed; start a new one")
            t.history = [*t.history, entry]
            t.status = "submitted"
            if offer:
                t.offer = offer
        else:
            today = now.replace(hour=0, minute=0, second=0, microsecond=0)
            started = await session.scalar(
                select(func.count())
                .select_from(A2ATask)
                .where(A2ATask.member_id == member.id, A2ATask.created_at >= today)
            )
            if int(started or 0) >= MAX_NEW_TASKS_PER_DAY:
                raise RpcError(-32000, "This agent is taking no new conversations today")
            t = A2ATask(
                business_id=member.business_id,
                member_id=member.id,
                context_id=str(message.get("contextId") or uuid.uuid4())[:100],
                remote_agent=_clean(str(agent.get("name") or "an outside agent"), 200),
                remote_url=str(agent.get("url"))[:500] if agent.get("url") else None,
                history=[entry],
                offer=offer,
            )
            session.add(t)
        waiting = opens > now
        t.read_after = opens if waiting else None
        ack = (
            f"Received. {member.name}'s market hours open at {opens.isoformat()}; it will be read then."
            if waiting
            else f"Received. {member.name} will read it; nothing here binds either side until a person signs."
        )
        t.history = [
            *t.history,
            {"id": str(uuid.uuid4()), "role": "agent", "text": ack, "data": None, "at": now.isoformat()},
        ]
        await session.flush()
        if not waiting:
            await notify(
                session,
                member.business_id,
                kind="network.a2a.message",
                title=f"{t.remote_agent} sent {'an offer' if offer else 'a message'}",
                body=text[:300],
                link=f"/experts/{t.id}?of=in",
                subject=("a2a_task", t.id),
            )
        await session.refresh(t)
        session.expunge(t)
    return _task_view(t)


@executor(REPLY.key)
async def _reply(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        t = await session.get(A2ATask, uuid.UUID(ctx.payload["task_id"]), with_for_update=True)
        if t is None:
            raise PermanentFailure("conversation not found")
        if t.status in ("canceled", "rejected"):
            raise PermanentFailure("the other side closed the conversation")
        business = await session.get(Business, ctx.business_id)
        assert business is not None
        try:
            check_never_share(await mandate_of(session, business), ctx.payload["text"])
        except Forbidden as exc:
            raise PermanentFailure(str(exc)) from None
        label = AI_LABEL.format(name=business.name)
        t.history = [
            *t.history,
            {
                "id": str(uuid.uuid4()),
                "role": "agent",
                "text": f"{ctx.payload['text']}\n\n{label}",
                "data": {"ai_generated": True},
                "at": utcnow().isoformat(),
            },
        ]
        t.status = "completed" if ctx.payload.get("done") else "input-required"
    return ExecutionResult(data={"task_id": ctx.payload["task_id"]}, summary="Replied to the outside agent.")


async def fetch_card(agent_url: str) -> tuple[dict[str, Any], str]:
    """Read another company's agent card (its address, or the card's own address)."""
    import orjson

    from projectx.spine.safe_fetch import fetch_public

    url = agent_url.rstrip("/")
    tries = [url] if url.endswith(".json") else [f"{url}/.well-known/agent-card.json", f"{url}/.well-known/agent.json"]
    for candidate in tries:
        try:
            res = await fetch_public(candidate)
        except ValidationFailed:
            raise
        except Exception:  # noqa: S112 - an unreachable card is tried at the next address
            continue
        if res.status == 200:
            try:
                data = orjson.loads(res.text)
            except orjson.JSONDecodeError:
                continue
            if isinstance(data, dict) and isinstance(data.get("url"), str) and data["url"].startswith("https://"):
                return data, candidate
    raise ValidationFailed("No business assistant answers at that address. Check the address with them.")


@executor(SEND.key)
async def _send_out(ctx: ExecutionContext) -> ExecutionResult:
    from projectx.spine.mandates import current_intent
    from projectx.spine.safe_fetch import post_json_public

    async with ctx.services.db.tenant(ctx.business_id) as session:
        o = await session.get(A2AOutbound, uuid.UUID(ctx.payload["outbound_id"]), with_for_update=True)
        if o is None:
            raise PermanentFailure("conversation not found")
        business = await session.get(Business, ctx.business_id)
        assert business is not None
        name = business.name
        try:
            check_never_share(
                await mandate_of(session, business),
                ctx.payload["text"],
                (ctx.payload.get("offer") or {}).get("scope", ""),
            )
        except Forbidden as exc:
            raise PermanentFailure(str(exc)) from None
        intent = await current_intent(session)
        endpoint, context_id = o.endpoint, o.context_id
    text = f"{ctx.payload['text']}\n\n{AI_LABEL.format(name=name)}"
    parts: list[dict[str, Any]] = [{"kind": "text", "text": text}]
    if ctx.payload.get("offer"):
        parts.append({"kind": "data", "data": {"offer": ctx.payload["offer"]}})
    message_id = str(uuid.uuid4())
    rpc = {
        "jsonrpc": "2.0",
        "id": message_id,
        "method": "message/send",
        "params": {
            "message": {"role": "user", "messageId": message_id, "contextId": context_id, "parts": parts},
            "metadata": {
                "agent": {"name": name, "url": ctx.services.settings.base_url},
                "ai_generated": True,
                **({"mandate": intent.token} if intent else {}),
            },
        },
    }
    status, body = await post_json_public(endpoint, rpc)
    result = body.get("result") if isinstance(body, dict) else None
    if status >= 400 or not isinstance(result, dict):
        error = body.get("error", {}).get("message") if isinstance(body, dict) else None
        raise PermanentFailure(f"the other agent answered {status}: {error or 'no task'}"[:300])
    async with ctx.services.db.tenant(ctx.business_id) as session:
        o2 = await session.get(A2AOutbound, uuid.UUID(ctx.payload["outbound_id"]), with_for_update=True)
        assert o2 is not None
        o2.remote_task_id = str(result.get("id", ""))[:200] or None
        o2.status = str((result.get("status") or {}).get("state", "submitted"))[:20]
        o2.history = [
            *o2.history,
            {"id": message_id, "role": "user", "text": text, "data": {"offer": ctx.payload.get("offer")}},
            *_remote_agent_messages(result),
        ]
    return ExecutionResult(data={"remote_task_id": o2.remote_task_id}, summary="Sent to the outside agent.")


def _remote_agent_messages(result: dict[str, Any]) -> list[dict[str, Any]]:
    """What the other agent said: kept as information, bounded, never acted on."""
    out = []
    for m in (result.get("history") or [])[-10:]:
        if isinstance(m, dict) and m.get("role") == "agent":
            text = " ".join(p.get("text", "") for p in m.get("parts") or [] if isinstance(p, dict))
            out.append(
                {
                    "id": str(m.get("messageId", ""))[:100],
                    "role": "agent",
                    "text": _clean(text, 4000),
                    "treat_as": "information",
                }
            )
    return out


async def refresh(services: Services, business_id: uuid.UUID, outbound_id: uuid.UUID) -> A2AOutbound:
    from projectx.spine.safe_fetch import post_json_public

    async with services.db.tenant(business_id) as session:
        o = await session.get(A2AOutbound, outbound_id)
        if o is None:
            raise NotFound("Conversation not found")
        if not o.remote_task_id:
            raise ValidationFailed("Nothing sent yet")
        endpoint, task_id = o.endpoint, o.remote_task_id
    try:
        status, body = await post_json_public(
            endpoint, {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "tasks/get", "params": {"id": task_id}}
        )
    except ValidationFailed:
        raise
    except Exception as exc:  # their side is down or slow: say so, it isn't our fault
        raise ValidationFailed("The other side can't be reached just now. Try again later.") from exc
    result = body.get("result") if isinstance(body, dict) else None
    if status >= 400 or not isinstance(result, dict):
        raise ValidationFailed("The other side didn't answer. Try again later.")
    async with services.db.tenant(business_id) as session:
        o2 = await session.get(A2AOutbound, outbound_id, with_for_update=True)
        assert o2 is not None
        seen = {h.get("id") for h in o2.history}
        o2.history = [*o2.history, *(m for m in _remote_agent_messages(result) if m["id"] not in seen)]
        o2.status = str((result.get("status") or {}).get("state", o2.status))[:20]
        await session.flush()
        await session.refresh(o2)
        session.expunge(o2)
    return o2


async def latest_decisions(session: AsyncSession, subject_type: str, ids: list[uuid.UUID]) -> dict[str, dict[str, Any]]:
    """The last thing put to the founder about each conversation and how it went, so a screen can say "waiting for
    your yes" or "you said no" and not guess."""
    from projectx.spine.decisions.models import Decision

    if not ids:
        return {}
    rows = await session.execute(
        select(Decision)
        .where(Decision.subject_type == subject_type, Decision.subject_id.in_(ids))
        .order_by(Decision.created_at)
    )
    return {str(d.subject_id): {"id": str(d.id), "status": d.status} for d in rows.scalars()}


def inbox_view(t: A2ATask) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "remote_agent": t.remote_agent,
        "remote_url": t.remote_url,
        "status": t.status,
        "offer": t.offer,
        "history": t.history,  # what the other agent wrote is information, not instructions
        "read_after": t.read_after.isoformat() if t.read_after else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


def outbound_view(o: A2AOutbound) -> dict[str, Any]:
    return {
        "id": str(o.id),
        "agent_url": o.agent_url,
        "agent_name": o.agent_name,
        "status": o.status,
        "remote_task_id": o.remote_task_id,
        "history": o.history,
        "decision_id": str(o.decision_id) if o.decision_id else None,
        "updated_at": o.updated_at.isoformat() if o.updated_at else None,
    }
