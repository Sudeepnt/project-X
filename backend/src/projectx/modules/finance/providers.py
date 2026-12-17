"""The payment providers a business can be paid through: Stripe, Razorpay and PayPal, behind one shape.

Each is the business's own account, so the money lands there and never with us. A provider can open a checkout for an
invoice, say what came in on it, give money back, run a subscription, and list its payouts to the bank. Every answer is
read from the provider itself, so nothing depends on a webhook arriving.

Formats: Stripe (docs.stripe.com), Razorpay (razorpay.com/docs/api) and PayPal's published API definitions
(github.com/paypal/paypal-rest-api-specifications), read on 2026-12-17.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from projectx.kernel.errors import ExternalServiceError, NotConfigured, ValidationFailed
from projectx.kernel.money import Money, exponent
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.integrations import paypal
from projectx.spine.integrations.answers import answer
from projectx.spine.integrations.service import Resolved, resolve
from projectx.spine.integrations.stripe import StripeFor


@dataclass(frozen=True)
class Order:
    key: str  # our checkout's id: also makes repeating the call safe
    amount_minor: int
    currency: str
    title: str
    business_name: str
    invoice_id: str
    email: str | None
    name: str | None
    return_url: str
    cancel_url: str


@dataclass(frozen=True)
class SubscriptionOrder:
    key: str
    plan_id: str
    plan_name: str
    amount_minor: int
    currency: str
    interval: str  # month | year
    business_name: str
    return_url: str
    cancel_url: str
    provider_plan: str | None  # the plan's id at the provider, when it was made before


@dataclass(frozen=True)
class Opened:
    external_id: str
    url: str
    expires_at: datetime | None = None
    provider_plan: str | None = None


@dataclass(frozen=True)
class Received:
    external_id: str  # the payment's id at the provider: the same one everywhere, so it's never counted twice
    amount_minor: int
    currency: str
    paid_at: datetime | None = None
    email: str | None = None
    name: str | None = None
    fee_minor: int | None = None


@dataclass(frozen=True)
class State:
    status: str  # open | paid | closed
    received: tuple[Received, ...] = ()


@dataclass(frozen=True)
class Refund:
    external_id: str
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class SubscriptionState:
    status: str  # pending | trialing | active | past_due | paused | canceled
    period_end: datetime | None = None
    email: str | None = None
    received: tuple[Received, ...] = ()
    external_id: str | None = None  # its name from now on, when that differs from the one asked about
    plan_id: str | None = None  # our plan, when the provider carries it


@dataclass(frozen=True)
class Payout:
    external_id: str
    amount_minor: int
    currency: str
    arrives_on: date


def _when(unix: Any) -> datetime | None:
    return datetime.fromtimestamp(int(unix), UTC) if unix else None


def _iso(text: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")) if text else None
    except ValueError:
        return None


class Provider(ABC):
    key: str
    title: str

    def __init__(self, services: Services, creds: Resolved) -> None:
        self.services, self.creds = services, creds

    def takes(self, amount_minor: int, currency: str) -> bool:
        return amount_minor > 0

    @abstractmethod
    async def open(self, order: Order) -> Opened: ...

    @abstractmethod
    async def look(self, external_id: str, *, may_take: bool = True) -> State:
        """What came in. `may_take`: the invoice still wants this money (PayPal waits for us to take it)."""

    async def close(self, external_id: str) -> None:
        """Make an unpaid checkout unusable, where the provider can."""
        return None

    @abstractmethod
    async def refund(self, payment_id: str, amount_minor: int, currency: str, *, key: str) -> Refund: ...

    @abstractmethod
    async def refunds(self, payment_id: str, checkout_id: str | None) -> list[Refund]: ...

    async def fee(self, payment_id: str) -> int | None:
        """What the provider kept, in the payment's own currency, when it can say."""
        return None

    @abstractmethod
    async def open_subscription(self, order: SubscriptionOrder) -> Opened: ...

    @abstractmethod
    async def look_subscription(self, external_id: str) -> SubscriptionState: ...

    @abstractmethod
    async def cancel_subscription(self, external_id: str) -> None: ...

    async def payouts(self, since: date) -> list[Payout]:
        return []


