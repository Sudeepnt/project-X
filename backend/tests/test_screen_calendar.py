"""What the Calendar screens need: a wrong contact or an empty field answers plainly instead of failing, one
reminder can be read by its id, both lists say the business's time zone and are cut with a cursor, an event says
which card waits for a yes, and a note in plain words ("call the bank on Friday") becomes a reminder without a
model key."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from projectx.kernel.time import utcnow
from projectx.spine.calendar.service import written_day, written_time

NOBODY = "00000000-0000-0000-0000-000000000009"


def _base(business: dict[str, Any]) -> str:
    return f"/api/v1/b/{business['id']}"


def _local(business: dict[str, Any], days: int, hour: int, minute: int = 0) -> str:
    """A wall-clock time in the business's own zone, some days from now, with no offset."""
    day = (utcnow().astimezone(ZoneInfo(business["timezone"])) + timedelta(days=days)).date()
    return f"{day.isoformat()}T{hour:02d}:{minute:02d}:00"


# ---------------------------------------------------------------- days the way people write them


def test_written_days_are_worked_out_from_today() -> None:
    friday = date(2026, 12, 25)
    assert written_day("call the bank on Friday", friday) == (date(2027, 1, 1), "on Friday")
    assert written_day("ask the roaster this Friday", friday) == (friday, "this Friday")
    assert written_day("Send samples next Tuesday", friday) == (date(2026, 12, 29), "next Tuesday")
    assert written_day("next Saturday", friday) == (date(2027, 1, 2), "next Saturday")  # never tomorrow
    assert written_day("lunch tomorrow", friday) == (date(2026, 12, 26), "tomorrow")
    assert written_day("pay rent in 3 days", friday) == (date(2026, 12, 28), "in 3 days")
    assert written_day("check stock in 2 weeks", friday) == (date(2027, 1, 8), "in 2 weeks")
    assert written_day("review prices next month", date(2027, 1, 31)) == (date(2027, 2, 28), "next month")
    assert written_day("papers by 5 January", friday) == (date(2027, 1, 5), "5 January")  # already past this year
    assert written_day("renew on March 3rd, 2028", friday) == (date(2028, 3, 3), "March 3rd, 2028")
    assert written_day("on Feb 30", friday) is None  # not a real day
    assert written_day("nothing with a day in it", friday) is None
    assert written_time("call at 3pm") == ("15:00", "at 3pm")
    assert written_time("at 12:15 am sharp") == ("00:15", "at 12:15 am")
    assert written_time("meet at 15:30") == ("15:30", "at 15:30")
    assert written_time("order 30 bags") is None and written_time("at 25:00") is None


async def test_a_note_in_plain_words_becomes_a_reminder(founder: Any, business: dict[str, Any]) -> None:
    base, tz = _base(business), ZoneInfo(business["timezone"])
    today = utcnow().astimezone(tz).date()

    res = await founder.post(f"{base}/reminders/capture", json={"text": "call the bank on Friday", "own_words": True})
    assert res.status_code == 200, res.text
    (r,) = res.json()["created"]
    assert r["source"] == "person"  # their own note is theirs, not the AI team's
    due = datetime.fromisoformat(r["due_at"]).astimezone(tz)
    assert r["title"] == "Call the bank" and r["kind"] == "task" and r["all_day"] is True
    assert due.weekday() == 4 and 0 < (due.date() - today).days <= 7 and due.hour == 9

    timed = (await founder.post(f"{base}/reminders/capture", json={"text": "Ring the roaster tomorrow at 3pm"})).json()
    (t,) = timed["created"]
    assert t["source"] == "agent"  # read out of something they pasted
    at = datetime.fromisoformat(t["due_at"]).astimezone(tz)
    assert t["title"] == "Ring the roaster" and t["all_day"] is False
    assert (at.date(), at.hour, at.minute) == (today + timedelta(days=1), 15, 0)

    # Something for today is kept whatever the hour: a whole day is late only once it is over.
    now = (await founder.post(f"{base}/reminders/capture", json={"text": "Count the beans today"})).json()
    assert [x["title"] for x in now["created"]] == ["Count the beans"] and now["skipped"] == []
    assert datetime.fromisoformat(now["created"][0]["due_at"]).astimezone(tz).date() == today

    # No day in it: nothing is saved and nothing fails, so the screen can ask for the day.
    none = await founder.post(f"{base}/reminders/capture", json={"text": "Call the bank"})
    assert none.status_code == 200 and none.json()["created"] == [] and none.json()["skipped"] == []


