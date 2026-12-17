"""PayPal with the business's own REST app: signing in, calling, and switching its events on.

Calls follow PayPal's published API definitions (github.com/paypal/paypal-rest-api-specifications, 2026-12-17).
"""

from __future__ import annotations

import time
from typing import Any

import httpx
import orjson

from projectx.kernel.errors import ExternalServiceError
from projectx.services import Services
from projectx.spine.integrations.answers import answer
from projectx.spine.integrations.catalog import KeyField, Tool, register_tool

BASES = {"live": "https://api-m.paypal.com", "sandbox": "https://api-m.sandbox.paypal.com"}
EVENTS = (
    "CHECKOUT.ORDER.APPROVED",
    "PAYMENT.CAPTURE.COMPLETED",
    "PAYMENT.CAPTURE.REFUNDED",
    "PAYMENT.SALE.COMPLETED",
    "BILLING.SUBSCRIPTION.ACTIVATED",
    "BILLING.SUBSCRIPTION.CANCELLED",
    "BILLING.SUBSCRIPTION.SUSPENDED",
    "BILLING.SUBSCRIPTION.EXPIRED",
    "CUSTOMER.DISPUTE.CREATED",
)
_tokens: dict[tuple[str, str, str], tuple[str, float]] = {}


def base(values: dict[str, Any]) -> str:
    return BASES["sandbox" if str(values.get("mode") or "live").lower() == "sandbox" else "live"]


def problem(body: dict[str, Any]) -> str | None:
    details = body.get("details")
    first = details[0] if isinstance(details, list) and details else {}
    words = [first.get("issue"), first.get("description") or body.get("message") or body.get("error_description")]
    return ": ".join(str(w) for w in words if w) or body.get("name") or body.get("error")


async def token(http: httpx.AsyncClient, values: dict[str, Any]) -> str:
    """PayPal's short sign-in, kept in memory until shortly before it ends."""
    client, secret = str(values.get("client_id") or ""), str(values.get("client_secret") or "")
    slot = (base(values), client, secret)
    kept = _tokens.get(slot)
    if kept and kept[1] > time.monotonic():
        return kept[0]
    res = await http.post(
        f"{base(values)}/v1/oauth2/token", data={"grant_type": "client_credentials"}, auth=(client, secret)
    )
    body = answer("PayPal", res, problem)
    if len(_tokens) > 500:
        _tokens.clear()
    _tokens[slot] = (str(body["access_token"]), time.monotonic() + max(0, int(body.get("expires_in") or 0) - 120))
    return str(body["access_token"])


async def call(
    http: httpx.AsyncClient,
    values: dict[str, Any],
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    key: str | None = None,
    content: bytes | None = None,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {await token(http, values)}", "Prefer": "return=representation"}
    if key:
        headers["PayPal-Request-Id"] = key
    sent: dict[str, Any] = {"params": body} if method == "GET" else {"json": body}
    if content is not None:
        sent, headers["Content-Type"] = {"content": content}, "application/json"
    return answer("PayPal", await http.request(method, f"{base(values)}{path}", headers=headers, **sent), problem)


async def _test(services: Services, values: dict[str, Any]) -> str | None:
    if str(values.get("mode") or "live").lower() not in BASES:
        return "mode is live or sandbox"
    try:
        await token(services.http, values)
    except ExternalServiceError as exc:
        return exc.detail
    return None


async def _prepare(services: Services, url: str, values: dict[str, Any]) -> dict[str, Any]:
    """Switch on PayPal's events for the business, so nobody has to set them up by hand."""
    listed = await call(services.http, values, "GET", "/v1/notifications/webhooks")
    for old in listed.get("webhooks", []):
        if old.get("url") == url:
            return {"webhook_id": str(old["id"])}
    made = await call(
        services.http,
        values,
        "POST",
        "/v1/notifications/webhooks",
        {"url": url, "event_types": [{"name": name} for name in EVENTS]},
    )
    return {"webhook_id": str(made["id"])}


async def verified(http: httpx.AsyncClient, values: dict[str, Any], headers: dict[str, str], payload: bytes) -> bool:
    """PayPal checks its own signature for us. The event goes back byte for byte, as their check requires; the caller
    has made sure it is valid JSON."""
    names = ("auth-algo", "cert-url", "transmission-id", "transmission-sig", "transmission-time")
    sent = {n.replace("-", "_"): headers.get(f"paypal-{n}") for n in names}
    if not values.get("webhook_id") or not all(sent.values()):
        return False
    body = orjson.dumps({**sent, "webhook_id": values["webhook_id"]})[:-1] + b',"webhook_event":' + payload + b"}"
    said = await call(http, values, "POST", "/v1/notifications/verify-webhook-signature", content=body)
    return bool(said.get("verification_status") == "SUCCESS")


register_tool(
    Tool(
        key="paypal",
        title="PayPal",
        category="payments",
        description="Take PayPal and card payments from customers in most countries.",
        fields=(
            KeyField("client_id", "Client id", secret=False, hint="from a REST app at developer.paypal.com"),
            KeyField("client_secret", "Client secret"),
            KeyField("mode", "live or sandbox", secret=False, required=False, hint="live unless you are testing"),
            KeyField("webhook_id", "Webhook id", secret=False, required=False, hint="we make one when left empty"),
        ),
        test=_test,
        prepare=_prepare,
        webhook_path="/webhooks/paypal/{slug}",
    )
)