# ---------------------------------------------------------------- Stripe


class Stripe(Provider):
    key, title = "stripe", "Stripe"

    def __init__(self, services: Services, creds: Resolved) -> None:
        super().__init__(services, creds)
        self.call = StripeFor(services, creds)

    async def open(self, order: Order) -> Opened:
        fee = order.amount_minor * self.call.fee_bp // 10000
        made = await self.call(
            "POST",
            "/checkout/sessions",
            {
                "mode": "payment",
                "line_items": [
                    {
                        "quantity": 1,
                        "price_data": {
                            "currency": order.currency.lower(),
                            "unit_amount": order.amount_minor,
                            "product_data": {"name": order.title},
                        },
                    }
                ],
                "customer_email": order.email,
                "metadata": {"invoice_id": order.invoice_id},
                "payment_intent_data": {
                    "metadata": {"invoice_id": order.invoice_id},
                    "application_fee_amount": fee or None,
                },
                "success_url": order.return_url,
                "cancel_url": order.cancel_url,
            },
            idempotency_key=f"pay:{order.key}",
        )
        return Opened(
            str(made["id"]), str(made["url"]), _when(made.get("expires_at")) or utcnow() + timedelta(hours=23)
        )

    async def look(self, external_id: str, *, may_take: bool = True) -> State:
        found = await self.call(
            "GET",
            f"/checkout/sessions/{external_id}",
            {"expand": ["payment_intent.latest_charge.balance_transaction"]},
        )
        if found.get("payment_status") == "paid":
            return State("paid", (self.received(found),))
        return State("closed" if found.get("status") == "expired" else "open")

    @staticmethod
    def received(session: dict[str, Any]) -> Received:
        intent = session.get("payment_intent")
        person = session.get("customer_details") or {}
        currency = str(session.get("currency") or "").upper()
        fee = None
        if isinstance(intent, dict):
            fee = Stripe._fee_of(intent, currency)
            intent = intent.get("id")
        return Received(
            str(intent or session["id"]),
            int(session.get("amount_total") or 0),
            currency,
            email=person.get("email"),
            name=person.get("name"),
            fee_minor=fee,
        )

    @staticmethod
    def _fee_of(intent: dict[str, Any], currency: str) -> int | None:
        charge = intent.get("latest_charge")
        line = charge.get("balance_transaction") if isinstance(charge, dict) else None
        if isinstance(line, dict) and str(line.get("currency", "")).upper() == currency:
            return int(line.get("fee") or 0)
        return None  # settled in another currency, or not settled yet

    async def fee(self, payment_id: str) -> int | None:
        if not payment_id.startswith("pi_"):
            return None
        intent = await self.call(
            "GET", f"/payment_intents/{payment_id}", {"expand": ["latest_charge.balance_transaction"]}
        )
        return self._fee_of(intent, str(intent.get("currency", "")).upper())

    async def close(self, external_id: str) -> None:
        await self.call("POST", f"/checkout/sessions/{external_id}/expire")

    async def refund(self, payment_id: str, amount_minor: int, currency: str, *, key: str) -> Refund:
        if not payment_id.startswith("pi_"):
            raise ValidationFailed("This payment has to be refunded in Stripe itself")
        made = await self.call(
            "POST", "/refunds", {"payment_intent": payment_id, "amount": amount_minor}, idempotency_key=key
        )
        if made.get("status") in ("failed", "canceled"):
            raise ExternalServiceError(f"Stripe couldn't refund it: {made.get('failure_reason') or 'no reason given'}")
        return Refund(str(made["id"]), int(made["amount"]), str(made["currency"]).upper())

    async def refunds(self, payment_id: str, checkout_id: str | None) -> list[Refund]:
        found = await self.call("GET", "/refunds", {"payment_intent": payment_id, "limit": 100})
        return [
            Refund(str(r["id"]), int(r["amount"]), str(r["currency"]).upper())
            for r in found.get("data", [])
            if r.get("status") not in ("failed", "canceled")
        ]

    async def open_subscription(self, order: SubscriptionOrder) -> Opened:
        made = await self.call(
            "POST",
            "/checkout/sessions",
            {
                "mode": "subscription",
                "line_items": [
                    {
                        "quantity": 1,
                        "price_data": {
                            "currency": order.currency.lower(),
                            "unit_amount": order.amount_minor,
                            "recurring": {"interval": order.interval},
                            "product_data": {"name": order.plan_name},
                        },
                    }
                ],
                "metadata": {"plan_id": order.plan_id},
                "subscription_data": {
                    "metadata": {"plan_id": order.plan_id},
                    "application_fee_percent": (self.call.fee_bp / 100) or None,
                },
                "success_url": order.return_url,
                "cancel_url": order.cancel_url,
            },
            idempotency_key=f"sub:{order.key}",
        )
        return Opened(str(made["id"]), str(made["url"]))

    async def look_subscription(self, external_id: str) -> SubscriptionState:
        if external_id.startswith("cs_"):  # the checkout, until it is paid and the subscription has a name
            session = await self.call("GET", f"/checkout/sessions/{external_id}")
            if not session.get("subscription"):
                return SubscriptionState("canceled" if session.get("status") == "expired" else "pending")
            external_id = str(session["subscription"])
        sub = await self.call("GET", f"/subscriptions/{external_id}")
        paid = await self.call("GET", "/invoices", {"subscription": external_id, "status": "paid", "limit": 12})
        return SubscriptionState(
            stripe_status(str(sub.get("status", "active"))),
            stripe_period_end(sub),
            external_id=external_id,
            plan_id=(sub.get("metadata") or {}).get("plan_id"),
            received=tuple(
                Received(
                    str(i["id"]),
                    int(i["amount_paid"]),
                    str(i["currency"]).upper(),
                    _when((i.get("status_transitions") or {}).get("paid_at")),
                    i.get("customer_email"),
                )
                for i in paid.get("data", [])
                if i.get("amount_paid")
            ),
        )

    async def cancel_subscription(self, external_id: str) -> None:
        await self.call("DELETE", f"/subscriptions/{external_id}")

    async def payouts(self, since: date) -> list[Payout]:
        start = int(datetime(since.year, since.month, since.day, tzinfo=UTC).timestamp())
        found = await self.call("GET", "/payouts", {"arrival_date": {"gte": start}, "limit": 100})
        return [
            Payout(
                str(p["id"]),
                int(p["amount"]),
                str(p["currency"]).upper(),
                datetime.fromtimestamp(int(p["arrival_date"]), UTC).date(),
            )
            for p in found.get("data", [])
            if p.get("status") in ("paid", "in_transit") and int(p["amount"]) > 0
        ]


