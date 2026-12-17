"""The activation contract: what is agreed per pack, shadow mode, the gates, and corrections kept as tests."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.modules.finance import books
from projectx.modules.finance import service as fin
from projectx.modules.finance.models import Invoice
from projectx.modules.gtm.crm.payments import record_payment
from projectx.services import Services
from projectx.spine.activation import cases
from projectx.spine.activation import service as activation
from projectx.spine.activation.models import PackCase, PackRule
from projectx.spine.bench.models import HelpItem
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.gateway.models import ModelCall
from projectx.spine.gateway.own_models import _business_examples
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.notifications.models import Notification
from projectx.spine.policy.levels import Level
from projectx.spine.policy.models import AutonomyState
from projectx.spine.tenancy.models import Business, Membership
from projectx.spine.twin.models import Contact

BILLING, REMIND = "finance.billing", "finance.collections"


def url(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


async def _agree(founder: Any, business: dict[str, Any], *packs: dict[str, Any]) -> dict[str, Any]:
    res = await founder.post(url(business, "/activation/agree"), json={"packs": list(packs)})
    assert res.status_code == 201, res.text
    return {p["pack"]: p for p in res.json()["packs"]}


async def _invoice(
    services: Services, business: dict[str, Any], amount: int = 4_000, *, paid_before: bool = True
) -> tuple[Invoice, uuid.UUID | None]:
    """A drafted invoice that billing proposes to send, the way the work of the day does it."""
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        (await books.setup(s, biz)).tax_rate_bp = 0
        contact = Contact(business_id=bid, email=f"{uuid.uuid4().hex}@x.example", name="Ann", stage="customer")
        s.add(contact)
        await s.flush()
        if paid_before:
            await record_payment(
                s,
                biz,
                provider="bank",
                external_id=uuid.uuid4().hex,
                amount_minor=100,
                currency=biz.currency,
                contact_id=contact.id,
            )
        inv, _ = await fin.create_invoice(
            s,
            biz,
            source_key=uuid.uuid4().hex,
            lines=[{"description": "Cake", "unit_minor": amount}],
            contact_id=contact.id,
        )
        decision_id = await fin.propose_send(s, biz, inv, why="Delivered.")
        s.expunge(inv)
        return inv, decision_id


async def _rows(services: Services, business: dict[str, Any], model: Any, *where: Any) -> list[Any]:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        return list((await s.execute(select(model).where(*where).order_by(model.created_at))).scalars())


async def _set(services: Services, business: dict[str, Any], pack: str, **values: Any) -> None:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        await s.execute(update(PackRule).where(PackRule.pack == pack).values(**values))


def _codes(d: Decision) -> set[str]:
    return {r["code"] for r in d.reasons}


# ---------------------------------------------------------------- agreeing


async def test_nothing_changes_until_something_is_agreed_and_a_first_contract_is_ready(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    _, decision_id = await _invoice(services, business)
    assert decision_id is not None
    seen = (await founder.get(url(business, "/activation"))).json()
    assert seen["agreed"] is False
    offered = {p["pack"]: p for p in seen["suggestion"]}
    assert set(activation.CASH_LOOP) == set(offered)
    assert all(p["mode"] == "shadow" for p in offered.values())


async def test_the_first_contract_starts_small_and_the_rest_is_off(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    big = await founder.post(
        url(business, "/activation/agree"), json={"packs": [{"pack": BILLING}, {"pack": "gtm.ads"}]}
    )
    assert big.status_code == 422 and big.json()["code"] == "start_small"
    packs = await _agree(founder, business, {"pack": BILLING, "mode": "approve", "limit_minor": 10_000})
    assert packs[BILLING]["mode"] == "approve" and packs["gtm.ads"]["mode"] == "off"
    assert "gtm.safety" not in packs and "compliance.calendar" not in packs, "protection and reminders can't be off"
    again = await founder.post(url(business, "/activation/agree"), json={"packs": [{"pack": BILLING}]})
    assert again.status_code == 409

    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        out = await propose(s, bid, Proposal("gtm.send_outreach", "Write to Bob", requested_by="pack:gtm.outreach"))
        person = await propose(s, bid, Proposal("gtm.send_outreach", "Write to Bob", requested_by="user:1"))
    assert out.status == "blocked" and out.decision_id is None
    assert person.status == "waiting_for_approval", "a person can always do it themselves"
    blocked = await _rows(services, business, Decision, Decision.action_type == "gtm.send_outreach")
    assert len(blocked) == 1
    [version] = (await founder.get(url(business, "/activation/versions"))).json()["items"]
    assert version["version"] == 1 and version["terms"][BILLING]["limit_minor"] == 10_000


async def test_only_an_owner_agrees_or_changes_it(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    nonsense = await founder.post(url(business, "/activation/agree"), json={"packs": [{"pack": "gtm.safety"}]})
    assert nonsense.status_code == 404, "a pack that only protects isn't up for agreement"
    early = await founder.patch(url(business, f"/activation/packs/{BILLING}"), json={"mode": "approve"})
    assert early.status_code == 409
    await _agree(founder, business, {"pack": BILLING})
    await activation.look(services, bid, utcnow() + timedelta(days=15))
    [card] = await _rows(services, business, Decision, Decision.kind == "activation")
    async with services.db.session() as s:
        await s.execute(update(Membership).where(Membership.business_id == bid).values(role="editor"))
    change = await founder.patch(url(business, f"/activation/packs/{BILLING}"), json={"mode": "approve"})
    yes = await founder.post(url(business, f"/decisions/{card.id}/approve"), json={})
    assert change.status_code == yes.status_code == 403, "an editor approves work, not how far agents may go"


# ---------------------------------------------------------------- shadow mode


async def test_shadow_mode_prepares_sends_nothing_and_learns_from_the_marks(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await _agree(founder, business, {"pack": BILLING})
    inv, decision_id = await _invoice(services, business)
    assert decision_id is None
    async with services.db.tenant(uuid.UUID(business["id"])) as s:  # the next day's check finds the same invoice
        biz = await s.get(Business, uuid.UUID(business["id"]))
        row = await s.get(Invoice, inv.id)
        assert biz is not None and row is not None
        await fin.propose_send(s, biz, row, why="Delivered.")
    await Worker(services).run_until_idle()
    [draft] = (await founder.get(url(business, "/activation/shadow"))).json()["items"]
    assert inv.number in draft["title"] and draft["graded"] is None
    pending = (await founder.get(url(business, "/decisions?status=pending"))).json()["items"]
    assert pending == [] and await _rows(services, business, HelpItem) == []
    [same] = await _rows(services, business, Invoice)
    assert same.status == "draft", "nothing went out"
    assert (await founder.post(url(business, f"/decisions/{draft['id']}/approve"), json={})).status_code == 409

    grade = {"right": False, "reason_code": "bad_timing", "note": "Bill at the end of the month"}
    res = await founder.post(url(business, f"/activation/shadow/{draft['id']}"), json=grade)
    assert res.status_code == 200 and res.json()["graded"] == {"right": False, "by": "founder"}
    assert (await founder.post(url(business, f"/activation/shadow/{draft['id']}"), json=grade)).status_code == 409
    [case] = (await founder.get(url(business, "/activation/cases"))).json()["items"]
    assert case["source"] == "shadow" and case["note"] == "Bill at the end of the month"
    pack = next(p for p in (await founder.get(url(business, "/activation"))).json()["packs"] if p["pack"] == BILLING)
    assert (pack["shadow"]["drafts"], pack["shadow"]["graded"], pack["shadow"]["right"]) == (1, 1, 0)


async def test_doing_it_yourself_grades_the_draft(services: Services, founder: Any, business: dict[str, Any]) -> None:
    await _agree(founder, business, {"pack": BILLING})
    bid = uuid.UUID(business["id"])
    first, _ = await _invoice(services, business)
    second, _ = await _invoice(services, business)
    async with services.db.tenant(bid) as s:
        for inv, payload in (
            (first, {"invoice_id": str(first.id)}),
            (second, {"invoice_id": str(second.id), "cc": "boss@x.example"}),
        ):
            p = Proposal(
                "finance.send_invoice", "Send it", payload=payload, subject=("invoice", inv.id), requested_by="user:1"
            )
            assert (await propose(s, bid, p)).status == "waiting_for_approval"
    drafts = {d.subject_id: d for d in await _rows(services, business, Decision, Decision.kind == "shadow")}
    assert drafts[first.id].result == {"right": True, "by": "match"}
    assert drafts[second.id].result == {"right": False, "by": "match"}
    [case] = await _rows(services, business, PackCase)
    assert case.after == {"cc": "boss@x.example"}


async def test_after_fourteen_days_the_founder_sees_the_marks_and_decides(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _agree(founder, business, {"pack": BILLING})
    for _ in range(5):
        await _invoice(services, business)
    later = utcnow() + timedelta(days=activation.SHADOW_DAYS, hours=1)
    await activation.look(services, bid, utcnow())
    assert await _rows(services, business, Decision, Decision.kind == "activation") == [], "not before the time"

    await activation.look(services, bid, later)
    assert await _rows(services, business, Decision, Decision.kind == "activation") == []
    [longer] = await _rows(services, business, Notification, Notification.kind == "activation.shadow_longer")
    assert "graded 0 of 5" in longer.body, "no marks, no card: another week"

    for d in (await founder.get(url(business, "/activation/shadow"))).json()["items"]:
        await founder.post(url(business, f"/activation/shadow/{d['id']}"), json={"right": True})
    for _ in range(2):
        await activation.look(services, bid, later + timedelta(days=8))
    [card] = await _rows(services, business, Decision, Decision.kind == "activation")
    assert "5 out of 5" in card.summary
    res = await founder.post(url(business, f"/decisions/{card.id}/approve"), json={})
    assert res.status_code == 200, res.text
    _, decision_id = await _invoice(services, business)
    assert decision_id is not None, "from now on it asks"
    versions = (await founder.get(url(business, "/activation/versions"))).json()["items"]
    assert [v["version"] for v in versions] == [2, 1] and versions[0]["terms"][BILLING]["mode"] == "approve"


async def test_saying_no_keeps_it_in_shadow_mode(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    await _agree(founder, business, {"pack": BILLING})
    await activation.look(services, bid, utcnow() + timedelta(days=15))
    [card] = await _rows(services, business, Decision, Decision.kind == "activation")
    assert "Nothing came up" in card.summary
    res = await founder.post(url(business, f"/decisions/{card.id}/reject"), json={"reason_code": "bad_timing"})
    assert res.status_code == 200, res.text
    [rule] = await _rows(services, business, PackRule)
    assert rule.mode == "shadow" and rule.shadow_until > utcnow() + timedelta(days=13)


async def test_new_drafts_are_mentioned_once_a_day(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    await _agree(founder, business, {"pack": BILLING})
    await _invoice(services, business)
    for _ in range(3):
        await activation.look(services, bid, utcnow())
    [note] = await _rows(services, business, Notification, Notification.kind == "activation.shadow")
    assert "1 draft to grade" in note.title and "Nothing was sent" in note.body


# ---------------------------------------------------------------- the gates


async def test_by_exception_runs_inside_the_lines_and_asks_outside_them(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _agree(founder, business, {"pack": BILLING, "mode": "approve", "limit_minor": 10_000})
    path = url(business, f"/activation/packs/{BILLING}")
    early = await founder.patch(path, json={"mode": "exception"})
    assert early.status_code == 422 and early.json()["code"] == "not_earned"

    async with services.db.tenant(bid) as s:  # 50 clean ones in a row, and the founder's yes
        s.add(
            AutonomyState(
                business_id=bid,
                action_type="finance.send_invoice",
                level=int(Level.ASK_FIRST),
                clean_streak=50,
                total_runs=50,
                total_edits=0,
                total_rejections=0,
                total_reversals=0,
                promotion_pending=True,
            )
        )
        card = Decision(
            business_id=bid,
            action_type="finance.send_invoice",
            kind="promotion",
            status="pending",
            level=2,
            title="Let it run?",
            payload={},
            reasons=[],
            requested_by="spine.autonomy",
        )
        s.add(card)
        await s.flush()
        card_id = card.id
    assert (await founder.post(url(business, f"/decisions/{card_id}/approve"), json={})).status_code == 200
    [rule] = await _rows(services, business, PackRule)
    assert rule.mode == "exception"

    async def sent(amount: int, *, paid_before: bool = True) -> Decision:
        _, decision_id = await _invoice(services, business, amount, paid_before=paid_before)
        [d] = await _rows(services, business, Decision, Decision.id == decision_id)
        assert isinstance(d, Decision)
        return d

    small, large, stranger = await sent(9_000), await sent(11_000), await sent(9_000, paid_before=False)
    assert small.kind == "auto"
    assert large.kind == "approval" and _codes(large) == {"over_pack_limit"}
    assert stranger.kind == "approval" and _codes(stranger) == {"new_customer"}

    await founder.patch(path, json={"limits": {"finance.send_invoice": 5_000}, "new_customer_asks": False})
    assert (await sent(9_000)).kind == "approval", "the line for one action goes before the pack's"
    assert (await sent(4_000, paid_before=False)).kind == "auto"
    wrong = await founder.patch(path, json={"limits": {"gtm.publish_post": 1}})
    assert wrong.status_code == 422

    tightened = await founder.patch(path, json={"mode": "approve"})
    assert tightened.status_code == 200
    d = await sent(1_000)
    assert d.kind == "approval" and _codes(d) == {"pack_approve"}, "it works at once"
    events = await _ledger(services, business, "spine.contract.changed")
    assert [e["change"] for e in events] == ["agreed", "loosened", "loosened", "tightened"]


async def _ledger(services: Services, business: dict[str, Any], type_: str) -> list[dict[str, Any]]:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        q = select(LedgerEvent.data).where(LedgerEvent.type == type_).order_by(LedgerEvent.occurred_at)
        return [dict(d) for d in (await s.execute(q)).scalars()]


async def test_another_currency_asks(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    await _agree(founder, business, {"pack": BILLING, "mode": "approve", "limit_minor": 10_000})
    async with services.db.tenant(bid) as s:
        p = Proposal(
            "finance.send_invoice", "Send", value_minor=100, currency="JPY", requested_by="pack:finance.billing"
        )
        out = await propose(s, bid, p)
    assert "over_pack_limit" in {r.code for r in out.verdict.reasons}


# ---------------------------------------------------------------- one pack at a time


async def test_a_new_pack_waits_until_the_last_has_run_clean_for_sixty_days(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await _agree(founder, business, {"pack": BILLING, "mode": "approve"})
    path = url(business, f"/activation/packs/{REMIND}")
    early = await founder.patch(path, json={"mode": "shadow"})
    assert early.status_code == 422 and early.json()["code"] == "last_pack_not_clean"
    assert "0 so far" in early.text

    long_ago = utcnow() - timedelta(days=61)
    await _set(services, business, BILLING, started_at=long_ago, live_since=long_ago)
    _, decision_id = await _invoice(services, business)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        d = await s.get(Decision, decision_id)
        assert d is not None
        d.status = "failed"
    failed = await founder.patch(path, json={"mode": "shadow"})
    assert failed.status_code == 422, "a failure yesterday starts the count again"
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        d = await s.get(Decision, decision_id)
        assert d is not None
        d.status = "rejected"
    started = await founder.patch(path, json={"mode": "shadow"})
    assert started.status_code == 200, started.text
    assert started.json()["mode"] == "shadow"

    off = await founder.patch(url(business, f"/activation/packs/{BILLING}"), json={"mode": "off"})
    assert off.status_code == 200, "stopping never waits"
    back = await founder.patch(url(business, f"/activation/packs/{BILLING}"), json={"mode": "approve"})
    assert back.status_code == 200, "coming back isn't new"


# ---------------------------------------------------------------- who is asked


async def test_no_answer_hands_it_to_the_next_person_once(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    me = founder.user["id"]
    terms = {"pack": BILLING, "mode": "approve", "first": "team", "first_assignee_id": me, "then": "founder"}
    packs = await _agree(founder, business, {**terms, "after_hours": 4})
    asks = {"first": "team", "first_assignee_id": me, "then": "founder", "then_assignee_id": None, "after_hours": 4}
    assert packs[BILLING]["asks"] == asks
    await _invoice(services, business)
    [item] = await _rows(services, business, HelpItem)
    assert item.handler == "team"
    await activation.look(services, bid, utcnow() + timedelta(hours=3))
    [item] = await _rows(services, business, HelpItem)
    assert item.handler == "team"
    for hours in (5, 50):
        await activation.look(services, bid, utcnow() + timedelta(hours=hours))
    [item] = await _rows(services, business, HelpItem)
    assert (item.handler, item.routed_by) == ("founder", "escalated")
    told = await _rows(services, business, Notification, Notification.kind == "help.needed")
    assert len(told) == 1


# ---------------------------------------------------------------- corrections become tests and training data


async def _change(services: Services, business: dict[str, Any], payload: dict[str, Any], **more: Any) -> Any:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        return await propose(
            s, bid, Proposal("gtm.reply_private", "Answer", payload=payload, requested_by="pack:gtm.inbox", **more)
        )


async def test_the_same_mistake_is_caught_the_next_time(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    first = await _change(services, business, {"text": "We open at nine on Sundays", "discount": 20, "urgent": True})
    res = await founder.post(
        url(business, f"/decisions/{first.decision_id}/approve"),
        json={"payload_patch": {"discount": 10, "urgent": False, "text": "We open at nine on Sundays"}},
    )
    assert res.status_code == 200, res.text
    [case] = await _rows(services, business, PackCase)
    assert (case.source, case.before, case.after) == (
        "edited",
        {"discount": 20, "urgent": True},
        {"discount": 10, "urgent": False},
    )

    again = await _change(services, business, {"text": "Hello", "discount": 20, "urgent": True})
    [why] = [r for r in again.verdict.reasons if r.code == "corrected_before"]
    assert "discount" in why.message and "20" in why.message and "10" in why.message
    other = await _change(services, business, {"text": "Hello", "discount": 15})
    assert "corrected_before" not in {r.code for r in other.verdict.reasons}

    # the owner approves the old value after all: the case has had its day
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        d = await s.get(Decision, again.decision_id)
        assert d is not None
        d.status, d.decided_by, d.decided_at = (
            "executed",
            uuid.UUID(founder.user["id"]),
            utcnow() + timedelta(seconds=1),
        )
    later = await _change(services, business, {"text": "Hi", "discount": 20})
    assert "corrected_before" not in {r.code for r in later.verdict.reasons}


async def test_what_was_turned_down_is_not_offered_again_as_if_new(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ticket = ("inbox_item", uuid.uuid4())
    first = await _change(services, business, {"text": "Buy now!"}, subject=ticket)
    body = {"reason_code": "too_salesy", "note": "No shouting"}
    await founder.post(url(business, f"/decisions/{first.decision_id}/reject"), json=body)
    again = await _change(services, business, {"text": "Buy now!"}, subject=ticket)
    [why] = [r for r in again.verdict.reasons if r.code == "rejected_before"]
    assert "No shouting" in why.message
    elsewhere = await _change(services, business, {"text": "Buy now!"}, subject=("inbox_item", uuid.uuid4()))
    assert "rejected_before" not in {r.code for r in elsewhere.verdict.reasons}

    [case] = (await founder.get(url(business, "/activation/cases?pack=gtm.inbox"))).json()["items"]
    assert (await founder.delete(url(business, f"/activation/cases/{case['id']}"))).status_code == 204
    after = await _change(services, business, {"text": "Buy now!"}, subject=ticket)
    assert "rejected_before" not in {r.code for r in after.verdict.reasons}


async def test_our_models_learn_the_corrected_answer(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid, task_id = uuid.UUID(business["id"]), uuid.uuid4()
    wrong, right = 'We open at "nine" on Sundays', "We are closed on Sundays"
    async with services.db.tenant(bid) as s:
        s.add(
            ModelCall(
                business_id=bid,
                task="gtm.reply",
                rung="small",
                request_hash="h1",
                status="ok",
                correlation_id=task_id,
                prompt={"system": "Answer.", "messages": [["user", "When are you open?"]]},
                response={"text": '{"reply": "We open at \\"nine\\" on Sundays"}'},
                provider="offline",
                model="offline",
            )
        )
    first = await _change(services, business, {"text": wrong}, correlation_id=task_id)
    patch = {"payload_patch": {"text": right}}
    await founder.post(url(business, f"/decisions/{first.decision_id}/approve"), json=patch)
    async with services.db.tenant(bid) as s:
        examples = await _business_examples(s, "gtm.reply", utcnow() - timedelta(days=1), 10)
    assert [a for _, _, a in examples] == ['{"reply": "We are closed on Sundays"}']


def test_only_values_that_mean_something_are_compared() -> None:
    assert cases._plain(20) and cases._plain("10 March")
    assert not any(cases._plain(v) for v in (True, False, None, "", 0, str(uuid.uuid4()), ["a"]))
