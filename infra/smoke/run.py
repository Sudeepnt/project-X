"""The live smoke run: a new business driven through the real API and worker, by HTTP only, recording what broke.

Started by `infra/scripts/smoke.sh`, which runs the API on 8010, the worker and a mail catcher first. Each step prints
ok or FAIL with its timing; the exit code is the number of failed steps (0: all good).
"""

from __future__ import annotations

import email
import json
import os
import pathlib
import sys
import time
import uuid
from collections.abc import Callable
from email import policy
from email.message import EmailMessage
from typing import Any

import httpx

from projectx.modules.finance.gst import check_char

BASE = os.environ.get("SMOKE_URL", "http://127.0.0.1:8010")
MAIL = pathlib.Path(os.environ.get("SMOKE_MAIL", "mail"))
failed: list[str] = []
client = httpx.Client(base_url=BASE, timeout=90)
csrf = ""


def gstin(state: str, pan: str) -> str:
    first = f"{state}{pan}1Z"
    return first + str(check_char(first))


def record(step: str, ok: bool, detail: str = "") -> bool:
    print(("  ok   " if ok else "  FAIL ") + f"{step} {detail[:300]}", flush=True)
    if not ok:
        failed.append(step)
    return ok


def call(step: str, method: str, path: str, *, want: int | tuple[int, ...] = (200, 201), **kw: Any) -> httpx.Response:
    started = time.monotonic()
    headers = {"X-CSRF-Token": csrf} if method != "GET" else None
    try:
        res = client.request(method, path, headers=headers, **kw)
    except httpx.HTTPError as exc:
        record(step, False, f"{method} {path}: {exc!r}")
        return httpx.Response(599, json={})
    wants = (want,) if isinstance(want, int) else want
    ms = (time.monotonic() - started) * 1000
    took = f"{method} {path.rsplit('/b/', maxsplit=1)[-1]} -> {res.status_code} in {ms:.0f} ms"
    record(step, res.status_code in wants, took if res.status_code in wants else f"{took}: {res.text[:300]}")
    return res


def wait(step: str, check: Callable[[], Any], seconds: float = 90) -> Any:
    started = time.monotonic()
    while time.monotonic() - started < seconds:
        value = check()
        if value:
            record(step, True, f"after {time.monotonic() - started:.1f} s")
            return value
        time.sleep(1.5)
    record(step, False, f"not within {seconds:.0f} s")
    return None


def caught() -> list[EmailMessage]:
    return [email.message_from_bytes(f.read_bytes(), policy=policy.default) for f in sorted(MAIL.glob("*.eml"))]