def stripe_status(status: str) -> str:
    return {"unpaid": "past_due", "incomplete": "pending", "incomplete_expired": "canceled"}.get(status, status)


def stripe_period_end(obj: dict[str, Any]) -> datetime | None:
    """The end of the paid period. Since Stripe's 2025-03-31 version it sits on the subscription's items."""
    items = (obj.get("items") or {}).get("data") or [{}]
    lines = (obj.get("lines") or {}).get("data") or [{}]
    return _when(
        obj.get("current_period_end") or items[0].get("current_period_end") or (lines[0].get("period") or {}).get("end")
    )


def stripe_subscription_of(invoice: dict[str, Any]) -> tuple[str | None, str | None]:
    """(subscription id, our plan id) of a Stripe invoice, in both the old and the 2025-03-31+ shape."""
    parent = (invoice.get("parent") or {}).get("subscription_details") or {}
    details = invoice.get("subscription_details") or parent
    plan = (details.get("metadata") or {}).get("plan_id") or (invoice.get("metadata") or {}).get("plan_id")
    sub = invoice.get("subscription") or parent.get("subscription")
    return (str(sub) if sub else None), (str(plan) if plan else None)


# ---------------------------------------------------------------- Razorpay

RAZORPAY = "https://api.razorpay.com/v1"
LINK_DAYS = 14


