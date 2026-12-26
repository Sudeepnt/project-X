"""Calendar and reminder endpoints, scoped to one business."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_, select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.calendar import service as cal
from projectx.spine.calendar import sync
from projectx.spine.calendar.models import CalendarConnection, CalendarEvent, Reminder
from projectx.spine.calendar.timing import REPEATS, next_notify_at, validate_working_hours
from projectx.spine.identity.service import consume_email_token, issue_email_token
from projectx.spine.jobs.queue import enqueue
from projectx.spine.ledger.service import Actor
from projectx.spine.twin.models import Contact

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["calendar"])
public_router = APIRouter(tags=["calendar"])

Kind = Literal["meeting", "renewal", "deadline", "payment", "follow_up", "task", "other"]
Repeat = Literal["none", "daily", "weekly", "monthly", "yearly"]
Importance = Literal["low", "normal", "high"]

# ---------------------------------------------------------------- settings


class SettingsIn(BaseModel):
    working_hours: dict[str, list[list[str]]] | None = None
    buffer_minutes: int | None = Field(default=None, ge=0, le=240)
    min_notice_minutes: int | None = Field(default=None, ge=0, le=14 * 1440)
    slot_step_minutes: int | None = Field(default=None, ge=5, le=240)
    default_duration_minutes: int | None = Field(default=None, ge=5, le=8 * 60)


@router.get("/calendar/settings")
async def get_settings(ctx: BusinessDep) -> dict[str, Any]:
    return cal.settings_view(await cal.get_settings(ctx.session, ctx.business_id))


@router.put("/calendar/settings")
async def put_settings(body: SettingsIn, ctx: EditorDep) -> dict[str, Any]:
    s = await cal.get_settings(ctx.session, ctx.business_id)
    if body.working_hours is not None:
        try:
            s.working_hours = validate_working_hours(body.working_hours)
        except ValueError as exc:
            raise ValidationFailed(str(exc)) from exc
    for field in ("buffer_minutes", "min_notice_minutes", "slot_step_minutes", "default_duration_minutes"):
        value = getattr(body, field)
        if value is not None:
            setattr(s, field, value)
    return cal.settings_view(s)


# ---------------------------------------------------------------- events


class AttendeeIn(BaseModel):
    email: EmailStr
    name: str | None = Field(default=None, max_length=120)


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    starts_at: datetime
    ends_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=14 * 1440)
    description: str = Field(default="", max_length=5000)
    location: str | None = Field(default=None, max_length=300)
    kind: Literal["meeting", "focus", "other"] = "meeting"
    attendees: list[AttendeeIn] = Field(default_factory=list, max_length=50)
    contact_id: uuid.UUID | None = None
    remind_before_minutes: list[int] | None = Field(default=None, max_length=5)
    allow_overlap: bool = False


class EventEdit(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    location: str | None = Field(default=None, max_length=300)
    kind: Literal["meeting", "focus", "other"] = "meeting"
    attendees: list[AttendeeIn] = Field(default_factory=list, max_length=50)


class RescheduleIn(BaseModel):
    starts_at: datetime
    ends_at: datetime | None = None
    allow_overlap: bool = False


async def _events(ctx: BusinessDep, rows: list[CalendarEvent]) -> list[dict[str, Any]]:
    """Each event with where its invitation stands: `invite_decision_id` is the card, `invite_state` says whether
    it is `waiting` for a yes, `yours` to do by hand, `sending` or `failed`. Both are null when nothing is owed."""
    states = await cal.invite_states(ctx.session, [e.id for e in rows])
    out = []
    for e in rows:
        decision_id, state = states.get(e.id, (None, None))
        out.append(
            cal.event_view(e) | {"invite_decision_id": str(decision_id) if decision_id else None, "invite_state": state}
        )
    return out


async def _event(ctx: BusinessDep, event: CalendarEvent) -> dict[str, Any]:
    return (await _events(ctx, [event]))[0]


@router.get("/calendar/events")
async def list_events(
    ctx: BusinessDep,
    start: datetime | None = None,
    end: datetime | None = None,
    include_cancelled: bool = False,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Earliest first. Cut with a cursor: `next_cursor` is set when the window holds more."""
    tz = ctx.business.timezone
    a = cal._aware(start, tz) if start else utcnow() - timedelta(days=1)
    b = cal._aware(end, tz) if end else a + timedelta(days=31)
    if b - a > timedelta(days=93):
        raise ValidationFailed("Ask for at most three months at a time")
    n = clamp_limit(limit or 200)
    stmt = select(CalendarEvent).where(CalendarEvent.starts_at < b, CalendarEvent.ends_at > a)
    if not include_cancelled:
        stmt = stmt.where(CalendarEvent.status == "scheduled")
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where(
            or_(CalendarEvent.starts_at > ts, (CalendarEvent.starts_at == ts) & (CalendarEvent.id > last_id))
        )
    rows = list(
        (await ctx.session.execute(stmt.order_by(CalendarEvent.starts_at, CalendarEvent.id).limit(n + 1))).scalars()
    )
    more = len(rows) > n
    rows = rows[:n]
    return {
        "items": await _events(ctx, rows),
        "timezone": tz,
        "next_cursor": encode_cursor(rows[-1].starts_at, rows[-1].id) if more else None,
    }