def main() -> int:
    global csrf
    call("health", "GET", "/healthz", want=200)
    who = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    signup = {"name": "Smoke Founder", "email": who, "password": "correct horse battery staple"}
    csrf = call("sign up", "POST", "/api/v1/auth/signup", json=signup).json().get("csrf_token", "")
    new = {"name": "Smoke Studio", "business_model": "service", "timezone": "Asia/Kolkata", "currency": "INR"}
    biz = call("new business", "POST", "/api/v1/businesses", json={**new, "country": "IN"}).json()
    b = f"/api/v1/b/{biz['id']}"

    # Practice channels, the brand book, the cockpit, help, the activation contract.
    for platform in ("linkedin", "x", "instagram"):
        call(f"practice channel {platform}", "POST", f"{b}/gtm/channels/practice", json={"platform": platform})
    call("channels", "GET", f"{b}/gtm/channels", want=200)
    call("brand book draft", "POST", f"{b}/gtm/brand-book/draft", json={}, want=202)
    wait("brand book drafted by the worker", lambda: client.get(f"{b}/gtm/brand-book").json().get("draft"))
    call("cockpit", "GET", f"{b}/cockpit", want=200)
    call("help", "GET", f"{b}/help", want=200)
    call("activation", "GET", f"{b}/activation", want=200)

    # The cash loop for an Indian business selling to another state: IGST, the PDF in the email, paid, booked.
    settings = {
        "tax_rate_bp": 1800,
        "legal_name": "Smoke Studio Private Limited",
        "address": "1 MG Road, Bengaluru 560001",
        "tax_number": gstin("29", "ABCDE1234F"),
        "service_code": "998314",
        "payment_details": "UPI smoke@okbank",
    }
    call("finance settings", "PUT", f"{b}/finance/settings", json=settings)
    pipes = call("pipelines", "GET", f"{b}/gtm/pipelines", want=200).json().get("items", [])
    pipe = next((p for p in pipes if p.get("is_default")), pipes[0] if pipes else {})
    won = next((s["key"] for s in pipe.get("stages", []) if s.get("kind") == "won"), None)
    record("default pipeline has a won stage", bool(won), f"{pipe.get('key')}: {won}")
    to = f"client-{uuid.uuid4().hex[:6]}@example.com"
    contact = call("client", "POST", f"{b}/gtm/contacts", json={"email": to, "name": "Asha", "stage": "lead"}).json()
    billing = {
        "legal_name": "Mumbai Media LLP",
        "address": "5 Marine Drive, Mumbai",
        "tax_number": gstin("27", "PQRST5678K"),
    }
    call("client billing", "PUT", f"{b}/finance/customers/{contact['id']}/billing", json=billing)
    body = {
        "pipeline_id": pipe.get("id"),
        "title": "Brand refresh",
        "contact_id": contact["id"],
        "value_minor": 120_000,
    }
    deal = call("deal", "POST", f"{b}/gtm/deals", json=body).json()
    lines = [{"description": "Brand refresh", "unit_minor": 120_000}]
    call("proposal", "POST", f"{b}/gtm/sales/deals/{deal['id']}/proposal", json={"lines": lines})
    call("deal won", "PATCH", f"{b}/gtm/deals/{deal['id']}", json={"stage_key": won}, want=200)

    def invoice(status: str | None = None) -> dict[str, Any] | None:
        items = client.get(f"{b}/finance/invoices").json().get("items", [])
        return next((i for i in items if i.get("deal_id") == deal["id"] and status in (None, i["status"])), None)

    inv = wait("invoice drafted by the worker", invoice)
    wait("contract drafted", lambda: client.get(f"{b}/legal/contracts").json().get("items"))

    def card() -> dict[str, Any] | None:
        res = client.get(f"{b}/decisions", params={"status": "pending"})
        items = res.json().get("items", []) if res.status_code == 200 else []
        return next((d for d in items if d.get("action_type") == "finance.send_invoice"), None)

    pending = wait("send-invoice card waiting", card)
    if not (inv and pending):
        return len(failed)
    call("approve send", "POST", f"{b}/decisions/{pending['id']}/approve", json={}, want=200)
    sent = wait("invoice sent", lambda: invoice("sent"))
    if sent:
        record("place of supply", sent.get("place_of_supply") == "27-Maharashtra", str(sent.get("place_of_supply")))
        record("IGST", [t["name"] for t in sent.get("tax_lines", [])] == ["IGST"], json.dumps(sent.get("tax_lines")))
    pdf = call("invoice pdf", "GET", f"{b}/finance/invoices/{inv['id']}/pdf", want=200)
    record("pdf bytes", pdf.content.startswith(b"%PDF"), f"{len(pdf.content)} bytes")

    def invoice_mail() -> EmailMessage | None:
        return next((m for m in caught() if to in str(m["To"]) and str(m["Subject"]).startswith("Invoice")), None)

    mail = wait("invoice email caught", invoice_mail, 60)
    if mail is not None:
        names = [str(p.get_filename()) for p in mail.iter_attachments()]
        record("email has the PDF", any(n.endswith(".pdf") for n in names), str(names))
    total = (sent or inv)["total_minor"]
    call(
        "payment",
        "POST",
        f"{b}/gtm/payments",
        json={"amount_minor": total, "currency": "INR", "contact_id": contact["id"]},
    )
    wait("invoice paid", lambda: invoice("paid"))
    sheet = call("balance sheet", "GET", f"{b}/finance/reports/balance-sheet", want=200).json()
    record("books balance", sheet.get("balanced") is True, json.dumps(sheet.get("accounts"))[:300])
    call("objects", "GET", f"{b}/twin/objects", want=200)
    call("the client, whole", "GET", f"{b}/twin/objects/client/{contact['id']}", want=200)
    call("cockpit again", "GET", f"{b}/cockpit", want=200)
    return len(failed)


if __name__ == "__main__":
    count = main()
    print(f"\n{'all steps passed' if not count else f'{count} step(s) failed: ' + ', '.join(failed)}")
    sys.exit(min(count, 1))