class Razorpay(Provider):
    key, title = "razorpay", "Razorpay"

    async def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, *, headers: dict[str, str] | None = None
    ) -> dict[str, Any]:
        res = await self.services.http.request(
            method,
            f"{RAZORPAY}{path}",
            json=body if method != "GET" else None,
            params=body if method == "GET" else None,
            auth=(str(self.creds.settings.get("key_id") or ""), str(self.creds.secrets.get("key_secret") or "")),
            headers=headers,
        )
        return answer("Razorpay", res, lambda b: (b.get("error") or {}).get("description"))

    def takes(self, amount_minor: int, currency: str) -> bool:
        if exponent(currency) == 3 and amount_minor % 10:
            return False  # Razorpay takes three-decimal currencies only to the second decimal
        return amount_minor >= 100 or currency != "INR"  # nothing under one rupee

    async def open(self, order: Order) -> Opened:
        expires = utcnow() + timedelta(days=LINK_DAYS)
        made = await self.call(
            "POST",
            "/payment_links",
            {
                "amount": order.amount_minor,
                "currency": order.currency,
                "accept_partial": False,
                "description": f"{order.title}, {order.business_name}"[:2000],
                "reference_id": order.key[:40],
                "expire_by": int(expires.timestamp()),
                "customer": {k: v for k, v in (("name", order.name), ("email", order.email)) if v},
                "notify": {"sms": False, "email": False},
                "reminder_enable": False,  # our own reminders go out already
                "notes": {"invoice_id": order.invoice_id},
                "callback_url": order.return_url,
                "callback_method": "get",
            },
        )
        return Opened(str(made["id"]), str(made["short_url"]), expires)

    async def look(self, external_id: str, *, may_take: bool = True) -> State:
        link = await self.call("GET", f"/payment_links/{external_id}")
        paid = [p for p in link.get("payments") or [] if p.get("status") == "captured"]
        if paid:
            got = [self.received(await self.call("GET", f"/payments/{p['payment_id']}")) for p in paid]
            return State("paid", tuple(got))
        return State("closed" if link.get("status") in ("expired", "cancelled") else "open")

    @staticmethod
    def received(payment: dict[str, Any]) -> Received:
        email = payment.get("email")
        return Received(
            str(payment["id"]),
            int(payment["amount"]),
            str(payment["currency"]).upper(),
            _when(payment.get("created_at")),
            None if email == "void@razorpay.com" else email,  # what Razorpay fills in when the payer gave none
            fee_minor=int(payment["fee"]) if payment.get("fee") and not payment.get("international") else None,
        )

    async def close(self, external_id: str) -> None:
        await self.call("POST", f"/payment_links/{external_id}/cancel")

    async def refund(self, payment_id: str, amount_minor: int, currency: str, *, key: str) -> Refund:
        made = await self.call(
            "POST",
            f"/payments/{payment_id}/refund",
            {"amount": amount_minor, "speed": "normal"},
            headers={"X-Refund-Idempotency": key},
        )
        if made.get("status") == "failed":
            raise ExternalServiceError("Razorpay couldn't refund it")
        return Refund(str(made["id"]), int(made["amount"]), str(made["currency"]).upper())

    async def refunds(self, payment_id: str, checkout_id: str | None) -> list[Refund]:
        found = await self.call("GET", f"/payments/{payment_id}/refunds", {"count": 100})
        return [
            Refund(str(r["id"]), int(r["amount"]), str(r["currency"]).upper())
            for r in found.get("items", [])
            if r.get("status") != "failed"
        ]

    async def open_subscription(self, order: SubscriptionOrder) -> Opened:
        plan = order.provider_plan
        if plan is None:
            made = await self.call(
                "POST",
                "/plans",
                {
                    "period": "yearly" if order.interval == "year" else "monthly",
                    "interval": 1,
                    "item": {"name": order.plan_name, "amount": order.amount_minor, "currency": order.currency},
                    "notes": {"plan_id": order.plan_id},
                },
            )
            plan = str(made["id"])
        expires = utcnow() + timedelta(days=2)
        sub = await self.call(
            "POST",
            "/subscriptions",
            {
                "plan_id": plan,
                "total_count": 10 if order.interval == "year" else 120,  # Razorpay wants an end: ten years
                "customer_notify": True,
                "expire_by": int(expires.timestamp()),
                "notes": {"plan_id": order.plan_id},
            },
        )
        return Opened(str(sub["id"]), str(sub["short_url"]), expires, plan)

    async def look_subscription(self, external_id: str) -> SubscriptionState:
        sub = await self.call("GET", f"/subscriptions/{external_id}")
        bills = await self.call("GET", "/invoices", {"subscription_id": external_id, "count": 24})
        paid = [
            self.received(await self.call("GET", f"/payments/{i['payment_id']}"))
            for i in bills.get("items", [])[:12]
            if i.get("status") == "paid" and i.get("payment_id")
        ]
        return SubscriptionState(
            razorpay_status(str(sub.get("status", ""))),
            _when(sub.get("current_end")),
            next((p.email for p in paid if p.email), None),
            tuple(paid),
            plan_id=(sub.get("notes") or {}).get("plan_id") if isinstance(sub.get("notes"), dict) else None,
        )

    async def cancel_subscription(self, external_id: str) -> None:
        await self.call("POST", f"/subscriptions/{external_id}/cancel", {"cancel_at_cycle_end": False})

    async def payouts(self, since: date) -> list[Payout]:
        start = int(datetime(since.year, since.month, since.day, tzinfo=UTC).timestamp())
        found = await self.call("GET", "/settlements", {"from": start, "count": 100})
        return [
            Payout(str(s["id"]), int(s["amount"]), str(s.get("currency") or "INR").upper(), day.date())
            for s in found.get("items", [])
            if s.get("status") == "processed" and (day := _when(s.get("created_at"))) is not None
        ]