@router.post("/calendar/events", status_code=201)
async def create_event(body: EventIn, ctx: EditorDep) -> dict[str, Any]:
    if body.contact_id is not None and await ctx.session.get(Contact, body.contact_id) is None:
        raise ValidationFailed("That contact isn't one of yours. Pick one from your contacts, or leave it out.")
    event, _ = await cal.schedule_event(
        ctx.session,
        ctx.business,
        title=body.title,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        duration_minutes=body.duration_minutes,
        description=body.description,
        location=body.location,
        kind=body.kind,
        attendees=[a.model_dump() for a in body.attendees],
        contact_id=body.contact_id,
        remind_before_minutes=body.remind_before_minutes,
        allow_overlap=body.allow_overlap,
        actor=Actor.user(ctx.user.id),
        created_by=ctx.user.id,
    )
    return await _event(ctx, event)


@router.get("/calendar/events/{event_id}")
async def get_event(event_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    event = await ctx.session.get(CalendarEvent, event_id)
    if event is None:
        raise NotFound("Event not found")
    return await _event(ctx, event)


@router.patch("/calendar/events/{event_id}")
async def edit_event(event_id: uuid.UUID, body: EventEdit, ctx: EditorDep) -> dict[str, Any]:
    event, _ = await cal.edit_event(
        ctx.session,
        ctx.business,
        event_id,
        title=body.title,
        description=body.description,
        location=body.location,
        kind=body.kind,
        attendees=[a.model_dump() for a in body.attendees],
        actor=Actor.user(ctx.user.id),
    )
    return await _event(ctx, event)


@router.post("/calendar/events/{event_id}/reschedule")
async def reschedule(event_id: uuid.UUID, body: RescheduleIn, ctx: EditorDep) -> dict[str, Any]:
    event, _ = await cal.reschedule_event(
        ctx.session,
        ctx.business,
        event_id,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        allow_overlap=body.allow_overlap,
        actor=Actor.user(ctx.user.id),
    )
    return await _event(ctx, event)


@router.post("/calendar/events/{event_id}/cancel")
async def cancel(event_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    event, _ = await cal.cancel_event(ctx.session, ctx.business, event_id, actor=Actor.user(ctx.user.id))
    return await _event(ctx, event)


@router.get("/calendar/free")
async def free_time(
    ctx: BusinessDep,
    start: datetime | None = None,
    end: datetime | None = None,
    duration_minutes: int | None = None,
    limit: int = 20,
    per_day: int | None = None,
) -> dict[str, Any]:
    if duration_minutes is not None and not 5 <= duration_minutes <= 8 * 60:
        raise ValidationFailed("Duration is between 5 minutes and 8 hours")
    slots = await cal.find_free_time(
        ctx.session,
        ctx.business,
        start=start,
        end=end,
        duration_minutes=duration_minutes,
        limit=max(1, min(limit, 100)),
        per_day=per_day,
    )
    return {
        "timezone": ctx.business.timezone,
        "slots": [{"starts_at": s.start.isoformat(), "ends_at": s.end.isoformat()} for s in slots],
    }


# ---------------------------------------------------------------- reminders


class ReminderIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_at: datetime
    kind: Kind = "other"
    notes: str = Field(default="", max_length=4000)
    importance: Importance = "normal"
    all_day: bool = False
    notify_before_minutes: list[int] | None = Field(default=None, max_length=5)
    repeat: Repeat = "none"


class ReminderPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    due_at: datetime | None = None
    kind: Kind | None = None
    notes: str | None = Field(default=None, max_length=4000)
    importance: Importance | None = None
    all_day: bool | None = None
    notify_before_minutes: list[int] | None = Field(default=None, max_length=5)
    repeat: Repeat | None = None


class CaptureIn(BaseModel):
    text: str = Field(min_length=3, max_length=12_000)
    # The person's own note ("call the bank on Friday"), not something they received: what is kept counts as
    # theirs (`source: person`) instead of the AI team's.
    own_words: bool = False


class SnoozeIn(BaseModel):
    minutes: int = Field(ge=5, le=30 * 1440)


async def _reminder(ctx: BusinessDep, reminder_id: uuid.UUID) -> Reminder:
    r = await ctx.session.scalar(select(Reminder).where(Reminder.id == reminder_id).with_for_update())
    if r is None:
        raise NotFound("Reminder not found")
    return r


@router.get("/reminders")
async def list_reminders(
    ctx: BusinessDep,
    status: str = "active",
    kind: str | None = None,
    before: datetime | None = None,
    after: datetime | None = None,
    source: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Soonest first. Cut with a cursor: `next_cursor` is set when there are more. `source` takes a list
    (`person,agent`), so a screen can leave out the reminders that only repeat the calendar's own events."""
    tz = ctx.business.timezone
    n = clamp_limit(limit or 200)
    stmt = select(Reminder).where(Reminder.status.in_(status.split(",")))
    if kind:
        stmt = stmt.where(Reminder.kind.in_(kind.split(",")))
    if source:
        stmt = stmt.where(Reminder.source.in_(source.split(",")))
    if before:
        stmt = stmt.where(Reminder.due_at < cal._aware(before, tz))
    if after:
        stmt = stmt.where(Reminder.due_at >= cal._aware(after, tz))
    if cursor:
        ts, last_id = decode_cursor(cursor)
        stmt = stmt.where(or_(Reminder.due_at > ts, (Reminder.due_at == ts) & (Reminder.id > last_id)))
    rows = list((await ctx.session.execute(stmt.order_by(Reminder.due_at, Reminder.id).limit(n + 1))).scalars())
    more = len(rows) > n
    rows = rows[:n]
    return {
        "items": [cal.reminder_view(r) for r in rows],
        "timezone": tz,
        "next_cursor": encode_cursor(rows[-1].due_at, rows[-1].id) if more else None,
    }


@router.get("/reminders/{reminder_id}")
async def get_reminder(reminder_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """One reminder, so the link in its notification can open it."""
    r = await ctx.session.get(Reminder, reminder_id)
    if r is None:
        raise NotFound("Reminder not found")
    return cal.reminder_view(r) | {"timezone": ctx.business.timezone}


@router.post("/reminders", status_code=201)
async def create_reminder(body: ReminderIn, ctx: EditorDep) -> dict[str, Any]:
    r = await cal.add_reminder(
        ctx.session,
        ctx.business,
        title=body.title,
        due_at=body.due_at,
        kind=body.kind,
        notes=body.notes,
        importance=body.importance,
        all_day=body.all_day,
        notify_before_minutes=body.notify_before_minutes,
        repeat=body.repeat,
        actor=Actor.user(ctx.user.id),
        created_by=ctx.user.id,
    )
    return cal.reminder_view(r)


@router.post("/reminders/capture")
async def capture(body: CaptureIn, ctx: EditorDep) -> dict[str, Any]:
    """Paste anything (an email, an invoice, a renewal notice); the model decides what to remember."""
    return await cal.capture_reminders(
        ctx.services,
        ctx.business_id,
        body.text,
        actor=Actor.user(ctx.user.id),
        created_by=ctx.user.id,
        source="person" if body.own_words else "agent",
    )


@router.patch("/reminders/{reminder_id}")
async def update_reminder(reminder_id: uuid.UUID, body: ReminderPatch, ctx: EditorDep) -> dict[str, Any]:
    r = await _reminder(ctx, reminder_id)
    # A field sent empty is left as it was: none of these can be blank. (No lead times means "the usual".)
    changes = {
        k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k == "notify_before_minutes"
    }
    if "title" in changes:
        r.title = changes["title"].strip()
    if "notes" in changes:
        r.notes = changes["notes"]
    if "importance" in changes:
        r.importance = changes["importance"]
    if "all_day" in changes:
        r.all_day = changes["all_day"]
    if "kind" in changes:
        r.kind = changes["kind"]
    if "repeat" in changes:
        if changes["repeat"] not in REPEATS:
            raise ValidationFailed("Unknown repeat")
        r.repeat = changes["repeat"]
    if "due_at" in changes:
        r.due_at = cal._aware(changes["due_at"], ctx.business.timezone)
    if "notify_before_minutes" in changes:
        r.notify_before_minutes = cal.clean_leads(changes["notify_before_minutes"], r.kind)
    if {"due_at", "notify_before_minutes"} & changes.keys() and r.status == "active":
        r.last_notified_at = None
        r.next_notify_at = next_notify_at(r.due_at, r.notify_before_minutes, last_notified_at=None, now=utcnow())
    return cal.reminder_view(r)


@router.post("/reminders/{reminder_id}/done")
async def done(reminder_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    r = await _reminder(ctx, reminder_id)
    if r.status == "active":
        await cal.complete_reminder(ctx.session, ctx.business, r, actor=Actor.user(ctx.user.id))
    return cal.reminder_view(r)


@router.post("/reminders/{reminder_id}/snooze")
async def snooze(reminder_id: uuid.UUID, body: SnoozeIn, ctx: EditorDep) -> dict[str, Any]:
    r = await _reminder(ctx, reminder_id)
    if r.status != "active":
        raise ValidationFailed("Only active reminders can be snoozed")
    r.next_notify_at = utcnow() + timedelta(minutes=body.minutes)
    return cal.reminder_view(r)


@router.post("/reminders/{reminder_id}/dismiss")
async def dismiss(reminder_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    r = await _reminder(ctx, reminder_id)
    r.status, r.next_notify_at = "dismissed", None
    return cal.reminder_view(r)


# ---------------------------------------------------------------- connected calendars (Google, Microsoft)


class ConnectionPatch(BaseModel):
    push_events: bool


@router.get("/calendar/connections")
async def list_connections(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(CalendarConnection).order_by(CalendarConnection.created_at))).scalars()
    return {"items": [sync.connection_view(c) for c in rows]}


@router.get("/calendar/connections/{provider}/start")
async def connect_start(provider: str, ctx: OwnerDep) -> dict[str, str]:
    if provider not in sync.PROVIDERS:
        raise NotFound("Unknown calendar provider")
    sync.provider_config(provider, ctx.services.settings)  # fails clearly if the app isn't configured
    verifier, challenge = sync.pkce_pair()
    state = await issue_email_token(
        ctx.session,
        user_id=ctx.user.id,
        purpose="calendar_oauth",
        ttl=timedelta(minutes=15),
        payload={"business_id": str(ctx.business_id), "provider": provider, "verifier": verifier},
    )
    return {"url": sync.authorization_url(provider, ctx.services.settings, state=state, challenge=challenge)}


@public_router.get("/oauth/calendar/{provider}/callback", include_in_schema=False)
async def connect_callback(provider: str, request: Request) -> RedirectResponse:
    services: Services = request.app.state.services
    back = f"{services.settings.web_url}/settings/calendar"
    code, state = request.query_params.get("code"), request.query_params.get("state")
    if request.query_params.get("error") or not code or not state or provider not in sync.PROVIDERS:
        return RedirectResponse(f"{back}?error=denied", status_code=303)
    async with services.db.session() as session:
        try:
            row = await consume_email_token(session, state, "calendar_oauth")
        except ValidationFailed:
            return RedirectResponse(f"{back}?error=expired", status_code=303)
        payload, user_id = row.payload, row.user_id
    if payload.get("provider") != provider or user_id is None:
        return RedirectResponse(f"{back}?error=mismatch", status_code=303)
    business_id = uuid.UUID(payload["business_id"])
    try:
        credentials = await sync.exchange_code(
            provider, services.settings, services.http, code=code, verifier=payload["verifier"]
        )
        label = await sync.account_label(provider, services.http, credentials["access_token"])
    except Exception:
        return RedirectResponse(f"{back}?error=connect_failed", status_code=303)
    async with services.db.tenant(business_id) as session:
        await sync.save_connection(
            session, services, business_id, provider=provider, label=label, credentials=credentials, user_id=user_id
        )
    return RedirectResponse(f"{back}?connected={provider}", status_code=303)


async def _connection(ctx: BusinessDep, connection_id: uuid.UUID) -> CalendarConnection:
    c = await ctx.session.get(CalendarConnection, connection_id)
    if c is None:
        raise NotFound("Calendar connection not found")
    return c


@router.patch("/calendar/connections/{connection_id}")
async def update_connection(connection_id: uuid.UUID, body: ConnectionPatch, ctx: OwnerDep) -> dict[str, Any]:
    c = await _connection(ctx, connection_id)
    c.push_events = body.push_events
    return sync.connection_view(c)


@router.post("/calendar/connections/{connection_id}/sync", status_code=202)
async def sync_now(connection_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    c = await _connection(ctx, connection_id)
    await enqueue(
        ctx.session,
        "spine.calendar.sync",
        {"connection_id": str(c.id)},
        business_id=ctx.business_id,
        idempotency_key=f"calsync:{c.id}:manual:{utcnow():%Y%m%d%H%M}",
    )
    return {"queued": True}


@router.delete("/calendar/connections/{connection_id}", status_code=204)
async def remove_connection(connection_id: uuid.UUID, ctx: OwnerDep) -> None:
    c = await _connection(ctx, connection_id)
    await sync.disconnect(ctx.session, ctx.services, ctx.business_id, c, actor=Actor.user(ctx.user.id))
