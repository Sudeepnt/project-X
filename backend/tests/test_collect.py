"""Getting paid through Razorpay, PayPal or Stripe: links, returning customers, events, refunds, fees, payouts."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import httpx
import orjson
import pytest
import respx
from sqlalchemy import select, text

from projectx.kernel.time import utcnow
from projectx.modules.finance import bank, books, collect, selling
from projectx.modules.finance import service as fin
from projectx.modules.finance.bank import BankAccount, BankTransaction, Line
from projectx.modules.finance.collect import Checkout
from projectx.modules.finance.models import Bill, Invoice
from projectx.modules.finance.payments import CustomerSubscription, Plan, pay_url, stripe_subscription_of, subscribe_url
from projectx.modules.finance.providers import paypal_value
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.integrations import paypal as paypal_calls
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact, Payment

RZP, PP, ST = "https://api.razorpay.com/v1", "https://api-m.paypal.com", "https://api.stripe.com/v1"


def url(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


class FakeProviders:
    """Just enough of the three providers, with memory: links, orders, sessions, payments and refunds."""

    def __init__(self, mock: respx.MockRouter) -> None:
        self.mock = mock
        self.sent: list[tuple[str, str, dict[str, Any], dict[str, str]]] = []
        self.links: dict[str, dict[str, Any]] = {}
        self.orders: dict[str, dict[str, Any]] = {}
        self.payments: dict[str, dict[str, Any]] = {}
        self.refunds: dict[str, list[dict[str, Any]]] = {}
        self.subs: dict[str, dict[str, Any]] = {}
        self.bills: dict[str, list[dict[str, Any]]] = {}
        self.down: set[str] = set()
        mock.route(host="api.razorpay.com").mock(side_effect=self.razorpay)
        mock.route(host="api-m.paypal.com").mock(side_effect=self.paypal)

    def calls(self, method: str, path: str) -> list[dict[str, Any]]:
        return [body for m, p, body, _ in self.sent if m == method and re.fullmatch(path, p)]

    def _note(self, request: httpx.Request, prefix: str) -> tuple[str, str, dict[str, Any]]:
        path = request.url.path.removeprefix(prefix)
        raw = request.read()
        try:
            body = orjson.loads(raw) if raw else {}
        except orjson.JSONDecodeError:
            body = {}
        self.sent.append((request.method, path, body, dict(request.headers)))
        return request.method, path, body

    def razorpay(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"].startswith("Basic ")
        method, path, body = self._note(request, "/v1")
        if "razorpay" in self.down:
            return httpx.Response(400, json={"error": {"description": "International payments are not enabled"}})
        if (method, path) == ("GET", "/payments"):
            return httpx.Response(200, json={"items": []})
        if (method, path) == ("POST", "/payment_links"):
            link = {**body, "id": f"plink_{len(self.links)}", "status": "created", "payments": None}
            link["short_url"] = f"https://rzp.io/i/{link['id']}"
            self.links[link["id"]] = link
            return httpx.Response(200, json=link)
        if m := re.fullmatch(r"/payment_links/(\w+)", path):
            return httpx.Response(200, json=self.links[m[1]])
        if m := re.fullmatch(r"/payment_links/(\w+)/cancel", path):
            self.links[m[1]]["status"] = "cancelled"
            return httpx.Response(200, json=self.links[m[1]])
        if m := re.fullmatch(r"/payments/(\w+)/refunds", path):
            return httpx.Response(200, json={"items": self.refunds.get(m[1], [])})
        if m := re.fullmatch(r"/payments/(\w+)/refund", path):
            return httpx.Response(
                200, json=self.give_back(m[1], body["amount"], request.headers["x-refund-idempotency"])
            )
        if m := re.fullmatch(r"/payments/(\w+)", path):
            return httpx.Response(200, json=self.payments[m[1]])
        if path == "/plans":
            return httpx.Response(200, json={"id": "plan_r1"})
        if (method, path) == ("POST", "/subscriptions"):
            sub = {**body, "id": f"sub_{len(self.subs)}", "status": "created", "current_end": None}
            sub["short_url"] = f"https://rzp.io/i/{sub['id']}"
            self.subs[sub["id"]] = sub
            return httpx.Response(200, json=sub)
        if m := re.fullmatch(r"/subscriptions/(\w+)/cancel", path):
            self.subs[m[1]]["status"] = "cancelled"
            return httpx.Response(200, json=self.subs[m[1]])
        if m := re.fullmatch(r"/subscriptions/(\w+)", path):
            return httpx.Response(200, json=self.subs[m[1]])
        if path == "/invoices":
            return httpx.Response(200, json={"items": self.bills.get(request.url.params["subscription_id"], [])})
        if m := re.fullmatch(r"/invoices/(\w+)", path):
            sub = next(s for s, bills in self.bills.items() if any(b["id"] == m[1] for b in bills))
            return httpx.Response(200, json={"id": m[1], "subscription_id": sub})
        if path == "/settlements":
            return httpx.Response(200, json={"items": [self.settlement]})
        raise AssertionError(f"unexpected call to Razorpay: {method} {path}")

    settlement: dict[str, Any] = {}

    def give_back(self, payment: str, amount: int, key: str) -> dict[str, Any]:
        known = self.refunds.setdefault(payment, [])
        for r in known:
            if r["key"] == key:
                return r
        made = {
            "id": f"rfnd_{payment}_{len(known)}",
            "amount": amount,
            "currency": self.payments[payment]["currency"],
            "status": "processed",
            "key": key,
        }
        known.append(made)
        return made

    def pay_link(self, link_id: str, payment_id: str, fee: int = 0) -> dict[str, Any]:
        """The customer pays a Razorpay link."""
        link = self.links[link_id]
        payment = {
            "id": payment_id,
            "amount": link["amount"],
            "currency": link["currency"],
            "status": "captured",
            "email": "payer@example.com",
            "fee": fee,
            "notes": [],
            "invoice_id": None,
            "created_at": int(utcnow().timestamp()),
        }
        self.payments[payment_id] = payment
        link["status"] = "paid"
        link["payments"] = [{"payment_id": payment_id, "amount": link["amount"], "status": "captured"}]
        return payment

    def paypal(self, request: httpx.Request) -> httpx.Response:
        method, path, body = self._note(request, "")
        if path == "/v1/oauth2/token":
            return httpx.Response(200, json={"access_token": "A1", "expires_in": 32400})
        assert request.headers["authorization"] == "Bearer A1"
        if path == "/v2/checkout/orders":
            order = {**body, "id": f"ORDER{len(self.orders)}", "status": "PAYER_ACTION_REQUIRED"}
            order["links"] = [{"rel": "payer-action", "href": f"https://www.paypal.com/pay?token={order['id']}"}]
            self.orders[order["id"]] = order
            return httpx.Response(200, json=order)
        if m := re.fullmatch(r"/v2/checkout/orders/(\w+)", path):
            return httpx.Response(200, json=self.orders[m[1]])
        if m := re.fullmatch(r"/v2/checkout/orders/(\w+)/capture", path):
            order = self.orders[m[1]]
            if order["status"] != "APPROVED":
                return httpx.Response(422, json={"details": [{"issue": "ORDER_ALREADY_CAPTURED"}]})
            amount = order["purchase_units"][0]["amount"]
            fee = {"currency_code": amount["currency_code"], "value": "1.50"}
            capture = {
                "id": f"CAP{m[1]}",
                "status": "COMPLETED",
                "amount": amount,
                "create_time": "2026-12-17T10:00:00Z",
                "seller_receivable_breakdown": {"paypal_fee": fee},
            }
            order["status"] = "COMPLETED"
            order["purchase_units"][0]["payments"] = {"captures": [capture]}
            order["payment_source"] = {
                "paypal": {"email_address": "buyer@example.com", "name": {"given_name": "Bo", "surname": "Lin"}}
            }
            return httpx.Response(201, json=order)
        if path == "/v1/notifications/webhooks" and method == "GET":
            return httpx.Response(200, json={"webhooks": []})
        if path == "/v1/notifications/webhooks":
            return httpx.Response(201, json={"id": "WH-1", **body})
        if path == "/v1/notifications/verify-webhook-signature":
            good = b'"webhook_event":{"id" :  "E1"' in request.read() and body["transmission_sig"] == "good"
            return httpx.Response(200, json={"verification_status": "SUCCESS" if good else "FAILURE"})
        raise AssertionError(f"unexpected call to PayPal: {method} {path}")


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    paypal_calls._tokens.clear()
    with respx.mock(assert_all_called=False) as mock:
        yield FakeProviders(mock)


async def _razorpay(founder: Any, business: dict[str, Any], **more: str) -> None:
    values = {"key_id": "rzp_test_1", "key_secret": "ks", **more}
    res = await founder.put(url(business, "/integrations/razorpay"), json={"values": values})
    assert res.status_code == 200, res.text


async def _paypal(founder: Any, business: dict[str, Any]) -> dict[str, Any]:
    values = {"client_id": "cid", "client_secret": "cs"}
    res = await founder.put(url(business, "/integrations/paypal"), json={"values": values})
    assert res.status_code == 200, res.text
    return dict(res.json())


async def _invoice(
    services: Services, business: dict[str, Any], amount: int = 50_000, currency: str = "INR", email: str | None = None
) -> Invoice:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        settings = await books.setup(s, biz)
        settings.tax_rate_bp = 0
        contact = Contact(business_id=bid, email=email, name="Ann", stage="customer") if email else None
        if contact:
            s.add(contact)
            await s.flush()
        inv, _ = await fin.create_invoice(
            s,
            biz,
            source_key=f"t:{uuid.uuid4()}",
            lines=[{"description": "Cake", "unit_minor": amount}],
            currency=currency,
            contact_id=contact.id if contact else None,
        )
        await fin.issue(s, biz, inv, actor=fin.AGENT)
        s.expunge(inv)
        return inv


def _path(services: Services, business: dict[str, Any], inv: Invoice) -> str:
    return pay_url(services, uuid.UUID(business["id"]), inv.id).replace(services.settings.base_url, "")


async def _rows(services: Services, business: dict[str, Any], model: Any, *where: Any) -> list[Any]:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        return list((await s.execute(select(model).where(*where))).scalars())


async def _balance(services: Services, business: dict[str, Any], code: str) -> int:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        return (await books.balances(s)).get(code, 0)


async def _work(services: Services) -> None:
    for _ in range(6):
        async with services.db.session() as s:
            await s.execute(text("UPDATE jobs SET run_at = now() WHERE status = 'queued' AND run_at > now()"))
        if await Worker(services).run_until_idle() == 0:
            return


async def _age(services: Services, business: dict[str, Any], model: Any, by: timedelta) -> None:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        for row in (await s.execute(select(model))).scalars():
            row.next_check_at, row.created_at = utcnow(), row.created_at - by


def _signed(body: dict[str, Any], secret: str) -> dict[str, Any]:
    raw = orjson.dumps(body)
    return {
        "content": raw,
        "headers": {"x-razorpay-signature": hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()},
    }


# ------------------------------------------------------------------ Razorpay


async def test_a_razorpay_link_is_opened_once_and_paid_without_any_event(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _razorpay(founder, business)
    inv = await _invoice(services, business)
    path = _path(services, business, inv)
    for _ in range(2):
        res = await client.get(path)
        assert res.status_code == 303 and res.headers["location"] == "https://rzp.io/i/plink_0"
    [made] = providers.calls("POST", "/payment_links")
    assert (made["amount"], made["currency"], made["accept_partial"]) == (50_000, "INR", False)
    assert len(made["reference_id"]) <= 40 and made["notes"] == {"invoice_id": str(inv.id)}
    back = made["callback_url"].replace(services.settings.base_url, "")

    early = await client.get(back)
    assert "pending=1" in early.headers["location"], "coming back without paying isn't paying"
    providers.pay_link("plink_0", "pay_1", fee=1180)
    late = await client.get(back + "&razorpay_payment_link_status=paid")
    assert late.headers["location"].endswith(f"/paid?invoice={inv.number}")
    await _work(services)
    [paid] = await _rows(services, business, Invoice)
    assert paid.status == "paid"
    assert await _balance(services, business, books.FEES) == 1180
    assert await _balance(services, business, books.CASH) == 50_000 - 1180
    again = await client.get(path)
    assert again.headers["location"].endswith(f"/paid?invoice={inv.number}"), "a paid invoice can't be paid again"


async def test_razorpay_events_in_any_order_count_once(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _razorpay(founder, business, webhook_secret="chosen-secret")
    inv = await _invoice(services, business)
    await client.get(_path(services, business, inv))
    payment = providers.pay_link("plink_0", "pay_2")
    hook = f"/webhooks/razorpay/{business['slug']}"
    captured = {"event": "payment.captured", "payload": {"payment": {"entity": payment}}}
    bad = await client.post(hook, **_signed(captured, "other"))
    assert bad.status_code == 401
    first = await client.post(hook, **_signed(captured, "chosen-secret"))  # says nothing about which link
    assert first.status_code == 200 and first.json()["recorded"] is False, "found through the open link"
    paid = {"event": "payment_link.paid"}
    paid["payload"] = {"payment_link": {"entity": providers.links["plink_0"]}, "payment": {"entity": payment}}  # type: ignore[assignment]
    assert (await client.post(hook, **_signed(paid, "chosen-secret"))).json()["recorded"] is False
    await _work(services)
    assert len(await _rows(services, business, Payment)) == 1
    assert [i.status for i in await _rows(services, business, Invoice)] == ["paid"]


async def test_a_forgotten_tab_is_found_by_the_regular_check_and_other_pages_close(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _razorpay(founder, business)
    await _paypal(founder, business)
    inv = await _invoice(services, business, currency="USD")
    path = _path(services, business, inv)
    assert "paypal.com" in (await client.get(path)).headers["location"]  # dollars: PayPal before Razorpay
    assert "rzp.io" in (await client.get(path + "?via=razorpay")).headers["location"]
    providers.orders["ORDER0"]["status"] = "APPROVED"  # approved, then the tab was closed
    await _age(services, business, Checkout, timedelta(minutes=10))
    await collect.check_checkouts(services, utcnow())
    await _work(services)
    [payment] = await _rows(services, business, Payment)
    assert (payment.provider, payment.external_id, payment.amount_minor) == ("paypal", "CAPORDER0", 50_000)
    assert await _balance(services, business, books.FEES) == 150
    assert providers.links["plink_0"]["status"] == "cancelled", "the other page stopped working"


async def test_paypal_is_never_charged_for_an_invoice_paid_another_way(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _paypal(founder, business)
    inv = await _invoice(services, business, currency="EUR", email="ann@example.com")
    res = await client.get(_path(services, business, inv))
    providers.orders["ORDER0"]["status"] = "APPROVED"
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        biz = await s.get(Business, uuid.UUID(business["id"]))
        assert biz is not None
        await fin.apply_payment(
            s, biz, payment_id=uuid.uuid4(), contact_id=inv.contact_id, amount_minor=50_000, currency="EUR", cause={}
        )
    back = providers.orders["ORDER0"]["payment_source"]["paypal"]["experience_context"]["return_url"]
    res = await client.get(back.replace(services.settings.base_url, "") + "&token=ORDER0&PayerID=X")
    assert res.status_code == 303
    assert providers.calls("POST", r"/v2/checkout/orders/\w+/capture") == []
    assert await _rows(services, business, Payment) == []


async def test_paypal_events_are_checked_with_paypal(
    services: Services,
    client: httpx.AsyncClient,
    founder: Any,
    business: dict[str, Any],
    providers: FakeProviders,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services.settings, "base_url", "https://app.example.com")
    shown = await _paypal(founder, business)
    assert shown["settings"]["webhook_id"] == "WH-1" and shown["last_error"] is None
    [made] = providers.calls("POST", "/v1/notifications/webhooks")
    assert made["url"] == f"https://app.example.com/webhooks/paypal/{business['slug']}"
    inv = await _invoice(services, business, currency="USD")
    await client.get(_path(services, business, inv))
    providers.orders["ORDER0"]["status"] = "APPROVED"
    raw = b'{"id" :  "E1", "event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": "ORDER0"}}'
    names = ("auth-algo", "cert-url", "transmission-id", "transmission-time")
    headers = {f"paypal-{n}": "x" for n in names} | {"paypal-transmission-sig": "bad"}
    hook = f"/webhooks/paypal/{business['slug']}"
    assert (await client.post(hook, content=raw, headers=headers)).status_code == 401
    assert (await client.post(hook, content=b'{"a":1},"x":{', headers=headers)).status_code == 400
    ok = await client.post(hook, content=raw, headers={**headers, "paypal-transmission-sig": "good"})
    assert ok.json() == {"checkout": "paid"}
    await _work(services)
    assert [i.status for i in await _rows(services, business, Invoice)] == ["paid"]


def test_paypal_amounts() -> None:
    assert (paypal_value(123_45, "USD"), paypal_value(500, "JPY"), paypal_value(90_000, "HUF")) == (
        "123.45",
        "500",
        "900",
    )


async def test_when_nobody_can_take_it_the_owner_hears_once(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _razorpay(founder, business)
    inv = await _invoice(services, business, currency="USD")
    providers.down.add("razorpay")
    for _ in range(2):
        res = await client.get(_path(services, business, inv))
        assert res.status_code == 303 and "error=unavailable" in res.headers["location"]
    [note] = await _rows(services, business, Notification, Notification.kind == "payments.broken")
    assert "International payments are not enabled" in note.body


# ------------------------------------------------------------------ refunds


async def _approve(services: Services, founder: Any, business: dict[str, Any], action: str) -> Decision:
    [card] = await _rows(services, business, Decision, Decision.action_type == action, Decision.status == "pending")
    res = await founder.post(url(business, f"/decisions/{card.id}/approve"), json={})
    assert res.status_code == 200, res.text
    await _work(services)
    return card


async def test_a_credit_note_refund_goes_back_the_way_it_came(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _razorpay(founder, business, webhook_secret="chosen-secret")
    inv = await _invoice(services, business, email="ann@example.com")
    await client.get(_path(services, business, inv))
    providers.pay_link("plink_0", "pay_3")
    back = providers.links["plink_0"]["callback_url"].replace(services.settings.base_url, "")
    await client.get(back)
    await _work(services)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        biz = await s.get(Business, uuid.UUID(business["id"]))
        assert biz is not None
        await selling.propose_credit(s, biz, invoice_id=inv.id, amount_minor=20_000, reason="One cake was late")
    await _approve(services, founder, business, "finance.issue_credit_note")
    card = await _approve(services, founder, business, "finance.pay_bill")
    assert "through Razorpay" in (card.why_now or "")
    [sent] = providers.calls("POST", r"/payments/pay_3/refund")
    assert sent["amount"] == 20_000
    assert [b.status for b in await _rows(services, business, Bill)] == ["paid"]
    cash = await _balance(services, business, books.CASH)
    assert cash == 30_000

    event = {"event": "refund.processed", "payload": {"refund": {"entity": {"id": "x", "payment_id": "pay_3"}}}}
    res = await client.post(f"/webhooks/razorpay/{business['slug']}", **_signed(event, "chosen-secret"))
    assert res.json() == {"refunds": 0}, "Razorpay's own event about it changes nothing"
    await _work(services)
    assert await _balance(services, business, books.CASH) == cash
    refund = next(p for p in await _rows(services, business, Payment) if p.kind == "refund")
    assert refund.amount_minor == -20_000 and refund.contact_id == inv.contact_id


async def test_a_refund_made_in_the_dashboard_comes_out_of_the_books(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _razorpay(founder, business, webhook_secret="chosen-secret")
    inv = await _invoice(services, business)
    await client.get(_path(services, business, inv))
    providers.pay_link("plink_0", "pay_4")
    await client.get(providers.links["plink_0"]["callback_url"].replace(services.settings.base_url, ""))
    await _work(services)
    for part in (10_000, 5_000):  # twice, in parts
        providers.give_back("pay_4", part, key=f"dash{part}")
        event = {"event": "refund.processed", "payload": {"refund": {"entity": {"payment_id": "pay_4"}}}}
        await client.post(f"/webhooks/razorpay/{business['slug']}", **_signed(event, "chosen-secret"))
    await _work(services)
    assert await _balance(services, business, books.CASH) == 35_000
    assert await _balance(services, business, books.REVENUE) == 35_000


# ------------------------------------------------------------------ subscriptions


async def _plan(services: Services, business: dict[str, Any], currency: str = "INR") -> tuple[uuid.UUID, str]:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        plan = Plan(business_id=bid, name="Bread box", amount_minor=99_900, currency=currency, interval="month")
        s.add(plan)
        await s.flush()
        return plan.id, subscribe_url(services, bid, plan.id).replace(services.settings.base_url, "")


async def test_razorpay_subscriptions_from_link_to_cancelling(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _razorpay(founder, business)
    plan_id, path = await _plan(services, business)
    for n in range(2):
        assert (await client.get(path)).headers["location"] == f"https://rzp.io/i/sub_{n}"
    assert len(providers.calls("POST", "/plans")) == 1, "the plan is made at Razorpay once"
    assert (await founder.get(url(business, "/finance/subscriptions"))).json()["items"] == [], "nobody has paid yet"

    providers.subs["sub_0"] |= {"status": "active", "current_end": int(utcnow().timestamp()) + 86_400 * 30}
    providers.bills["sub_0"] = [{"id": "inv_r1", "status": "paid", "payment_id": "pay_s1"}]
    providers.payments["pay_s1"] = {
        "id": "pay_s1", "amount": 99_900, "currency": "INR", "email": "sub@example.com", "created_at": 1_797_000_000,
    }  # fmt: skip
    from projectx.modules.finance.payments import check_subscriptions

    await _age(services, business, CustomerSubscription, timedelta(days=4))
    await check_subscriptions(services, utcnow())
    await _work(services)
    [sub] = await _rows(services, business, CustomerSubscription)  # the abandoned one is gone
    assert (sub.status, sub.plan_id, sub.external_id) == ("active", plan_id, "sub_0") and sub.contact_id is not None
    [payment] = await _rows(services, business, Payment)
    assert (payment.kind, payment.amount_minor) == ("subscription", 99_900)

    res = await founder.post(url(business, f"/finance/subscriptions/{sub.id}/cancel"))
    assert res.json()["status"] == "canceled" and providers.subs["sub_0"]["status"] == "cancelled"


async def test_stripe_names_the_subscription_after_the_checkout(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    mock = providers.mock
    mock.get(f"{ST}/balance").mock(return_value=httpx.Response(200, json={}))
    values = {"secret_key": "sk_test_1"}
    assert (await founder.put(url(business, "/integrations/stripe"), json={"values": values})).status_code == 200
    _, path = await _plan(services, business, "USD")
    page = {"id": "cs_1", "url": "https://checkout.stripe.com/c/cs_1"}
    made = mock.post(f"{ST}/checkout/sessions").mock(return_value=httpx.Response(200, json=page))
    await client.get(path)
    session = mock.get(f"{ST}/checkout/sessions/cs_1").mock(return_value=httpx.Response(200, json={"status": "open"}))
    back = httpx.QueryParams(made.calls[0].request.content.decode())["success_url"]
    back = back.replace(services.settings.base_url, "")
    assert "pending=1" in (await client.get(back)).headers["location"]
    session.mock(return_value=httpx.Response(200, json={"status": "complete", "subscription": "sub_s1"}))
    ends = int(utcnow().timestamp()) + 86_400 * 30
    body = {"id": "sub_s1", "status": "active", "items": {"data": [{"current_period_end": ends}]}}
    mock.get(f"{ST}/subscriptions/sub_s1").mock(return_value=httpx.Response(200, json=body))
    bill = {"id": "in_1", "amount_paid": 99_900, "currency": "usd", "customer_email": "sub@example.com"}
    mock.get(f"{ST}/invoices").mock(return_value=httpx.Response(200, json={"data": [bill]}))
    assert "pending" not in (await client.get(back)).headers["location"]
    [sub] = await _rows(services, business, CustomerSubscription)
    assert (sub.external_id, sub.status) == ("sub_s1", "active") and sub.current_period_end is not None


def test_stripes_new_invoice_shape() -> None:
    old = {"subscription": "sub_1", "subscription_details": {"metadata": {"plan_id": "p"}}}
    new = {"parent": {"subscription_details": {"subscription": "sub_1", "metadata": {"plan_id": "p"}}}}
    assert stripe_subscription_of(old) == stripe_subscription_of(new) == ("sub_1", "p")
    assert stripe_subscription_of({}) == (None, None)


async def test_stripe_events_switch_themselves_on(
    services: Services,
    founder: Any,
    business: dict[str, Any],
    providers: FakeProviders,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services.settings, "base_url", "https://app.example.com")
    mock, hook = providers.mock, f"https://app.example.com/webhooks/stripe/{business['slug']}"
    mock.get(f"{ST}/balance").mock(return_value=httpx.Response(200, json={}))
    listed = {"data": [{"id": "we_old", "url": hook}, {"id": "we_theirs", "url": "https://shop.example"}]}
    mock.get(f"{ST}/webhook_endpoints").mock(return_value=httpx.Response(200, json=listed))
    gone = mock.delete(f"{ST}/webhook_endpoints/we_old").mock(return_value=httpx.Response(200, json={}))
    made = mock.post(f"{ST}/webhook_endpoints").mock(return_value=httpx.Response(200, json={"secret": "whsec_new"}))
    values = {"secret_key": "sk_test_1"}
    assert (await founder.put(url(business, "/integrations/stripe"), json={"values": values})).status_code == 200
    assert gone.called and "customer.subscription.deleted" in made.calls[0].request.content.decode()
    from projectx.spine.integrations.service import resolve

    creds = await resolve(services, uuid.UUID(business["id"]), "stripe")
    assert creds.secrets["webhook_secret"] == "whsec_new"

    made.mock(return_value=httpx.Response(403, json={"error": {"message": "This key can't do that"}}))
    res = await founder.put(url(business, "/integrations/stripe"), json={"values": values})
    assert res.status_code == 200 and "checked every few minutes" in res.json()["last_error"]


# ------------------------------------------------------------------ the rest


async def test_a_payout_on_the_bank_statement_is_recognised(
    services: Services, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    bid = uuid.UUID(business["id"])
    await _razorpay(founder, business)
    providers.settlement = {"id": "setl_1", "amount": 48_820, "status": "processed", "created_at": 1_797_400_000}
    async with services.db.tenant(bid) as s:
        account = BankAccount(business_id=bid, name="Main", currency="INR", provider="statement")
        s.add(account)
        await s.flush()
        day = date(2026, 12, 17)
        assert await bank.add_lines(s, bid, account, [Line("l1", day, 48_820, "NEFT RAZORPAY SOFTWARE")]) == 1
    assert await bank.match_all(services, bid) == {"matched": 1, "unmatched": 0}
    [line] = await _rows(services, business, BankTransaction)
    assert (line.matched_type, line.matched_id) == ("payout", "setl_1")
    assert await _balance(services, business, books.CASH) == 0, "its payments were booked one by one already"


async def test_every_invoice_says_how_to_pay(
    services: Services, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    bid = uuid.UUID(business["id"])

    async def send() -> tuple[Decision, str]:
        async with services.db.tenant(bid) as s:
            biz = await s.get(Business, bid)
            assert biz is not None
            contact = Contact(business_id=bid, email=f"{uuid.uuid4().hex[:6]}@example.com", stage="customer")
            s.add(contact)
            await s.flush()
            inv, _ = await fin.create_invoice(
                s, biz, source_key=uuid.uuid4().hex, contact_id=contact.id, currency="USD",
                lines=[{"description": "Cake", "unit_minor": 5_000}],
            )  # fmt: skip
            await fin.propose_send(s, biz, inv, why="Test.")
        card = await _approve(services, founder, business, "finance.send_invoice")
        mail = next(m for m in reversed(services.sent_emails) if m["to"] == contact.email)  # type: ignore[attr-defined]
        return card, mail["text"]

    card, sent = await send()
    assert "doesn't say how to pay" in (card.why_now or "") and "Pay" not in sent.split("Total due")[1]
    details = "Cafe Ltd, IBAN DE00 1234\nUPI: cafe@bank"
    assert (await founder.put(url(business, "/finance/settings"), json={"payment_details": details})).json()[
        "payment_details"
    ] == details
    await _razorpay(founder, business)
    await _paypal(founder, business)
    card, sent = await send()
    assert "how to pay" not in (card.why_now or "")
    assert re.search(r"Pay online: \S+/pay/\S+\nOr with Razorpay: \S+via=razorpay\nOr pay by transfer", sent), sent
    assert details in sent


async def test_a_dispute_reaches_the_owner_with_its_deadline(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _razorpay(founder, business, webhook_secret="chosen-secret")
    due = int((utcnow() + timedelta(days=7)).timestamp())
    dispute = {"id": "disp_1", "amount": 50_000, "currency": "INR", "respond_by": due, "payment_id": "pay_9"}
    event = {"event": "payment.dispute.created", "payload": {"dispute": {"entity": dispute}}}
    for _ in range(2):
        await client.post(f"/webhooks/razorpay/{business['slug']}", **_signed(event, "chosen-secret"))
    [note] = await _rows(services, business, Notification, Notification.kind == "payments.dispute")
    assert "Answer by" in note.body and note.level == "critical"
    assert json.dumps(note.title)


async def test_a_checkout_nobody_finishes_ends(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], providers: FakeProviders
) -> None:
    await _paypal(founder, business)
    inv = await _invoice(services, business, currency="USD")
    await client.get(_path(services, business, inv))
    [row] = await _rows(services, business, Checkout)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        live = await s.get(Checkout, row.id)
        assert live is not None
        live.expires_at = utcnow() - timedelta(minutes=1)
    assert await collect.settle(services, uuid.UUID(business["id"]), row.id) == "closed"
    [row] = await _rows(services, business, Checkout)
    assert row.next_check_at is None
