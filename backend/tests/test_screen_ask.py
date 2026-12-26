"""What the Assistant screens need: the brief's own words come back even when an email cannot be sent, a promise
keeps the day it is due when only its words change (and its reminder follows it), long lists are cut with a cursor,
the agenda says each meeting once and in order, and plain days ("on Friday at 3pm") work without a model key."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.assistant.service import _written_range, _written_when
from projectx.spine.calendar.models import Reminder
from projectx.spine.context import proactive
from projectx.spine.context.store import learn_from
from projectx.spine.mailbox.models import MailMessage
from tests.mail_servers import MailServer
from tests.test_mailbox import _work, mail

AWAKE = {"quiet_start": "03:00", "quiet_end": "03:01"}


def _base(business: dict[str, Any]) -> str:
    return f"/api/v1/b/{business['id']}"


def _today(business: dict[str, Any]) -> Any:
    return utcnow().astimezone(ZoneInfo(business["timezone"])).date()


async def _all(services: Services, business: dict[str, Any], entry: dict[str, Any]) -> Reminder:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        found = await s.get(Reminder, uuid.UUID(entry["data"]["reminder_id"]))
        assert found is not None
        return found


# ---------------------------------------------------------------- the brief and when it speaks


async def test_a_brief_comes_back_in_words_even_when_the_email_cannot_go(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    base = _base(business)
    await founder.put(f"{base}/assistant/settings", json=AWAKE)
    due = (utcnow() - timedelta(days=1)).isoformat()
    await founder.post(f"{base}/reminders", json={"title": "Renew the shop lease", "due_at": due})

    async def broken(*_: Any) -> None:
        raise ConnectionError("no mail server")

    monkeypatch.setitem(proactive._DELIVERERS, "email", broken)
    res = await founder.post(f"{base}/assistant/brief")
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["outcome"] == "delivered" and out["undelivered"] == ["email"]
    assert "Renew the shop lease" in out["title"] and "Renew the shop lease" in out["body"]

    again = (await founder.post(f"{base}/assistant/brief")).json()
    assert (again["outcome"], again["title"], again["body"], again["undelivered"]) == ("quiet", "", "", [])


async def test_a_new_late_reminder_is_told_after_ten_old_ones(founder: Any, business: dict[str, Any]) -> None:
    base = _base(business)
    await founder.put(f"{base}/assistant/settings", json={"channels": ["app"]})
    late = utcnow() - timedelta(hours=5)
    for i in range(12):
        due = (late + timedelta(minutes=i)).isoformat()
        assert (
            await founder.post(f"{base}/reminders", json={"title": f"Late {i:02}", "due_at": due})
        ).status_code == 201
    first = (await founder.post(f"{base}/assistant/brief")).json()["body"]
    assert "Late 09" in first and "Late 10" not in first  # ten at a time
    second = (await founder.post(f"{base}/assistant/brief")).json()["body"]
    assert "Late 10" in second and "Late 11" in second and "Late 09" not in second


async def test_an_empty_setting_is_left_as_it_is(founder: Any, business: dict[str, Any]) -> None:
    url = f"{_base(business)}/assistant/settings"
    before = (await founder.get(url)).json()
    res = await founder.put(url, json={"enabled": None, "channels": None, "brief_time": "08:15"})
    assert res.status_code == 200, res.text
    assert res.json() == before | {"brief_time": "08:15"}


# ---------------------------------------------------------------- what it knows


async def test_a_promise_has_a_day_and_a_reminder_that_follows_it(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    url, day = f"{_base(business)}/context", _today(business) + timedelta(days=6)
    tz = ZoneInfo(business["timezone"])
    body = {"kind": "commitment", "key": "commitment.menu", "value": "Send Asha the menu", "due_on": day.isoformat()}
    made = await founder.post(url, json=body)
    assert made.status_code == 201, made.text
    first = await _all(services, business, made.json())
    assert first.title == "Send Asha the menu" and first.due_at.astimezone(tz).date() == day

    # Only the words change: the day stays.
    words = (await founder.post(url, json={k: v for k, v in body.items() if k != "due_on"} | {"value": "Menu"})).json()
    assert words["data"] == made.json()["data"] and words["supersedes_id"] == made.json()["id"]

    # The day moves: one reminder, on the new day.
    later = day + timedelta(days=2)
    moved = (await founder.post(url, json=body | {"value": "Menu", "due_on": later.isoformat()})).json()
    assert moved["id"] == words["id"]  # the same promise
    assert datetime.fromisoformat(moved["data"]["due_at"]).astimezone(tz).date() == later
    assert (await _all(services, business, made.json())).status == "dismissed"
    assert (await _all(services, business, moved)).status == "active"

    past = await founder.post(url, json=body | {"due_on": (_today(business) - timedelta(days=1)).isoformat()})
    assert past.status_code == 422 and "already passed" in past.json()["detail"]
    wrong = await founder.post(url, json=body | {"kind": "fact", "key": "x"})
    assert wrong.status_code == 422 and "Only a promise" in wrong.json()["detail"]

    # Forgetting it wipes the reminder's words too.
    assert (await founder.delete(f"{url}/{moved['id']}")).status_code == 204
    gone = await _all(services, business, moved)
    assert (gone.status, gone.title, gone.notes) == ("dismissed", "Forgotten", "")


async def test_a_promise_said_twice_is_one_reminder(services: Services, founder: Any, business: dict[str, Any]) -> None:
    text = f"I will send the price list to Asha by {_today(business) + timedelta(days=5)}."
    bid, uid = uuid.UUID(business["id"]), uuid.UUID(founder.user["id"])
    for _ in range(2):
        [entry] = await learn_from(services, bid, uid, text)
        assert entry.kind == "commitment"
    listed = (await founder.get(f"{_base(business)}/reminders")).json()["items"]
    assert [r["title"] for r in listed] == ["Promised to send the price list to Asha"]


async def test_notes_and_messages_are_cut_with_a_cursor(founder: Any, business: dict[str, Any]) -> None:
    base = _base(business)
    for n in range(3):
        await founder.post(f"{base}/context", json={"kind": "fact", "key": f"f{n}", "value": f"Fact {n} is 100% so"})
        await founder.post(f"{base}/assistant/messages", json={"text": f"Sort out thing {n}"})
    for path, field, newest in (("context", "value", "Fact 2 is 100% so"), ("assistant/turns", "text", None)):
        first = (await founder.get(f"{base}/{path}?limit=2")).json()
        rest = (await founder.get(f"{base}/{path}?limit=2&cursor={first['next_cursor']}")).json()
        seen = [x[field] for x in first["items"] + rest["items"]]
        assert len(first["items"]) == 2 and len(set(seen)) == 3 and rest["next_cursor"] is None
        assert newest is None or seen[0] == newest
    assert len((await founder.get(f"{base}/context", params={"q": "100%"})).json()["items"]) == 3
    assert (await founder.get(f"{base}/context", params={"q": "%1%"})).json()["items"] == []  # not a wildcard


# ---------------------------------------------------------------- the conversation


async def test_the_agenda_says_each_meeting_once_and_in_order(founder: Any, business: dict[str, Any]) -> None:
    base, tz = _base(business), ZoneInfo(business["timezone"])
    day = datetime.combine(_today(business) + timedelta(days=2), datetime.min.time(), tzinfo=tz)
    for title, hour in (("Late call", 16), ("Early call", 7)):
        res = await founder.post(
            f"{base}/calendar/events",
            json={"title": title, "starts_at": (day + timedelta(hours=hour)).isoformat(), "allow_overlap": True},
        )
        assert res.status_code == 201, res.text
    await founder.post(
        f"{base}/reminders", json={"title": "Order beans", "due_at": (day + timedelta(hours=12)).isoformat()}
    )
    said = f"What's on my agenda on {day.date().isoformat()}?"
    out = (await founder.post(f"{base}/assistant/messages", json={"text": said})).json()
    assert [i.split(" ", 5)[5] for i in out["results"][0]["items"]] == [
        "Early call",
        "reminder: Order beans",
        "Late call",
    ]


async def test_plain_days_work_without_a_model(founder: Any, business: dict[str, Any]) -> None:
    base, tz = _base(business), ZoneInfo(business["timezone"])
    out = (
        await founder.post(f"{base}/assistant/messages", json={"text": "Remind me to call the bank tomorrow at 3pm"})
    ).json()
    assert out["status"] == "done" and "“Call the bank”" in out["reply"]
    listed = (await founder.get(f"{base}/reminders")).json()["items"]
    due = datetime.fromisoformat(listed[0]["due_at"]).astimezone(tz)
    assert due.date() == _today(business) + timedelta(days=1) and due.hour == 15


def test_the_days_a_sentence_names() -> None:
    saturday = datetime(2026, 12, 26).date()
    assert _written_when("Book a call with the printer on Tuesday at 4pm", saturday) == (
        "2026-12-29",
        "16:00",
        "call with the printer",
    )
    assert _written_when("Remind me to pay rent 2027-01-05", saturday) == ("2027-01-05", "", "Pay rent")
    assert _written_when("sort things out", saturday)[:2] == ("", "")
    assert _written_range("when am I free next week?", saturday) == ("2026-12-28", "2027-01-03")
    assert _written_range("am I free tomorrow?", saturday) == ("2026-12-27", "2026-12-27")
    assert _written_range("when am I free?", saturday) == ("", "")


# ---------------------------------------------------------------- mail


async def test_mail_as_the_screen_reads_it(
    services: Services, founder: Any, business: dict[str, Any], mail_server: MailServer
) -> None:
    base = _base(business)
    assert (await founder.get(f"{base}/mailboxes")).json() == {
        "items": [],
        "sign_in": {"google": False, "microsoft": False},
    }
    off = await founder.post(f"{base}/mailboxes/sign-in/google")
    assert off.status_code == 503 and off.json()["detail"] == "Signing in with Google isn't set up here yet"

    for n in range(3):
        mail_server.arrive(mail("Ann Lee <ann@shop.example>", f"Order {n}", f"Please send {n} bags."))
    made = await founder.post(
        f"{base}/mailboxes",
        json={
            "address": mail_server.address,
            "password": mail_server.password,
            "imap_host": "127.0.0.1",
            "imap_port": mail_server.imap_port,
            "smtp_host": "127.0.0.1",
            "smtp_port": mail_server.smtp_port,
            "plain": True,
        },
    )
    assert made.status_code == 201, made.text
    box = made.json()
    assert (box["provider"], box["status"], box["address"]) == ("imap", "connected", mail_server.address)
    await _work(services)
    [listed] = (await founder.get(f"{base}/mailboxes")).json()["items"]
    assert listed["last_synced_at"] and listed["last_error"] is None

    first = (await founder.get(f"{base}/mail?limit=2")).json()
    rest = (await founder.get(f"{base}/mail?limit=2&cursor={first['next_cursor']}")).json()
    subjects = {m["subject"] for m in first["items"] + rest["items"]}
    assert subjects == {"Order 0", "Order 1", "Order 2"} and rest["next_cursor"] is None
    found = (await founder.get(f"{base}/mail", params={"q": "bags", "limit": 2})).json()
    assert len(found["items"]) == 2 and found["next_cursor"] is None and found["more_matches"] is True
    assert (await founder.get(f"{base}/mail?kind=sent")).json()["items"] == []
    one = (await founder.get(f"{base}/mail/{first['items'][0]['id']}")).json()
    assert one["text"].startswith("Please send") and one["from"] == {"address": "ann@shop.example", "name": "Ann Lee"}

    # The assistant finds it, and says which mail to open.
    said = (await founder.post(f"{base}/assistant/messages", json={"text": "Find bags"})).json()
    assert said["results"][0]["items"][0]["mail_id"] in {m["id"] for m in first["items"] + rest["items"]}

    assert (await founder.post(f"{base}/mailboxes/{box['id']}/sync")).json() == {"queued": True}
    assert (await founder.delete(f"{base}/mailboxes/{box['id']}")).status_code == 204
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        assert await s.get(MailMessage, uuid.UUID(one["id"])) is None