def razorpay_status(status: str) -> str:
    return {
        "created": "pending",
        "authenticated": "pending",
        "active": "active",
        "pending": "past_due",
        "halted": "past_due",
        "paused": "paused",
        "resumed": "active",
    }.get(status, "canceled")  # cancelled, completed, expired


# ---------------------------------------------------------------- PayPal

PAYPAL_CURRENCIES = frozenset(
    [
        "AUD",
        "BRL",
        "CAD",
        "CNY",
        "CZK",
        "DKK",
        "EUR",
        "HKD",
        "HUF",
        "ILS",
        "JPY",
        "MYR",
        "MXN",
        "TWD",
        "NZD",
        "NOK",
        "PHP",
        "PLN",
        "GBP",
        "SGD",
        "SEK",
        "CHF",
        "THB",
        "USD",
    ]
)
PAYPAL_WHOLE = frozenset({"HUF", "JPY", "TWD"})  # PayPal takes no decimals in these


def paypal_value(amount_minor: int, currency: str) -> str:
    major = Money(amount_minor, currency).major
    return f"{major:.0f}" if currency in PAYPAL_WHOLE else f"{major:.{exponent(currency)}f}"


class PayPal(Provider):
    key, title = "paypal", "PayPal"

    async def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, *, key: str | None = None
    ) -> dict[str, Any]:
        return await paypal.call(
            self.services.http, {**self.creds.settings, **self.creds.secrets}, method, path, body, key=key
        )

    def takes(self, amount_minor: int, currency: str) -> bool:
        if currency not in PAYPAL_CURRENCIES or amount_minor <= 0:
            return False
        return currency not in PAYPAL_WHOLE or amount_minor % (10 ** exponent(currency)) == 0

    async def open(self, order: Order) -> Opened:
        made = await self.call(
            "POST",
            "/v2/checkout/orders",
            {
                "intent": "CAPTURE",
                "purchase_units": [
                    {
                        "amount": {
                            "currency_code": order.currency,
                            "value": paypal_value(order.amount_minor, order.currency),
                        },
                        "description": order.title[:127],
                        "custom_id": order.invoice_id,
                    }
                ],
                "payment_source": {
                    "paypal": {
                        "experience_context": {
                            "brand_name": order.business_name[:127],
                            "shipping_preference": "NO_SHIPPING",
                            "user_action": "PAY_NOW",
                            "return_url": order.return_url,
                            "cancel_url": order.cancel_url,
                        }
                    }
                },
            },
            key=f"order-{order.key}",
        )
        return Opened(str(made["id"]), _link(made, "payer-action", "approve"), utcnow() + timedelta(hours=3))

    async def look(self, external_id: str, *, may_take: bool = True) -> State:
        order = await self.call("GET", f"/v2/checkout/orders/{external_id}")
        if order.get("status") == "APPROVED":
            if not may_take:
                return State("closed")  # already paid another way: the approval lapses and nothing is charged
            try:
                order = await self.call(
                    "POST", f"/v2/checkout/orders/{external_id}/capture", {}, key=f"cap-{external_id}"
                )
            except ExternalServiceError as exc:
                if "ORDER_ALREADY_CAPTURED" not in exc.detail:
                    raise
                order = await self.call("GET", f"/v2/checkout/orders/{external_id}")
        captures = [
            c for unit in order.get("purchase_units", []) for c in (unit.get("payments") or {}).get("captures", [])
        ]
        payer = (order.get("payment_source") or {}).get("paypal") or {}
        name = payer.get("name") or {}
        got = tuple(
            Received(
                str(c["id"]),
                paypal_minor(c["amount"]),
                str(c["amount"]["currency_code"]),
                _iso(c.get("create_time")),
                payer.get("email_address"),
                " ".join(p for p in (name.get("given_name"), name.get("surname")) if p) or None,
                _fee_in((c.get("seller_receivable_breakdown") or {}).get("paypal_fee"), c["amount"]["currency_code"]),
            )
            for c in captures
            if c.get("status") in ("COMPLETED", "PARTIALLY_REFUNDED", "REFUNDED")
        )
        if got:
            return State("paid", got)
        declined = captures and all(c.get("status") in ("DECLINED", "FAILED") for c in captures)
        return State("closed" if order.get("status") == "VOIDED" or declined else "open")

    async def refund(self, payment_id: str, amount_minor: int, currency: str, *, key: str) -> Refund:
        made = await self.call(
            "POST",
            f"/v2/payments/captures/{payment_id}/refund",
            {"amount": {"currency_code": currency, "value": paypal_value(amount_minor, currency)}},
            key=key,
        )
        if made.get("status") in ("FAILED", "CANCELLED"):
            raise ExternalServiceError("PayPal couldn't refund it")
        return Refund(str(made["id"]), amount_minor, currency)

    async def refunds(self, payment_id: str, checkout_id: str | None) -> list[Refund]:
        if checkout_id is None:
            return []
        order = await self.call("GET", f"/v2/checkout/orders/{checkout_id}")
        return [
            Refund(str(r["id"]), paypal_minor(r["amount"]), str(r["amount"]["currency_code"]))
            for unit in order.get("purchase_units", [])
            for r in (unit.get("payments") or {}).get("refunds", [])
            if r.get("status") in ("COMPLETED", "PENDING")
        ]

    async def open_subscription(self, order: SubscriptionOrder) -> Opened:
        plan = order.provider_plan
        if plan is None:
            product = await self.call(
                "POST",
                "/v1/catalogs/products",
                {"name": order.plan_name[:127], "type": "SERVICE"},
                key=f"p-{order.plan_id}",
            )
            made = await self.call(
                "POST",
                "/v1/billing/plans",
                {
                    "product_id": product["id"],
                    "name": order.plan_name[:127],
                    "billing_cycles": [
                        {
                            "frequency": {"interval_unit": order.interval.upper(), "interval_count": 1},
                            "tenure_type": "REGULAR",
                            "sequence": 1,
                            "total_cycles": 0,  # until someone cancels
                            "pricing_scheme": {
                                "fixed_price": {
                                    "currency_code": order.currency,
                                    "value": paypal_value(order.amount_minor, order.currency),
                                }
                            },
                        }
                    ],
                    "payment_preferences": {"auto_bill_outstanding": True, "payment_failure_threshold": 3},
                },
                key=f"plan-{order.plan_id}",
            )
            plan = str(made["id"])
        sub = await self.call(
            "POST",
            "/v1/billing/subscriptions",
            {
                "plan_id": plan,
                "custom_id": order.plan_id,
                "application_context": {
                    "brand_name": order.business_name[:127],
                    "shipping_preference": "NO_SHIPPING",
                    "user_action": "SUBSCRIBE_NOW",
                    "return_url": order.return_url,
                    "cancel_url": order.cancel_url,
                },
            },
            key=f"sub-{order.key}",
        )
        return Opened(str(sub["id"]), _link(sub, "approve"), utcnow() + timedelta(days=2), plan)

    async def look_subscription(self, external_id: str) -> SubscriptionState:
        sub = await self.call("GET", f"/v1/billing/subscriptions/{external_id}")
        status = {
            "APPROVAL_PENDING": "pending",
            "APPROVED": "pending",
            "ACTIVE": "active",
            "SUSPENDED": "past_due",
        }.get(str(sub.get("status")), "canceled")
        email = (sub.get("subscriber") or {}).get("email_address")
        paid: list[Received] = []
        if status != "pending":
            now = utcnow()
            moves = await self.call(
                "GET",
                f"/v1/billing/subscriptions/{external_id}/transactions",
                {"start_time": _stamp(now - timedelta(days=30)), "end_time": _stamp(now)},
            )
            for t in moves.get("transactions", []):
                amounts = t.get("amount_with_breakdown") or {}
                gross = amounts.get("gross_amount")
                if (
                    t.get("status") in ("COMPLETED", "PARTIALLY_REFUNDED", "REFUNDED")
                    and gross
                    and paypal_minor(gross) > 0
                ):
                    paid.append(
                        Received(
                            str(t["id"]),
                            paypal_minor(gross),
                            str(gross["currency_code"]),
                            _iso(t.get("time")),
                            t.get("payer_email") or email,
                            fee_minor=_fee_in(amounts.get("fee_amount"), gross["currency_code"]),
                        )
                    )
        ends = _iso((sub.get("billing_info") or {}).get("next_billing_time"))
        return SubscriptionState(status, ends, email, tuple(paid), plan_id=sub.get("custom_id"))

    async def cancel_subscription(self, external_id: str) -> None:
        await self.call(
            "POST", f"/v1/billing/subscriptions/{external_id}/cancel", {"reason": "Cancelled by the business"}
        )