# ---------------------------------------------------------------- reminders


async def test_one_reminder_reads_by_id_and_an_empty_field_changes_nothing(
    founder: Any, business: dict[str, Any]
) -> None:
    base = _base(business)
    made = await founder.post(
        f"{base}/reminders",
        json={
            "title": "Pay the packaging bill",
            "due_at": _local(business, 6, 17),
            "kind": "payment",
            "notes": "Net 7",
        },
    )
    assert made.status_code == 201, made.text
    rid = made.json()["id"]

    one = await founder.get(f"{base}/reminders/{rid}")
    assert one.status_code == 200, one.text
    assert one.json() == made.json() | {"timezone": business["timezone"]}
    missing = await founder.get(f"{base}/reminders/{NOBODY}")
    assert missing.status_code == 404 and missing.json()["detail"] == "Reminder not found"

    # Each of these used to fail with a server error.
    for field in ("title", "due_at", "notes", "kind", "importance", "all_day", "repeat"):
        res = await founder.patch(f"{base}/reminders/{rid}", json={field: None})
        assert res.status_code == 200, (field, res.text)
        assert res.json() == made.json(), field
    renamed = await founder.patch(f"{base}/reminders/{rid}", json={"title": "Pay Ridgeline Packaging", "notes": None})
    assert renamed.json()["title"] == "Pay Ridgeline Packaging" and renamed.json()["notes"] == "Net 7"
    # No lead times still means "the usual for this kind".
    usual = await founder.patch(f"{base}/reminders/{rid}", json={"notify_before_minutes": None})
    assert usual.json()["notify_before_minutes"] == [4320, 1440]


