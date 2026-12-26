"""Getting paid online: invoice pay links, subscription plans, and the providers' events.

- Every sent invoice carries a lasting pay link (/pay/<token>). Opening it opens a fresh checkout, at the provider that
  suits the currency, for what is still owed; so a link never goes stale and never charges twice for a paid invoice.
- Plans (a name, a price, monthly or yearly) get a subscribe link (/subscribe/<token>).
- Events from Stripe, Razorpay and PayPal are verified, then recorded as payments; Finance's normal flow matches them to
  the invoice and books them. Nothing depends on an event arriving: see `collect` for the checks that find the rest.
Tokens are HMAC-signed ids: unguessable, nothing personal inside, and they expire only when the thing is paid.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import orjson
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import ForeignKey, Index, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel import keys
from projectx.kernel.errors import ExternalServiceError, NotConfigured
from projectx.kernel.time import utcnow
from projectx.modules.finance import collect
from projectx.modules.finance.providers import (
    Razorpay,
    Received,
    Stripe,
    SubscriptionOrder,
    SubscriptionState,
    paypal_minor,
    provider_for,
    providers_for,
    stripe_period_end,
    stripe_status,
    stripe_subscription_of,
)
from projectx.services import Services
from projectx.spine.integrations import paypal
from projectx.spine.integrations import service as integrations
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job, periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.routing.models import RoutingKey
from projectx.spine.tenancy.models import Business

log = logging.getLogger(__name__)


class Plan(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_plans"

    name: Mapped[str] = mapped_column(String(120))
    amount_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    interval: Mapped[str] = mapped_column(String(5), default="month")  # month | year
    active: Mapped[bool] = mapped_column(default=True)
    external: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # the plan's id per provider


class CustomerSubscription(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "fin_subscriptions"
    __table_args__ = (Index("uq_fin_subscriptions_external", "business_id", "provider", "external_id", unique=True),)

    plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fin_plans.id", ondelete="SET NULL"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(20), default="stripe")
    external_id: Mapped[str] = mapped_column(String(120))
    # pending (not paid yet) | trialing | active | past_due | paused | canceled
    status: Mapped[str] = mapped_column(String(20), default="active")
    current_period_end: Mapped[datetime | None]
    next_check_at: Mapped[datetime | None]


class SubscriptionChanged(EventData):
    subscription_id: str
    status: str
    previous: str | None = None


register_event("finance.subscription.changed", "A customer subscription changed status", SubscriptionChanged)


async def _sub_changed(session: Any, business_id: uuid.UUID, sub: CustomerSubscription, previous: str | None) -> None:
    if sub.status in (previous, "pending"):
        return
    await session.flush()
    await append(
        session,
        business_id=business_id,
        type="finance.subscription.changed",
        actor=Actor.system("billing"),
        subject=("subscription", sub.id),
        data={"subscription_id": str(sub.id), "status": sub.status, "previous": previous},
    )


# ---------------------------------------------------------------- signed links


def _sign(secret: str, kind: str, business_id: uuid.UUID, item_id: uuid.UUID) -> str:
    raw = business_id.bytes + item_id.bytes
    mac = hmac.new(secret.encode(), kind.encode() + raw, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(raw + mac).decode().rstrip("=")


def _unsign(secrets: keys.Keys, kind: str, token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    try:
        data = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except ValueError:
        return None
    if len(data) != 48:
        return None
    raw, mac = data[:32], data[32:]
    if not any(
        hmac.compare_digest(mac, hmac.new(s.encode(), kind.encode() + raw, hashlib.sha256).digest()[:16])
        for s in keys.each(secrets)
    ):
        return None
    return uuid.UUID(bytes=raw[:16]), uuid.UUID(bytes=raw[16:])


def pay_url(services: Services, business_id: uuid.UUID, invoice_id: uuid.UUID) -> str:
    token = _sign(keys.signing(services.settings, "link"), "pay", business_id, invoice_id)
    return f"{services.settings.base_url}/pay/{token}"


def subscribe_url(services: Services, business_id: uuid.UUID, plan_id: uuid.UUID) -> str:
    token = _sign(keys.signing(services.settings, "link"), "sub", business_id, plan_id)
    return f"{services.settings.base_url}/subscribe/{token}"


public_router = APIRouter(include_in_schema=False)


async def pay_links(services: Services, business_id: uuid.UUID, inv: Any) -> list[tuple[str, str]]:
    """(provider's name, link) for each way this invoice can be paid online, best first."""
    owed = inv.total_minor - inv.paid_minor
    link = pay_url(services, business_id, inv.id)
    found = await providers_for(services, business_id, owed, inv.currency)
    return [(p.title, link if i == 0 else f"{link}?via={p.key}") for i, p in enumerate(found)]


def _back(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


@public_router.get("/pay/{token}")
async def pay(token: str, request: Request, via: str | None = None) -> RedirectResponse:
    from projectx.modules.finance.models import Invoice

    services: Services = request.app.state.services
    ids = _unsign(keys.checking(services.settings, "link"), "pay", token)
    done = f"{services.settings.web_url}/paid"
    if ids is None:
        return _back(f"{done}?error=invalid")
    business_id, invoice_id = ids
    async with services.db.tenant(business_id) as session:
        inv = await session.get(Invoice, invoice_id)
        if inv is None or inv.status in ("void", "draft"):
            return _back(f"{done}?error=unavailable")
        if inv.status == "paid":
            return _back(f"{done}?invoice={inv.number}")
        number = inv.number
    page = await collect.open_checkout(
        services,
        business_id,
        invoice_id,
        done_url=f"{services.settings.base_url}/pay/{token}/done",
        cancel_url=f"{done}?invoice={number}&cancelled=1",
        via=via,
    )
    return _back(page or f"{done}?invoice={number}&error=unavailable")


@public_router.get("/pay/{token}/done")
async def paid(token: str, request: Request, c: str = "") -> RedirectResponse:
    """Where the provider sends the customer back. What they say is ignored: the provider is asked instead."""
    from projectx.modules.finance.models import Invoice

    services: Services = request.app.state.services
    ids = _unsign(keys.checking(services.settings, "link"), "pay", token)
    done = f"{services.settings.web_url}/paid"
    if ids is None:
        return _back(f"{done}?error=invalid")
    business_id, invoice_id = ids
    async with services.db.tenant(business_id) as session:
        row = await session.get(collect.Checkout, _uuid(c)) if _uuid(c) else None
        inv = await session.get(Invoice, invoice_id)
        if inv is None or row is None or row.invoice_id != invoice_id:
            return _back(f"{done}?error=invalid")
        number = inv.number
        checkout_id = row.id
    try:
        status = await collect.settle(services, business_id, checkout_id)
    except ExternalServiceError:
        status = "open"  # the regular check looks again in a few minutes
    return _back(f"{done}?invoice={number}" + ("" if status == "paid" else "&pending=1"))


@public_router.get("/subscribe/{token}")
async def subscribe(token: str, request: Request, via: str | None = None) -> RedirectResponse:
    services: Services = request.app.state.services
    ids = _unsign(keys.checking(services.settings, "link"), "sub", token)
    done = f"{services.settings.web_url}/subscribed"
    if ids is None:
        return _back(f"{done}?error=invalid")
    business_id, plan_id = ids
    async with services.db.tenant(business_id) as session:
        plan = await session.get(Plan, plan_id)
        business = await session.get(Business, business_id)
        if plan is None or business is None or not plan.active:
            return _back(f"{done}?error=unavailable")
        name, amount, currency, interval = plan.name, plan.amount_minor, plan.currency, plan.interval
        known, seller = dict(plan.external or {}), business.name
    choices = await providers_for(services, business_id, amount, currency)
    choices.sort(key=lambda p: p.key != via)
    for provider in choices:
        sub_id = uuid.uuid4()
        try:
            opened = await provider.open_subscription(
                SubscriptionOrder(
                    key=sub_id.hex,
                    plan_id=str(plan_id),
                    plan_name=name,
                    amount_minor=amount,
                    currency=currency,
                    interval=interval,
                    business_name=seller,
                    return_url=f"{services.settings.base_url}/subscribe/{token}/done?c={sub_id.hex}",
                    cancel_url=f"{done}?plan={plan_id}&cancelled=1",
                    provider_plan=known.get(provider.key),
                )
            )
        except ExternalServiceError as exc:
            log.warning("subscription not opened at %s: %s", provider.key, exc.detail)
            continue
        async with services.db.tenant(business_id) as session:
            session.add(
                CustomerSubscription(
                    id=sub_id,
                    business_id=business_id,
                    plan_id=plan_id,
                    provider=provider.key,
                    external_id=opened.external_id,
                    status="pending",
                    next_check_at=utcnow() + collect.FIRST_CHECK,
                )
            )
            plan = await session.get(Plan, plan_id, with_for_update=True)
            if opened.provider_plan and plan is not None:
                plan.external = {**(plan.external or {}), provider.key: opened.provider_plan}
        return _back(opened.url)
    return _back(f"{done}?plan={plan_id}&error=unavailable")


@public_router.get("/subscribe/{token}/done")
async def subscribed(token: str, request: Request, c: str = "") -> RedirectResponse:
    services: Services = request.app.state.services
    ids = _unsign(keys.checking(services.settings, "link"), "sub", token)
    done = f"{services.settings.web_url}/subscribed"
    if ids is None:
        return _back(f"{done}?error=invalid")
    business_id, plan_id = ids
    async with services.db.tenant(business_id) as session:
        row = await session.get(CustomerSubscription, _uuid(c)) if _uuid(c) else None
        # An event may have arrived first and put the real subscription in this one's place.
        known = (row.provider, row.external_id) if row is not None and row.plan_id == plan_id else None
    status = "pending"
    if known is not None:
        with contextlib.suppress(ExternalServiceError):  # the regular check looks again
            status = await refresh_subscription(services, business_id, *known)
    return _back(f"{done}?plan={plan_id}" + ("&pending=1" if status == "pending" else ""))


# ---------------------------------------------------------------- events from the providers


async def _events_for(request: Request, slug: str, tool: str) -> tuple[uuid.UUID, integrations.Resolved] | JSONResponse:
    """The business an event address belongs to, and its keys for that provider."""
    services: Services = request.app.state.services
    async with services.db.session() as session:
        business = await session.scalar(select(Business).where(Business.slug == slug))
    if business is None:
        return JSONResponse({"error": "unknown business"}, status_code=404)
    try:
        creds = await integrations.resolve(services, business.id, tool, purpose=f"verify {tool} webhook")
    except NotConfigured:
        return JSONResponse({"error": "not configured"}, status_code=404)
    return business.id, creds


@public_router.post("/webhooks/stripe/connect")
async def connect_webhook(request: Request) -> JSONResponse:
    from projectx.modules.gtm.crm.webhooks import verify_stripe

    services: Services = request.app.state.services
    secret = services.settings.stripe_connect_webhook_secret
    payload = await request.body()
    if secret is None or not verify_stripe(
        payload, request.headers.get("stripe-signature", ""), secret.get_secret_value()
    ):
        return JSONResponse({"error": "bad signature"}, status_code=401)
    event = orjson.loads(payload)
    async with services.db.session() as session:
        route = await session.get(RoutingKey, ("stripe_account", str(event.get("account", ""))))
    if route is None:
        return JSONResponse({"ignored": "unknown account"})
    return JSONResponse(await handle_event(services, route.business_id, event))


@public_router.post("/webhooks/stripe/{slug}")
async def own_webhook(slug: str, request: Request) -> JSONResponse:
    from projectx.modules.gtm.crm.webhooks import verify_stripe

    found = await _events_for(request, slug, "stripe")
    if isinstance(found, JSONResponse):
        return found
    business_id, creds = found
    payload = await request.body()
    secret = creds.secrets.get("webhook_secret") if creds.mode == "own" else None
    if not secret or not verify_stripe(payload, request.headers.get("stripe-signature", ""), str(secret)):
        return JSONResponse({"error": "bad signature"}, status_code=401)
    return JSONResponse(await handle_event(request.app.state.services, business_id, orjson.loads(payload)))


@public_router.post("/webhooks/razorpay/{slug}")
async def razorpay_webhook(slug: str, request: Request) -> JSONResponse:
    from projectx.modules.gtm.crm.webhooks import verify_razorpay

    found = await _events_for(request, slug, "razorpay")
    if isinstance(found, JSONResponse):
        return found
    business_id, creds = found
    payload = await request.body()
    secret = creds.secrets.get("webhook_secret")
    if not secret or not verify_razorpay(payload, request.headers.get("x-razorpay-signature", ""), str(secret)):
        return JSONResponse({"error": "bad signature"}, status_code=401)
    return JSONResponse(await handle_razorpay(request.app.state.services, business_id, orjson.loads(payload)))


@public_router.post("/webhooks/paypal/{slug}")
async def paypal_webhook(slug: str, request: Request) -> JSONResponse:
    found = await _events_for(request, slug, "paypal")
    if isinstance(found, JSONResponse):
        return found
    business_id, creds = found
    services: Services = request.app.state.services
    payload = await request.body()
    try:
        event = orjson.loads(payload)
    except orjson.JSONDecodeError:
        return JSONResponse({"error": "not json"}, status_code=400)
    headers = {k.lower(): v for k, v in request.headers.items()}
    if not await paypal.verified(services.http, {**creds.settings, **creds.secrets}, headers, payload):
        return JSONResponse({"error": "bad signature"}, status_code=401)
    return JSONResponse(await handle_paypal(services, business_id, event))


async def _record(
    services: Services, business_id: uuid.UUID, provider: str, checkout: str | None, got: Received, invoice: Any
) -> dict[str, Any]:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        assert business is not None
        if checkout:
            payment, created = await collect.checkout_paid(session, business, provider, checkout, got, invoice)
        else:
            payment, created = await collect.receive(session, business, provider, got, invoice_id=_uuid(invoice))
        return {"payment_id": str(payment.id), "recorded": created}


async def handle_event(services: Services, business_id: uuid.UUID, event: dict[str, Any]) -> dict[str, Any]:
    """Stripe's events. Their shape depends on the version the business's Stripe account was made with."""
    kind = event.get("type")
    obj = (event.get("data") or {}).get("object") or {}
    if kind == "account.updated":
        async with services.db.tenant(business_id) as session:
            row = await integrations._row(session, "stripe", lock=True)
            if row is not None and row.mode == "platform" and row.settings.get("account_id") == obj.get("id"):
                row.status = "ok" if obj.get("charges_enabled") else "pending"
            return {"account": row.status if row else "unknown"}
    if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        if obj.get("mode") == "payment" and obj.get("payment_status") == "paid":
            invoice = (obj.get("metadata") or {}).get("invoice_id")
            return await _record(services, business_id, "stripe", str(obj["id"]), Stripe.received(obj), invoice)
        if obj.get("mode") == "subscription":  # from here on it goes by the subscription's own name
            return {"subscription": await refresh_subscription(services, business_id, "stripe", str(obj["id"]))}
        return {"ignored": "not paid yet"}
    if kind == "invoice.paid":  # subscription renewals and first payments
        sub_id, plan_id = stripe_subscription_of(obj)
        out: dict[str, Any] = {"recorded": False}
        async with services.db.tenant(business_id) as session:
            business = await session.get(Business, business_id)
            assert business is not None
            contact_id = None
            if int(obj.get("amount_paid") or 0) > 0:  # a free trial's first invoice is paid with nothing
                got = Received(
                    str(obj["id"]),
                    int(obj["amount_paid"]),
                    str(obj.get("currency", business.currency)).upper(),
                    email=obj.get("customer_email"),
                )
                payment, created = await collect.receive(
                    session,
                    business,
                    "stripe",
                    got,
                    kind="subscription",
                    description="Subscription",
                    meta={"subscription": sub_id} if sub_id else None,
                )
                contact_id = payment.contact_id
                out = {"payment_id": str(payment.id), "recorded": created}
            if sub_id:
                state = SubscriptionState("active", stripe_period_end(obj), obj.get("customer_email"))
                await _upsert_sub(session, business_id, "stripe", sub_id, state, plan_id, contact_id)
        return out
    if kind in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"):
        status = "canceled" if kind.endswith("deleted") else stripe_status(str(obj.get("status", "active")))
        async with services.db.tenant(business_id) as session:
            state = SubscriptionState(status, stripe_period_end(obj))
            plan = (obj.get("metadata") or {}).get("plan_id")
            await _upsert_sub(session, business_id, "stripe", str(obj["id"]), state, plan, None)
        return {"subscription": status}
    if kind == "charge.refunded":
        intent = str(obj.get("payment_intent") or "")
        return {"refunds": await collect.sync_refunds(services, business_id, "stripe", intent)}
    if kind == "charge.dispute.created":
        due = (obj.get("evidence_details") or {}).get("due_by")
        async with services.db.tenant(business_id) as session:
            await collect.tell_dispute(
                session,
                business_id,
                "stripe",
                str(obj["id"]),
                int(obj.get("amount") or 0),
                str(obj.get("currency") or "usd").upper(),
                datetime.fromtimestamp(int(due), UTC) if due else None,
            )
        return {"dispute": str(obj["id"])}
    return {"ignored": kind}


async def handle_razorpay(services: Services, business_id: uuid.UUID, event: dict[str, Any]) -> dict[str, Any]:
    kind = str(event.get("event") or "")
    parts = event.get("payload") or {}

    def entity(name: str) -> dict[str, Any]:
        found = (parts.get(name) or {}).get("entity")
        return found if isinstance(found, dict) else {}

    payment = entity("payment")
    if kind == "payment_link.paid":
        link = entity("payment_link")
        notes = link.get("notes") if isinstance(link.get("notes"), dict) else {}
        got = Razorpay.received(payment)
        return await _record(services, business_id, "razorpay", str(link["id"]), got, (notes or {}).get("invoice_id"))
    if kind == "payment.captured":
        if payment.get("invoice_id"):  # Razorpay's own invoice: usually a subscription's
            provider = await provider_for(services, business_id, "razorpay")
            assert isinstance(provider, Razorpay)
            bill = await provider.call("GET", f"/invoices/{payment['invoice_id']}")
            if bill.get("subscription_id"):
                status = await refresh_subscription(services, business_id, "razorpay", str(bill["subscription_id"]))
                return {"subscription": status}
        # This can arrive before the link's own event and doesn't say which link: look at the open ones first.
        await collect.settle_open(services, business_id, "razorpay", int(payment.get("amount") or 0))
        return await _record(services, business_id, "razorpay", None, Razorpay.received(payment), None)
    if kind.startswith("subscription."):
        sub = entity("subscription")
        return {"subscription": await refresh_subscription(services, business_id, "razorpay", str(sub["id"]))}
    if kind in ("refund.processed", "refund.created"):
        of = str(entity("refund").get("payment_id") or "")
        return {"refunds": await collect.sync_refunds(services, business_id, "razorpay", of)}
    if kind == "payment.dispute.created":
        dispute = entity("dispute")
        due = dispute.get("respond_by")
        async with services.db.tenant(business_id) as session:
            await collect.tell_dispute(
                session,
                business_id,
                "razorpay",
                str(dispute["id"]),
                int(dispute.get("amount") or 0),
                str(dispute.get("currency") or "INR").upper(),
                datetime.fromtimestamp(int(due), UTC) if due else None,
            )
        return {"dispute": str(dispute["id"])}
    return {"ignored": kind}


async def handle_paypal(services: Services, business_id: uuid.UUID, event: dict[str, Any]) -> dict[str, Any]:
    """PayPal's events only say where to look; what happened is always read from PayPal."""
    kind = str(event.get("event_type") or "")
    res = event.get("resource") or {}
    if kind in ("CHECKOUT.ORDER.APPROVED", "PAYMENT.CAPTURE.COMPLETED"):
        related = (res.get("supplementary_data") or {}).get("related_ids") or {}
        order = str(res.get("id") if kind == "CHECKOUT.ORDER.APPROVED" else related.get("order_id") or "")
        async with services.db.tenant(business_id) as session:
            row_id = await session.scalar(
                select(collect.Checkout.id).where(
                    collect.Checkout.provider == "paypal", collect.Checkout.external_id == order
                )
            )
        if row_id is not None:
            return {"checkout": await collect.settle(services, business_id, row_id)}
        if kind == "PAYMENT.CAPTURE.COMPLETED" and res.get("amount"):  # sold outside our links, on the same account
            got = Received(str(res["id"]), paypal_minor(res["amount"]), str(res["amount"]["currency_code"]))
            return await _record(services, business_id, "paypal", None, got, None)
        return {"ignored": "not one of ours"}
    if kind == "PAYMENT.CAPTURE.REFUNDED":
        up = next((str(x.get("href")) for x in res.get("links", []) if x.get("rel") == "up"), "")
        return {"refunds": await collect.sync_refunds(services, business_id, "paypal", up.rsplit("/", 1)[-1])}
    if kind.startswith("BILLING.SUBSCRIPTION.") or kind == "PAYMENT.SALE.COMPLETED":
        sub_id = res.get("id") if kind.startswith("BILLING.") else res.get("billing_agreement_id")
        if sub_id:
            return {"subscription": await refresh_subscription(services, business_id, "paypal", str(sub_id))}
        return {"ignored": "not a subscription"}
    if kind == "CUSTOMER.DISPUTE.CREATED":
        amount = res.get("dispute_amount") or {"value": "0", "currency_code": "USD"}
        due = res.get("seller_response_due_date")
        async with services.db.tenant(business_id) as session:
            await collect.tell_dispute(
                session,
                business_id,
                "paypal",
                str(res.get("dispute_id")),
                paypal_minor(amount),
                str(amount["currency_code"]),
                datetime.fromisoformat(str(due).replace("Z", "+00:00")) if due else None,
            )
        return {"dispute": str(res.get("dispute_id"))}
    return {"ignored": kind}


# ---------------------------------------------------------------- subscriptions


async def refresh_subscription(services: Services, business_id: uuid.UUID, provider_key: str, external_id: str) -> str:
    """Read one subscription from its provider: its status, and every payment made on it lately."""
    provider = await provider_for(services, business_id, provider_key)
    state = await provider.look_subscription(external_id)
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        assert business is not None
        contact_id = None
        for got in state.received:
            payment, _ = await collect.receive(
                session,
                business,
                provider_key,
                got,
                kind="subscription",
                description="Subscription",
                meta={"subscription": state.external_id or external_id},
            )
            contact_id = payment.contact_id or contact_id
        await _upsert_sub(session, business_id, provider_key, external_id, state, state.plan_id, contact_id)
    return state.status


async def _upsert_sub(
    session: AsyncSession,
    business_id: uuid.UUID,
    provider: str,
    external_id: str,
    state: SubscriptionState,
    plan_id: str | None,
    contact_id: uuid.UUID | None,
) -> None:
    async def find(ref: str) -> CustomerSubscription | None:
        row: CustomerSubscription | None = await session.scalar(
            select(CustomerSubscription)
            .where(CustomerSubscription.provider == provider, CustomerSubscription.external_id == ref)
            .with_for_update()
        )
        return row

    sub = await find(external_id)
    if state.external_id and state.external_id != external_id:  # Stripe names the subscription once it is paid
        real = await find(state.external_id)
        if real is None and sub is not None:
            sub.external_id = state.external_id
        elif real is not None:
            if sub is not None:
                real.plan_id = real.plan_id or sub.plan_id
                await session.delete(sub)
            sub = real
        external_id = state.external_id
    if sub is None:
        sub = CustomerSubscription(business_id=business_id, provider=provider, external_id=external_id)
        session.add(sub)
    if sub.status == "pending" and state.status == "canceled" and not state.received:  # never became one
        await session.delete(sub)
        return
    previous = None if sub.status == "pending" else sub.status  # None for a new subscription
    sub.status = state.status
    plan = _uuid(plan_id)
    if sub.plan_id is None and plan is not None and await session.get(Plan, plan) is not None:
        sub.plan_id = plan
    sub.contact_id = sub.contact_id or contact_id
    sub.current_period_end = state.period_end or sub.current_period_end
    await session.flush()
    await session.refresh(sub, ["created_at"])
    if sub.status == "pending":
        age = utcnow() - sub.created_at
        if age > timedelta(days=3):  # they never paid
            await session.delete(sub)
            return
        sub.next_check_at = utcnow() + max(age / 3, collect.FIRST_CHECK)
    else:
        sub.next_check_at = None if sub.status == "canceled" else utcnow() + timedelta(days=1)
    await _sub_changed(session, business_id, sub, previous)


@periodic("finance.check_subscriptions", every=timedelta(minutes=15))
async def check_subscriptions(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        ids = (await session.execute(select(Business.id).where(Business.status == "active"))).scalars().all()
    for business_id in ids:
        async with services.db.tenant(business_id) as session:
            due = (
                await session.execute(
                    select(CustomerSubscription)
                    .where(CustomerSubscription.next_check_at <= now)
                    .order_by(CustomerSubscription.next_check_at)
                    .limit(100)
                )
            ).scalars()
            for sub in due:
                await enqueue(
                    session,
                    "finance.refresh_subscription",
                    {"subscription_id": str(sub.id)},
                    business_id=business_id,
                    idempotency_key=f"sub:{sub.id}:{sub.next_check_at:%Y%m%d%H%M}",
                )


@job("finance.refresh_subscription", max_attempts=4, timeout_s=90)
async def refresh_job(ctx: JobContext) -> None:
    assert ctx.business_id is not None
    async with ctx.services.db.tenant(ctx.business_id) as session:
        sub = await session.get(CustomerSubscription, uuid.UUID(ctx.payload["subscription_id"]))
        known = (sub.provider, sub.external_id) if sub else None
    if known is None:
        return
    try:
        await refresh_subscription(ctx.services, ctx.business_id, *known)
    except NotConfigured:  # the provider was disconnected: what we know stays as it is
        async with ctx.services.db.tenant(ctx.business_id) as session:
            sub = await session.get(CustomerSubscription, uuid.UUID(ctx.payload["subscription_id"]))
            if sub is not None:
                sub.next_check_at = utcnow() + timedelta(days=1)


async def register_connect_account(session: Any, business_id: uuid.UUID, account_id: str) -> None:
    from sqlalchemy.dialects.postgresql import insert

    await session.execute(
        insert(RoutingKey)
        .values(namespace="stripe_account", key=account_id, business_id=business_id)
        .on_conflict_do_nothing()
    )


async def cancel_subscription(
    services: Services, business_id: uuid.UUID, sub: CustomerSubscription, session: Any = None
) -> None:
    if sub.status in ("canceled", "pending"):
        return
    await (await provider_for(services, business_id, sub.provider)).cancel_subscription(sub.external_id)
    previous, sub.status, sub.next_check_at = sub.status, "canceled", None
    if session is not None:
        await _sub_changed(session, business_id, sub, previous)


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None