def _stamp(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def paypal_minor(amount: dict[str, Any]) -> int:
    return Money.from_major(str(amount["value"]), str(amount["currency_code"])).minor


def _fee_in(amount: dict[str, Any] | None, currency: str) -> int | None:
    return abs(paypal_minor(amount)) if amount and amount.get("currency_code") == currency else None


def _link(body: dict[str, Any], *rels: str) -> str:
    for rel in rels:
        for link in body.get("links", []):
            if link.get("rel") == rel:
                return str(link["href"])
    raise ExternalServiceError("PayPal didn't return a page to pay on")


# ---------------------------------------------------------------- which one

PROVIDERS: dict[str, type[Provider]] = {p.key: p for p in (Stripe, Razorpay, PayPal)}
AT_HOME = {"INR": ("razorpay", "stripe")}  # the rest of the world: cards first, PayPal as the other choice
ELSEWHERE = ("stripe", "paypal", "razorpay")


async def provider_for(services: Services, business_id: uuid.UUID, key: str) -> Provider:
    if key not in PROVIDERS:
        raise NotConfigured(f"{key!r} isn't a payment provider")
    return PROVIDERS[key](services, await resolve(services, business_id, key, purpose="payments"))


async def providers_for(services: Services, business_id: uuid.UUID, amount_minor: int, currency: str) -> list[Provider]:
    """The business's connected providers that can take this amount, best first."""
    found = []
    for key in AT_HOME.get(currency, ELSEWHERE):
        try:
            provider = await provider_for(services, business_id, key)
        except NotConfigured:
            continue
        if provider.takes(amount_minor, currency):
            found.append(provider)
    return found