async def test_the_reminder_list_says_the_time_zone_and_is_cut_with_a_cursor(
    founder: Any, business: dict[str, Any]
) -> None:
    base = _base(business)
    for i in range(5):
        res = await founder.post(
            f"{base}/reminders", json={"title": f"Task {i}", "due_at": _local(business, 3 + i, 10)}
        )
        assert res.status_code == 201, res.text
    booked = await founder.post(
        f"{base}/calendar/events", json={"title": "Stock count", "starts_at": _local(business, 4, 14), "kind": "focus"}
    )
    assert booked.status_code == 201, booked.text

    everything = (await founder.get(f"{base}/reminders")).json()
    assert everything["timezone"] == business["timezone"] and everything["next_cursor"] is None
    assert len(everything["items"]) == 6

    # Without the calendar's own copies of events: only what people and the AI team added.
    own = (await founder.get(f"{base}/reminders", params={"source": "person,agent"})).json()["items"]
    assert [r["title"] for r in own] == [f"Task {i}" for i in range(5)]

    seen: list[str] = []
    cursor: str | None = None
    for _ in range(4):
        params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = (await founder.get(f"{base}/reminders", params=params)).json()
        seen += [r["id"] for r in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == [r["id"] for r in everything["items"]]  # every row once, in the same order

    later = (await founder.get(f"{base}/reminders", params={"after": _local(business, 6, 0)})).json()["items"]
    assert [r["title"] for r in later] == ["Task 3", "Task 4"]
    assert (await founder.get(f"{base}/reminders", params={"cursor": "nonsense"})).status_code == 422


# ---------------------------------------------------------------- events


async def test_an_unknown_contact_is_refused_plainly(founder: Any, business: dict[str, Any]) -> None:
    base = _base(business)
    bad = await founder.post(
        f"{base}/calendar/events",
        json={"title": "Tasting", "starts_at": _local(business, 5, 15), "contact_id": NOBODY},
    )
    assert bad.status_code == 422 and "contact" in bad.json()["detail"], bad.text
    assert (await founder.get(f"{base}/calendar/events")).json()["items"] == []  # nothing half-saved

    contact = await founder.post(
        f"{base}/gtm/contacts", json={"email": f"buyer-{uuid.uuid4().hex[:6]}@example.com", "stage": "lead"}
    )
    assert contact.status_code in (200, 201), contact.text
    good = await founder.post(
        f"{base}/calendar/events",
        json={"title": "Tasting", "starts_at": _local(business, 5, 15), "contact_id": contact.json()["id"]},
    )
    assert good.status_code == 201 and good.json()["contact_id"] == contact.json()["id"], good.text


async def test_an_event_says_which_card_waits_and_the_list_is_cut_with_a_cursor(
    founder: Any, business: dict[str, Any]
) -> None:
    base = _base(business)
    alone = await founder.post(
        f"{base}/calendar/events",
        json={"title": "Roast planning", "starts_at": _local(business, 2, 10), "kind": "focus"},
    )
    invited = await founder.post(
        f"{base}/calendar/events",
        json={
            "title": "Supplier call",
            "starts_at": _local(business, 2, 12),
            "attendees": [{"email": "orders@ridgeline.example", "name": "Ridgeline orders"}],
        },
    )
    third = await founder.post(
        f"{base}/calendar/events", json={"title": "Cupping", "starts_at": _local(business, 3, 9)}
    )
    assert alone.status_code == invited.status_code == third.status_code == 201, invited.text
    card = invited.json()["invite_decision_id"]
    assert card is not None and invited.json()["invite_state"] == "waiting"
    assert alone.json()["invite_decision_id"] is None and alone.json()["invite_state"] is None

    listed = (await founder.get(f"{base}/calendar/events")).json()
    assert listed["timezone"] == business["timezone"] and listed["next_cursor"] is None
    assert [(e["title"], e["invite_decision_id"]) for e in listed["items"]] == [
        ("Roast planning", None),
        ("Supplier call", card),
        ("Cupping", None),
    ]
    one = (await founder.get(f"{base}/calendar/events/{invited.json()['id']}")).json()
    assert (one["invite_decision_id"], one["invite_state"]) == (card, "waiting")

    # Moving it retires the old card; the event then points at the new one.
    moved = await founder.post(
        f"{base}/calendar/events/{invited.json()['id']}/reschedule", json={"starts_at": _local(business, 2, 14)}
    )
    new_card = moved.json()["invite_decision_id"]
    assert moved.status_code == 200 and new_card not in (None, card)
    assert (await founder.get(f"{base}/calendar/events/{invited.json()['id']}")).json()[
        "invite_decision_id"
    ] == new_card

    # Saying no leaves the event standing with nothing waiting.
    reasons = (await founder.get(f"{base}/decisions/reasons")).json()
    code = (reasons["items"] if isinstance(reasons, dict) else reasons)[0]["code"]
    no = await founder.post(f"{base}/decisions/{new_card}/reject", json={"reason_code": code, "note": None})
    assert no.status_code == 200, no.text
    after = (await founder.get(f"{base}/calendar/events/{invited.json()['id']}")).json()
    assert after["status"] == "scheduled" and after["invite_decision_id"] is None and after["invited"] is False

    # A founder who keeps invitations to themselves gets a task instead: the event says it is theirs to do.
    kept = await founder.put(f"{base}/autonomy/spine.calendar.send_invite", json={"level": "draft"})
    assert kept.status_code == 200, kept.text
    again = await founder.post(
        f"{base}/calendar/events/{invited.json()['id']}/reschedule", json={"starts_at": _local(business, 2, 16)}
    )
    assert again.json()["invite_decision_id"] and again.json()["invite_state"] == "yours", again.text
    told = await founder.post(f"{base}/decisions/{again.json()['invite_decision_id']}/approve", json={})
    assert told.status_code == 200 and told.json()["status"] == "done", told.text
    closed = (await founder.get(f"{base}/calendar/events/{invited.json()['id']}")).json()
    assert closed["invite_decision_id"] is None and closed["invite_state"] is None and closed["invited"] is False

    first = (await founder.get(f"{base}/calendar/events", params={"limit": 2})).json()
    assert [e["title"] for e in first["items"]] == ["Roast planning", "Supplier call"] and first["next_cursor"]
    rest = (await founder.get(f"{base}/calendar/events", params={"limit": 2, "cursor": first["next_cursor"]})).json()
    assert [e["title"] for e in rest["items"]] == ["Cupping"] and rest["next_cursor"] is None
