"""Our own small models (blueprint §8 stage B, §14 stage 4).

"What we build is small specialised models, made by teaching open models our own work. The part that is truly
ours is the data: every approved action, correction and outcome on the platform."

1. Examples. A model call becomes a training example when the work it fed was approved without edits and done, or,
   when a person changed it, with their correction in its place: the call and the decision share a task id. Only
   businesses that said yes to shared learning contribute; names, emails, phone numbers, links and long numbers are
   stripped first.
2. Readiness. A task type is ready when it has a few thousand approved examples (`PX_OWN_MODEL_MIN_EXAMPLES`).
3. A training set. Staff build one: chat-format JSONL in the blob store, with a fixed holdout share kept back.
   Training happens on a rented GPU outside this code; staff register the result (provider and model name).
4. The check. The candidate answers the holdout prompts; each answer is compared with the approved one. It goes
   live only when its pass rate clears `PX_OWN_MODEL_PASS_RATE`.
5. Live. The gateway puts a live own model in front of the rented rungs for that task type. The task's verifier
   still checks every answer and a failed check climbs to the next rung, as before. Hard jobs and businesses that
   bring their own models are untouched.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta
from typing import Any

import orjson
import structlog
from sqlalchemy import Float, Integer, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.services import Services
from projectx.spine.jobs.registry import JobContext, job

log = structlog.get_logger()
HOLDOUT_SHARE = 10  # percent of examples kept back for the check
MAX_EXAMPLES = 50_000
STATUSES = ("candidate", "evaluated", "live", "retired")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_URL = re.compile(r"https?://\S+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_NUMBER = re.compile(r"\b\d{6,}\b")


class TrainingSet(IdMixin, TimestampMixin, Base):
    """A training set built from approved work. Platform-wide; holds only stripped examples, in the blob store."""

    __tablename__ = "own_model_training_sets"

    task: Mapped[str] = mapped_column(String(100), index=True)
    train_key: Mapped[str] = mapped_column(String(300))
    holdout_key: Mapped[str] = mapped_column(String(300))
    train_count: Mapped[int] = mapped_column(Integer)
    holdout_count: Mapped[int] = mapped_column(Integer)
    businesses: Mapped[int] = mapped_column(Integer)
    built_by: Mapped[uuid.UUID]


class TaskModel(IdMixin, TimestampMixin, Base):
    """One of our own models for one task type."""

    __tablename__ = "own_task_models"

    task: Mapped[str] = mapped_column(String(100), index=True)
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(200))
    training_set_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(12), default="candidate")
    pass_rate: Mapped[float | None] = mapped_column(Float)
    checked: Mapped[int | None] = mapped_column(Integer)
    registered_by: Mapped[uuid.UUID]
    promoted_by: Mapped[uuid.UUID | None]
    promoted_at: Mapped[datetime | None]


def strip(text: str, names: tuple[str, ...] = ()) -> str:
    """Patterns stay; identities go."""
    for name in names:
        if name and len(name) > 2:
            text = re.sub(re.escape(name), "[business]", text, flags=re.IGNORECASE)
    text = _EMAIL.sub("[email]", text)
    text = _URL.sub("[link]", text)
    text = _PHONE.sub("[phone]", text)
    return _NUMBER.sub("[number]", text)


def consents(settings: dict[str, Any] | None) -> bool:
    return bool(((settings or {}).get("learning") or {}).get("share_for_training"))


async def _business_examples(
    session: AsyncSession, task: str | None, since: datetime, limit: int
) -> list[tuple[str, dict[str, Any], str]]:
    """(task, prompt, approved answer) for calls whose work was approved without edits and done."""
    from projectx.spine.decisions.models import Decision
    from projectx.spine.gateway.models import ModelCall

    q = (
        select(ModelCall.task, ModelCall.prompt, ModelCall.response)
        .join(Decision, Decision.correlation_id == ModelCall.correlation_id)
        .where(
            ModelCall.status == "ok",
            ModelCall.cached.is_(False),
            ModelCall.prompt.is_not(None),
            ModelCall.response.is_not(None),
            ModelCall.created_at >= since,
            Decision.status.in_(("executed", "done")),
            Decision.edited.is_(False),
        )
        .limit(limit)
    )
    if task is not None:
        q = q.where(ModelCall.task == task)
    out = []
    for t, prompt, response in (await session.execute(q)).all():
        text = (response or {}).get("text")
        if prompt and isinstance(text, str) and text.strip():
            out.append((str(t), prompt, text))
    return out + await _corrected_examples(session, task, since, limit - len(out))


async def _corrected_examples(
    session: AsyncSession, task: str | None, since: datetime, limit: int
) -> list[tuple[str, dict[str, Any], str]]:
    """The same for work a person corrected: the answer as it should have been, never the one that was wrong."""
    from projectx.spine.activation.models import PackCase
    from projectx.spine.gateway.models import ModelCall

    if limit <= 0:
        return []
    q = (
        select(ModelCall.task, ModelCall.prompt, ModelCall.response, PackCase.before, PackCase.after)
        .join(PackCase, PackCase.correlation_id == ModelCall.correlation_id)
        .where(
            ModelCall.status == "ok",
            ModelCall.cached.is_(False),
            ModelCall.prompt.is_not(None),
            ModelCall.response.is_not(None),
            ModelCall.created_at >= since,
            PackCase.source.in_(("edited", "shadow")),
            PackCase.retired.is_(False),
        )
        .limit(limit)
    )
    if task is not None:
        q = q.where(ModelCall.task == task)
    out = []
    for t, prompt, response, before, after in (await session.execute(q)).all():
        text = (response or {}).get("text")
        if not prompt or not isinstance(text, str):
            continue
        fixed = text
        for key, right in after.items():
            wrong = before.get(key)
            if isinstance(wrong, str) and isinstance(right, str) and len(wrong) >= 12:
                # the answer is usually JSON, where the text sits escaped
                fixed = fixed.replace(json.dumps(wrong)[1:-1], json.dumps(right)[1:-1]).replace(wrong, right)
        if fixed != text:
            out.append((str(t), prompt, fixed))
    return out


async def _consenting(services: Services) -> list[tuple[uuid.UUID, str]]:
    from projectx.spine.tenancy.models import Business

    async with services.db.session() as session:
        rows = (
            await session.execute(
                select(Business.id, Business.name, Business.settings).where(
                    Business.status == "active", Business.practice_mode.is_(False)
                )
            )
        ).all()
    return [(bid, name) for bid, name, settings in rows if consents(settings)]


async def readiness(services: Services, now: datetime, days: int = 180) -> list[dict[str, Any]]:
    """Approved examples per task type, across businesses that agreed to shared learning."""
    counts: dict[str, int] = {}
    contributors: dict[str, int] = {}
    for bid, _name in await _consenting(services):
        async with services.db.tenant(bid) as session:
            seen: set[str] = set()
            for task, _p, _a in await _business_examples(session, None, now - timedelta(days=days), MAX_EXAMPLES):
                counts[task] = counts.get(task, 0) + 1
                seen.add(task)
        for task in seen:
            contributors[task] = contributors.get(task, 0) + 1
    need = services.settings.own_model_min_examples
    live = await live_tasks(services)
    return sorted(
        (
            {
                "task": task,
                "approved_examples": n,
                "businesses": contributors[task],
                "ready": n >= need,
                "needed": need,
                "live_model": live.get(task),
            }
            for task, n in counts.items()
        ),
        key=lambda r: -int(r["approved_examples"]),
    )


def _row(prompt: dict[str, Any], answer: str, names: tuple[str, ...]) -> dict[str, Any]:
    messages = [{"role": "system", "content": strip(str(prompt.get("system", "")), names)}]
    for role, content in prompt.get("messages", []):
        messages.append({"role": "assistant" if role == "assistant" else "user", "content": strip(content, names)})
    messages.append({"role": "assistant", "content": strip(answer, names)})
    return {"messages": messages}


def _holdout(row: dict[str, Any]) -> bool:
    digest = hashlib.sha256(orjson.dumps(row, option=orjson.OPT_SORT_KEYS)).digest()
    return digest[0] * 100 // 256 < HOLDOUT_SHARE


async def build_set(services: Services, task: str, user_id: uuid.UUID, now: datetime) -> TrainingSet:
    train: list[bytes] = []
    hold: list[bytes] = []
    used = 0
    for bid, name in await _consenting(services):
        async with services.db.tenant(bid) as session:
            examples = await _business_examples(session, task, now - timedelta(days=365), MAX_EXAMPLES)
        if examples:
            used += 1
        for _t, prompt, answer in examples:
            row = _row(prompt, answer, (name,))
            (hold if _holdout(row) else train).append(orjson.dumps(row))
    if not train or not hold:
        raise ValidationFailed("Not enough approved examples for this task type yet")
    set_id = uuid.uuid4()
    train_key = f"own-models/{task}/{set_id}/train.jsonl"
    hold_key = f"own-models/{task}/{set_id}/holdout.jsonl"
    await services.blobs.put(train_key, b"\n".join(train), "application/jsonl")
    await services.blobs.put(hold_key, b"\n".join(hold), "application/jsonl")
    ts = TrainingSet(
        id=set_id,
        task=task,
        train_key=train_key,
        holdout_key=hold_key,
        train_count=len(train),
        holdout_count=len(hold),
        businesses=used,
        built_by=user_id,
    )
    async with services.db.session() as session:
        session.add(ts)
    return ts


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def agrees(candidate: str, approved: str) -> bool:
    """Structured answers must match exactly; free text must share most of its words."""
    try:
        return bool(json.loads(candidate) == json.loads(approved))
    except (ValueError, TypeError):
        pass
    a, b = _words(candidate), _words(approved)
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= 0.6


async def evaluate(services: Services, model_id: uuid.UUID) -> TaskModel:
    """Ask the candidate every holdout prompt and compare with the approved answer."""
    from projectx.spine.gateway.contracts import ChatMessage, ModelRequest

    async with services.db.session() as session:
        tm = await session.get(TaskModel, model_id)
        if tm is None:
            raise NotFound("Model not found")
        ts = await session.get(TrainingSet, tm.training_set_id)
        assert ts is not None
        provider_name, model, task = tm.provider, tm.model, tm.task
    raw, _type = await services.blobs.get(ts.holdout_key)
    provider = services.gateway.provider(provider_name)
    passed = checked = 0
    for line in raw.splitlines():
        if not line.strip():
            continue
        row = orjson.loads(line)
        messages = row["messages"]
        approved = messages[-1]["content"]
        req = ModelRequest(
            task=task,
            system=messages[0]["content"],
            messages=[ChatMessage(m["role"], m["content"]) for m in messages[1:-1]],
            cache=False,
        )
        checked += 1
        try:
            resp = await provider.complete(model=model, req=req)
        except Exception as exc:  # a failed answer counts as a miss
            log.warning("own_models.evaluate.call_failed", model=model, error=str(exc)[:200])
            continue
        passed += agrees(resp.text, approved)
    async with services.db.session() as session:
        tm2 = await session.get(TaskModel, model_id, with_for_update=True)
        assert tm2 is not None
        tm2.pass_rate = round(passed / checked, 3) if checked else 0.0
        tm2.checked = checked
        tm2.status = "evaluated"
        await session.flush()
        session.expunge(tm2)
    return tm2


async def promote(services: Services, model_id: uuid.UUID, user_id: uuid.UUID) -> TaskModel:
    from projectx.kernel.time import utcnow

    async with services.db.session() as session:
        tm = await session.get(TaskModel, model_id, with_for_update=True)
        if tm is None:
            raise NotFound("Model not found")
        if tm.status != "evaluated" or tm.pass_rate is None:
            raise Conflict("Check the model against the holdout first")
        if tm.pass_rate < services.settings.own_model_pass_rate:
            raise Conflict(
                f"It agreed with approved work {tm.pass_rate:.0%} of the time; "
                f"{services.settings.own_model_pass_rate:.0%} is needed"
            )
        for other in (
            await session.execute(select(TaskModel).where(TaskModel.task == tm.task, TaskModel.status == "live"))
        ).scalars():
            other.status = "retired"
        tm.status, tm.promoted_by, tm.promoted_at = "live", user_id, utcnow()
        await session.flush()
        session.expunge(tm)
    services.gateway.forget_own_models()
    return tm


async def retire(services: Services, model_id: uuid.UUID) -> None:
    async with services.db.session() as session:
        tm = await session.get(TaskModel, model_id, with_for_update=True)
        if tm is None:
            raise NotFound("Model not found")
        tm.status = "retired"
    services.gateway.forget_own_models()


async def live_tasks(services: Services) -> dict[str, str]:
    async with services.db.session() as session:
        rows = (await session.execute(select(TaskModel.task, TaskModel.model).where(TaskModel.status == "live"))).all()
    return {str(t): str(m) for t, m in rows}


async def live_map(session: AsyncSession) -> dict[str, tuple[str, str]]:
    rows = (
        await session.execute(
            select(TaskModel.task, TaskModel.provider, TaskModel.model).where(TaskModel.status == "live")
        )
    ).all()
    return {t: (p, m) for t, p, m in rows}


async def served_share(session: AsyncSession, since: datetime) -> dict[str, Any]:
    """For one business: how much of its model work our own models answered (the cost view per business)."""
    from projectx.spine.gateway.models import ModelCall

    total = await session.scalar(
        select(func.count()).select_from(ModelCall).where(ModelCall.created_at >= since, ModelCall.status == "ok")
    )
    own = await session.scalar(
        select(func.count())
        .select_from(ModelCall)
        .where(ModelCall.created_at >= since, ModelCall.status == "ok", ModelCall.rung == "own")
    )
    return {"answers": int(total or 0), "by_our_models": int(own or 0)}


@job("spine.own_models.evaluate", max_attempts=2, timeout_s=3600, priority=80)
async def evaluate_job(ctx: JobContext) -> dict[str, Any] | None:
    tm = await evaluate(ctx.services, uuid.UUID(ctx.payload["model_id"]))
    return {"pass_rate": tm.pass_rate, "checked": tm.checked}


def view(tm: TaskModel) -> dict[str, Any]:
    return {
        "id": str(tm.id),
        "task": tm.task,
        "provider": tm.provider,
        "model": tm.model,
        "training_set_id": str(tm.training_set_id),
        "status": tm.status,
        "pass_rate": tm.pass_rate,
        "checked": tm.checked,
        "promoted_at": tm.promoted_at.isoformat() if tm.promoted_at else None,
    }


def set_view(ts: TrainingSet) -> dict[str, Any]:
    return {
        "id": str(ts.id),
        "task": ts.task,
        "train_count": ts.train_count,
        "holdout_count": ts.holdout_count,
        "businesses": ts.businesses,
        "train_key": ts.train_key,
        "holdout_key": ts.holdout_key,
    }
