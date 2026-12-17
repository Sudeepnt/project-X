"""Invoices, credit notes and payments copied to Zoho Books, QuickBooks and Xero, and payments coming back."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select, text

from projectx.kernel.time import utcnow
from projectx.modules.finance import accounting as acc
from projectx.modules.finance import books, books_sync
from projectx.modules.finance import service as fin
from projectx.modules.finance.books_sync import BookLink, BookSync
from projectx.modules.finance.models import Invoice
from projectx.modules.gtm.crm.payments import record_payment
from projectx.services import Services
from projectx.spine.apps import dynamic
from projectx.spine.apps.catalog import APPS as APPS_BY_KEY
from projectx.spine.apps.models import AppConnection
from projectx.spine.apps.service import AppClient, _identify
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact, Payment

APPS = ("zoho_books", "quickbooks", "xero")
XERO_ORG, REALM, ZOHO_ORG = "5e1f0000-0000-4000-8000-00000000aaaa", "9130347", "60001"


def url(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


def ok(body: Any) -> httpx.Response:
    return httpx.Response(200, json=body)


class Ledgers:
    """The three apps, each with memory: what was created can be found again, and wrong requests are refused."""

    def __init__(self, mock: respx.MockRouter) -> None:
        self.calls: list[tuple[str, str, dict[str, Any], dict[str, str], dict[str, str]]] = []
        self.tokens: list[str] = []
        self.rows: dict[str, dict[str, dict[str, Any]]] = {k: {} for k in ("customer", "invoice", "credit", "payment")}
        self.tax_bp = 1800  # what the app works out on a taxed line
        self.refuse: str | None = None
        self.busy = False
        self.expired = False
        for host in ("accounts.zoho.in", "accounts.zoho.com", "oauth.platform.intuit.com", "identity.xero.com"):
            mock.route(host=host).mock(side_effect=self.token)
        mock.route(host="www.zohoapis.in").mock(side_effect=self.zoho)
        mock.route(host="quickbooks.api.intuit.com").mock(side_effect=self.quickbooks)
        mock.route(host="api.xero.com").mock(side_effect=self.xero)

    def token(self, request: httpx.Request) -> httpx.Response:
        self.tokens.append(f"{request.url.host}{request.url.path}")
        self.expired = False
        extra = {"api_domain": "https://www.zohoapis.in"} if "zoho" in request.url.host else {}
        return ok({"access_token": f"tok{len(self.tokens)}", "refresh_token": "r1", "expires_in": 3600, **extra})

    def _in(self, request: httpx.Request, prefix: str) -> tuple[str, str, dict[str, Any], dict[str, str]]:
        path = request.url.path.removeprefix(prefix)
        body = json.loads(request.read() or b"{}")
        params = dict(request.url.params)
        self.calls.append((request.method, path, body, params, dict(request.headers)))
        return request.method, path, body, params

    def sent(self, method: str, path: str) -> list[dict[str, Any]]:
        return [b for m, p, b, _, _ in self.calls if m == method and re.fullmatch(path, p)]

    def _add(self, kind: str, row: dict[str, Any]) -> dict[str, Any]:
        row["id"] = str(700 + sum(len(v) for v in self.rows.values()))
        self.rows[kind][row["id"]] = row
        return row

    def _total(self, net: float, taxed: bool) -> float:
        return round(net * (1 + self.tax_bp / 10_000), 2) if taxed else round(net, 2)

    def _pay(self, to: str, amount: float, **more: Any) -> dict[str, Any]:
        inv = self.rows["invoice"][to]
        inv["balance"] = round(inv["balance"] - amount, 2)
        return self._add("payment", {"to": to, "amount": amount, **more})

    def accountant_records(self, to: str, amount: float, day: str = "2026-12-10") -> dict[str, Any]:
        return self._pay(to, amount, ref="cheque 12", day=day)

    # ---- Zoho Books

    def zoho(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"].startswith("Zoho-oauthtoken "), "Zoho refuses Bearer"
        method, path, body, params = self._in(request, "/books/v3")
        if self.expired:
            return httpx.Response(401, json={"code": 57, "message": "You are not authorized"})
        if self.busy:
            return httpx.Response(429, headers={"retry-after": "30"})
        if path == "/organizations":
            orgs = [
                {"organization_id": "60000", "name": "Old Co", "is_default_org": False},
                {"organization_id": ZOHO_ORG, "name": "Sweet Cakes", "is_default_org": True},
            ]
            return ok({"organizations": orgs})
        assert params["organization_id"] == ZOHO_ORG
        if path == "/settings/taxes":
            return ok({"taxes": [{"tax_id": "t18", "tax_name": "GST18", "tax_percentage": 18}]})
        if self.refuse and method == "POST":
            return httpx.Response(400, json={"code": 4, "message": self.refuse})
        r = self.rows
        if (method, path) == ("GET", "/contacts"):
            found = [c for c in r["customer"].values() if params.get("email") in (None, c["email"])]
            return ok({"contacts": [{"contact_id": c["id"]} for c in found]})
        if (method, path) == ("POST", "/contacts"):
            email = (body.get("contact_persons") or [{}])[0].get("email")
            return ok({"contact": {"contact_id": self._add("customer", {"email": email})["id"]}})
        if path in ("/invoices", "/creditnotes"):
            kind, one = ("invoice", "invoice") if path == "/invoices" else ("credit", "creditnote")
            number = f"{one}_number"

            def view(i: dict[str, Any]) -> dict[str, Any]:
                return {
                    f"{one}_id": i["id"],
                    number: i["number"],
                    "reference_number": i["ref"],
                    "total": i["total"],
                    "balance": i["balance"],
                    "status": i["status"],
                }

            if method == "GET":
                return ok({f"{one}s": [view(i) for i in r[kind].values() if i["number"] == params[number]]})
            assert params["ignore_auto_number_generation"] == "true" and body["customer_id"] in r["customer"]
            total = sum(self._total(x["rate"] * x["quantity"], "tax_id" in x) for x in body["line_items"])
            row = {"number": body[number], "ref": body["reference_number"], "total": total, "balance": total}
            return ok({one: view(self._add(kind, {**row, "status": "draft"}))})
        if m := re.fullmatch(r"/invoices/(\d+)/status/(sent|void)", path):
            r["invoice"][m[1]]["status"] = m[2]
            return ok({"code": 0})
        if m := re.fullmatch(r"/creditnotes/(\d+)/invoices", path):
            for a in body["invoices"]:
                r["invoice"][a["invoice_id"]]["balance"] -= a["amount_applied"]
                r["credit"][m[1]]["balance"] -= a["amount_applied"]
            return ok({"code": 0})
        if (method, path) == ("GET", "/customerpayments"):
            found = [p for p in r["payment"].values() if p["ref"] == params["reference_number"]]
            return ok({"customerpayments": [{"payment_id": p["id"]} for p in found]})
        if (method, path) == ("POST", "/customerpayments"):
            [line] = body["invoices"]
            made = self._pay(line["invoice_id"], line["amount_applied"], ref=body["reference_number"], day=body["date"])
            return ok({"payment": {"payment_id": made["id"]}})
        if m := re.fullmatch(r"/invoices/(\d+)(/payments)?", path):
            if m[2]:
                paid = [p for p in r["payment"].values() if p["to"] == m[1]]
                rows = [{"payment_id": p["id"], "amount_applied": p["amount"], "date": p["day"]} for p in paid]
                return ok({"payments": rows})
            return ok({"invoice": r["invoice"][m[1]]})
        raise AssertionError(f"unexpected call to Zoho: {method} {path}")

    # ---- QuickBooks

    def quickbooks(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"].startswith("Bearer ")
        method, path, body, params = self._in(request, f"/v3/company/{REALM}")
        if path == f"/companyinfo/{REALM}":
            return ok({"CompanyInfo": {"CompanyName": "Sweet Cakes", "Country": "IN"}})
        assert params["minorversion"] == "75"
        r = self.rows
        if path == "/query":
            asked = re.match(r"select \* from (\w+)(?: where (\w+) = '((?:[^'\\]|\\.)*)')?", params["query"])
            assert asked, params["query"]
            entity, key, value = asked[1], asked[2], (asked[3] or "").replace("\\'", "'")
            fixed = {
                "Item": [
                    {"Id": "1", "Name": "Services", "Type": "Service"},
                    {"Id": "2", "Name": "X", "Type": "Service"},
                ],
                "Account": [{"Id": "35", "Name": "Current", "AccountType": "Bank"}],
                "TaxRate": [{"Id": "9", "RateValue": 9}, {"Id": "10", "RateValue": 9}],
                "TaxCode": [
                    {
                        "Id": "18",
                        "Name": "GST 18",
                        "SalesTaxRateList": {
                            "TaxRateDetail": [{"TaxRateRef": {"value": "9"}}, {"TaxRateRef": {"value": "10"}}]
                        },
                    }
                ],
            }
            if entity in fixed:
                return ok({"QueryResponse": {entity: fixed[entity]}})
            kind = {"Customer": "customer", "Invoice": "invoice", "CreditMemo": "credit", "Payment": "payment"}[entity]
            hits = []
            for x in r[kind].values():
                shown = x.get("PrimaryEmailAddr", {}).get("Address") if key == "PrimaryEmailAddr" else x.get(key)
                if shown == value:
                    hits.append(self._qb(kind, x))
            return ok({"QueryResponse": {entity: hits} if hits else {}})
        if self.refuse and method == "POST":
            return httpx.Response(400, json={"Fault": {"Error": [{"Message": "Bad", "Detail": self.refuse}]}})
        if method == "POST" and params.get("operation") != "void":
            assert 0 < len(params["requestid"]) <= 50
        if path == "/customer":
            assert all(body["DisplayName"] != c["DisplayName"] for c in r["customer"].values()), "names are unique"
            return ok({"Customer": self._qb("customer", self._add("customer", body))})
        if path == "/invoice" and params.get("operation") == "void":
            assert body["SyncToken"] == "0"
            r["invoice"][body["Id"]].update(status="void", total=0, balance=0)
            return ok({"Invoice": self._qb("invoice", r["invoice"][body["Id"]])})
        if path in ("/invoice", "/creditmemo"):
            total = 0.0
            for line in body["Line"]:
                detail = line["SalesItemLineDetail"]
                assert detail["ItemRef"]["value"] == "1" and line["Amount"] == detail["Qty"] * detail["UnitPrice"]
                total += self._total(line["Amount"], detail.get("TaxCodeRef", {}).get("value") == "18")
            kind, name = ("invoice", "Invoice") if path == "/invoice" else ("credit", "CreditMemo")
            row = self._add(kind, {**body, "total": total, "balance": total, "status": "sent"})
            return ok({name: self._qb(kind, row)})
        if (method, path) == ("POST", "/payment"):
            if body["TotalAmt"] == 0:
                for line in body["Line"]:
                    [t] = line["LinkedTxn"]
                    r["invoice" if t["TxnType"] == "Invoice" else "credit"][t["TxnId"]]["balance"] -= line["Amount"]
                return ok({"Payment": {"Id": "0"}})
            [line] = body["Line"]
            made = self._pay(line["LinkedTxn"][0]["TxnId"], line["Amount"], day=body["TxnDate"])
            made["PaymentRefNum"] = body["PaymentRefNum"]
            return ok({"Payment": self._qb("payment", made)})
        if m := re.fullmatch(r"/(invoice|payment)/(\d+)", path):
            return ok({m[1].title(): self._qb(m[1], r[m[1]][m[2]])})
        raise AssertionError(f"unexpected call to QuickBooks: {method} {path}")

    def _qb(self, kind: str, x: dict[str, Any]) -> dict[str, Any]:
        if kind == "payment":
            link = [{"TxnId": x["to"], "TxnType": "Invoice"}]
            lines = [{"Amount": x["amount"], "LinkedTxn": link}]
            return {"Id": x["id"], "TotalAmt": x["amount"], "TxnDate": x["day"], "Line": lines}
        if kind == "customer":
            return {"Id": x["id"], **{k: v for k, v in x.items() if k != "id"}}
        paid = [{"TxnId": p["id"], "TxnType": "Payment"} for p in self.rows["payment"].values() if p["to"] == x["id"]]
        left = {"Balance": x["balance"]} if kind == "invoice" else {"RemainingCredit": x["balance"]}
        note = {"PrivateNote": x["PrivateNote"]}
        return {"Id": x["id"], "SyncToken": "0", "TotalAmt": x["total"], "LinkedTxn": paid, **note, **left}

    # ---- Xero

    def xero(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/connections":
            return ok([{"tenantId": XERO_ORG, "tenantName": "Sweet Cakes"}])
        method, path, body, params = self._in(request, "/api.xro/2.0")
        assert request.headers["xero-tenant-id"] == XERO_ORG
        r = self.rows
        if path == "/Accounts":
            rows = [
                {"AccountID": "a1", "Code": "200", "Name": "Sales", "Type": "REVENUE"},
                {"AccountID": "a2", "Code": "260", "Name": "Other", "Type": "REVENUE"},
                {"AccountID": "b1", "Code": "090", "Name": "Current", "Type": "BANK"},
            ]
            return ok({"Accounts": rows})
        if path == "/TaxRates":
            tax = {
                "TaxType": "TAX18",
                "Name": "GST",
                "EffectiveRate": 18,
                "Status": "ACTIVE",
                "CanApplyToRevenue": True,
            }
            return ok({"TaxRates": [tax]})
        if self.refuse and method != "GET":
            wrong = {
                "Elements": [{"ValidationErrors": [{"Message": self.refuse}]}],
                "Message": "A validation exception",
            }
            return httpx.Response(400, json=wrong)
        if method == "PUT" or (path in ("/Contacts", "/Invoices") and method == "POST"):
            assert 0 < len(request.headers["idempotency-key"]) <= 128
        if path == "/Contacts":
            if method == "GET":
                asked = re.fullmatch(r'(\w+)=="(.*)"', params["where"])
                assert asked
                return ok({"Contacts": [c for c in r["customer"].values() if c.get(asked[1]) == asked[2]]})
            [c] = body["Contacts"]
            made = self._add("customer", c)
            made["ContactID"] = made["id"]
            return ok({"Contacts": [made]})
        if path in ("/Invoices", "/CreditNotes"):
            kind, number = ("invoice", "InvoiceNumber") if path == "/Invoices" else ("credit", "CreditNoteNumber")
            if method == "GET":
                asked_for = params.get("InvoiceNumbers") or params["where"].split('"')[1]
                return ok({path[1:]: [self._xero(i) for i in r[kind].values() if i[number] == asked_for]})
            [doc] = body[path[1:]]
            total = 0.0
            for line in doc["LineItems"]:
                assert line["AccountCode"] == "200"
                total += self._total(line["Quantity"] * line["UnitAmount"], line.get("TaxType") == "TAX18")
            return ok({path[1:]: [self._xero(self._add(kind, {**doc, "total": total, "balance": total}))]})
        if path == "/Payments":
            [p] = body["Payments"]
            assert p["Account"] == {"AccountID": "b1"}
            made = self._pay(p["Invoice"]["InvoiceID"], p["Amount"], ref=p["Reference"], day=p["Date"])
            return ok({"Payments": [{"PaymentID": made["id"]}]})
        if m := re.fullmatch(r"/CreditNotes/(\d+)/Allocations", path):
            for a in body["Allocations"]:
                r["invoice"][a["Invoice"]["InvoiceID"]]["balance"] -= a["Amount"]
                r["credit"][m[1]]["balance"] -= a["Amount"]
            return ok({"Allocations": body["Allocations"]})
        if m := re.fullmatch(r"/Invoices/(\d+)", path):
            if method == "POST":
                r["invoice"][m[1]]["Status"] = body["Invoices"][0]["Status"]
            return ok({"Invoices": [self._xero(r["invoice"][m[1]])]})
        raise AssertionError(f"unexpected call to Xero: {method} {path}")

    def _xero(self, x: dict[str, Any]) -> dict[str, Any]:
        paid = [
            {"PaymentID": p["id"], "Amount": p["amount"], "Reference": p["ref"], "Date": "/Date(1797206400000+0000)/"}
            for p in self.rows["payment"].values()
            if p["to"] == x["id"]
        ]
        ids = {"InvoiceID": x["id"], "CreditNoteID": x["id"]}
        return {
            **x,
            **ids,
            "Total": x["total"],
            "AmountDue": x["balance"],
            "RemainingCredit": x["balance"],
            "Payments": paid,
        }


@pytest.fixture(autouse=True)
async def nothing_left_over(services: Services) -> None:
    """Another test's work would call these pretend apps too."""
    async with services.db.session() as s:
        await s.execute(text("DELETE FROM jobs WHERE status = 'queued'"))


@pytest.fixture
def ledgers() -> Iterator[Ledgers]:
    with respx.mock(assert_all_called=False) as mock:
        yield Ledgers(mock)


async def _connect(
    client: httpx.AsyncClient, founder: Any, business: dict[str, Any], app: str, *, write: bool = True
) -> tuple[str, httpx.URL]:
    provider = {"zoho_books": "zoho", "quickbooks": "intuit", "xero": "xero"}[app]
    keys = {"client_id": "client-1", "client_secret": "secret-1"}
    assert (await founder.put(url(business, f"/apps/oauth-clients/{provider}"), json=keys)).status_code == 200
    start = await founder.post(url(business, f"/apps/{app}/connect"), json={"write": write})
    page = httpx.URL(start.json()["url"])
    back = {
        "zoho_books": {"location": "in", "accounts-server": "https://accounts.zoho.in"},
        "quickbooks": {"realmId": REALM},
        "xero": {},
    }[app]
    params = {"code": "c1", "state": page.params["state"], **back}
    res = await client.get("/oauth/apps/callback", params=params, follow_redirects=False)
    assert f"connected={app}" in res.headers["location"], res.headers
    listed = (await founder.get(url(business, f"/apps/{app}"))).json()
    return str(listed["connections"][0]["id"]), page


async def _start(client: httpx.AsyncClient, founder: Any, business: dict[str, Any], app: str) -> dict[str, Any]:
    connection, _ = await _connect(client, founder, business, app)
    res = await founder.put(url(business, "/finance/accounting-app"), json={"connection_id": connection})
    assert res.status_code == 200, res.text
    return dict(res.json())


async def _invoice(
    services: Services,
    business: dict[str, Any],
    *,
    amount: int = 100_000,
    tax: int = 1800,
    email: str = "ann@x.example",
) -> Invoice:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        (await books.setup(s, biz)).tax_rate_bp = tax
        contact = await s.scalar(select(Contact).where(Contact.email == email))
        if contact is None:
            contact = Contact(business_id=bid, email=email, name="Ann O'Hara", stage="customer")
            s.add(contact)
            await s.flush()
        lines = [{"description": "Wedding cake", "quantity": 2, "unit_minor": amount // 2}]
        inv, _ = await fin.create_invoice(
            s, biz, source_key=f"t:{uuid.uuid4()}", lines=lines, currency="INR", contact_id=contact.id
        )
        await fin.issue(s, biz, inv, actor=fin.AGENT)
        s.expunge(inv)
        return inv


async def _pay(services: Services, business: dict[str, Any], inv: Invoice, amount: int, key: str = "pay_1") -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        meta = {"invoice_id": str(inv.id)}
        await record_payment(
            s,
            biz,
            provider="razorpay",
            external_id=key,
            amount_minor=amount,
            currency="INR",
            contact_id=inv.contact_id,
            meta=meta,
        )


async def _work(services: Services) -> None:
    for _ in range(8):
        async with services.db.session() as s:
            await s.execute(text("UPDATE jobs SET run_at = now() WHERE status = 'queued' AND run_at > now()"))
        if await Worker(services).run_until_idle() == 0:
            return


async def _sync(services: Services, business: dict[str, Any]) -> None:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        for link in (await s.execute(select(BookLink).where(BookLink.next_try_at.is_not(None)))).scalars():
            link.next_try_at = utcnow()
        await books_sync._ask_for_run(s, uuid.UUID(business["id"]), uuid.uuid4().hex)
    await _work(services)


async def _rows(services: Services, business: dict[str, Any], model: Any, *where: Any) -> list[Any]:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        return list((await s.execute(select(model).where(*where))).scalars())


async def _view(founder: Any, business: dict[str, Any]) -> dict[str, Any]:
    return dict((await founder.get(url(business, "/finance/accounting-app"))).json())


# ---------------------------------------------------------------- signing in


async def test_zoho_signs_in_and_refreshes_in_the_customers_own_region(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    connection, page = await _connect(client, founder, business, "zoho_books")
    assert page.host == "accounts.zoho.com", "Zoho sends people on to their region from here"
    assert "ZohoBooks.invoices.CREATE" in page.params["scope"] and "fullaccess" not in page.params["scope"]
    assert ledgers.tokens == ["accounts.zoho.in/oauth/v2/token"]
    [row] = await _rows(services, business, AppConnection)
    assert row.account == "Sweet Cakes" and row.settings["companies"][0] == {"id": ZOHO_ORG, "name": "Sweet Cakes"}

    ledgers.expired = True
    sender = AppClient(services, uuid.UUID(business["id"]), row)
    res = await sender.send("GET", "https://www.zohoapis.in/books/v3/organizations")
    assert res.status_code == 200 and ledgers.tokens[1:] == ["accounts.zoho.in/oauth/v2/token"], connection


async def test_a_made_up_region_never_gets_our_secret(
    client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    keys = {"client_id": "client-1", "client_secret": "secret-1"}
    await founder.put(url(business, "/apps/oauth-clients/zoho"), json=keys)
    start = await founder.post(url(business, "/apps/zoho_books/connect"))
    state = httpx.URL(start.json()["url"]).params["state"]
    params = {"code": "c", "state": state, "accounts-server": "https://accounts.zoho.in.evil.example"}
    await client.get("/oauth/apps/callback", params=params, follow_redirects=False)
    assert ledgers.tokens == ["accounts.zoho.com/oauth/v2/token"]


async def test_reading_access_is_not_enough_to_copy_into_it(
    client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    connection, page = await _connect(client, founder, business, "xero", write=False)
    assert "accounting.invoices.read" in page.params["scope"].split()
    res = await founder.put(url(business, "/finance/accounting-app"), json={"connection_id": connection})
    assert res.status_code == 422 and res.json()["code"] == "app_needs_write"


# ---------------------------------------------------------------- the whole way, in each app


@pytest.mark.parametrize("which", APPS)
async def test_invoices_and_payments_arrive_once_and_the_accountants_payments_come_back(
    which: str, services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    first = await _invoice(services, business)  # issued today, before it was turned on: still from the chosen day
    set_up = await _start(client, founder, business, which)
    assert set_up["missing"] == [] and set_up["active"] and set_up["company"] == "Sweet Cakes"
    await _work(services)
    [there] = ledgers.rows["invoice"].values()
    assert there["total"] == 1180.0 and len(ledgers.rows["customer"]) == 1

    await _pay(services, business, first, 50_000)
    second = await _invoice(services, business, amount=20_000)
    await _sync(services, business)
    assert len(ledgers.rows["invoice"]) == 2 and len(ledgers.rows["customer"]) == 1, "one customer, two invoices"
    [paid] = ledgers.rows["payment"].values()
    assert (paid["to"], paid["amount"], there["balance"]) == (there["id"], 500.0, 680.0)

    ledgers.accountant_records(there["id"], 680.0)
    await _sync(services, business)
    [mine] = await _rows(services, business, Invoice, Invoice.id == first.id)
    assert mine.status == "paid" and mine.paid_minor == 118_000
    [back] = await _rows(services, business, Payment, Payment.provider == which)
    assert back.amount_minor == 68_000

    before = {k: len(v) for k, v in ledgers.rows.items()}
    await _sync(services, business)
    assert {k: len(v) for k, v in ledgers.rows.items()} == before, "nothing is copied twice or sent back"
    assert len(await _rows(services, business, Payment)) == 2

    res = await founder.post(url(business, f"/finance/invoices/{second.id}/void"))
    assert res.status_code == 200, res.text
    await _sync(services, business)
    other = next(i for i in ledgers.rows["invoice"].values() if i["id"] != there["id"])
    assert (other.get("Status") or other["status"]).lower() in ("void", "voided")
    view = await _view(founder, business)
    assert view["copied"] == {"customer": 1, "invoice": 2, "payment": 1, "void": 1}
    assert view["problems"] == [] and view["last_error"] is None


@pytest.mark.parametrize("which", APPS)
async def test_credit_notes_come_off_the_invoice_there_too(
    which: str, services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    inv = await _invoice(services, business)
    await _start(client, founder, business, which)
    await _work(services)
    res = await founder.post(
        url(business, f"/finance/invoices/{inv.id}/credit-notes"), json={"amount_minor": 11_800, "reason": "Late"}
    )
    decision = res.json()["decision_id"]
    approved = await founder.post(url(business, f"/decisions/{decision}/approve"), json={})
    assert approved.status_code == 200, approved.text
    await _work(services)  # the decision is carried out
    await _sync(services, business)
    [note], [there] = ledgers.rows["credit"].values(), ledgers.rows["invoice"].values()
    assert note["total"] == 118.0 and note["balance"] == 0 and there["balance"] == 1062.0
    await _sync(services, business)
    assert len(ledgers.rows["credit"]) == 1 and (await _view(founder, business))["problems"] == []
    assert await _rows(services, business, Payment) == [], "a credit note there isn't money here"


@pytest.mark.parametrize("which", APPS)
async def test_a_crash_after_creating_finds_it_again(
    which: str, services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    inv = await _invoice(services, business)
    await _start(client, founder, business, which)
    await _pay(services, business, inv, 50_000)
    await _work(services)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        for link in (await s.execute(select(BookLink))).scalars():
            await s.delete(link)  # as if the answer never reached us
    await _sync(services, business)
    assert {k: len(v) for k, v in ledgers.rows.items()} == {"customer": 1, "invoice": 1, "credit": 0, "payment": 1}
    assert len(await _rows(services, business, BookLink, BookLink.status == "done")) == 3


# ---------------------------------------------------------------- what can go wrong


@pytest.mark.parametrize("which", APPS)
async def test_a_refusal_is_shown_in_the_apps_words_and_tried_again(
    which: str, services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    await _start(client, founder, business, which)
    await _invoice(services, business)
    ledgers.refuse = "This period is locked"
    await _work(services)
    await _sync(services, business)
    [problem] = (await _view(founder, business))["problems"]
    assert problem["why"] == "This period is locked" and not problem["in_the_app"]
    told = await _rows(services, business, Notification, Notification.kind == "books.stuck")
    assert len(told) == 1, "said once, not every hour"
    for _ in range(books_sync.MAX_TRIES):
        await _sync(services, business)
    tried = len(ledgers.calls)
    await _sync(services, business)
    assert not [c for c in ledgers.calls[tried:] if c[0] != "GET"], "it stops asking by itself after a while"
    ledgers.refuse = None
    res = await founder.post(url(business, f"/finance/accounting-app/problems/{problem['id']}/retry"))
    assert res.status_code == 202
    await _work(services)
    assert len(ledgers.rows["invoice"]) == 1 and (await _view(founder, business))["problems"] == []
    keys = [p.get("requestid") or h.get("idempotency-key") for m, _, _, p, h in ledgers.calls if m != "GET"]
    if which != "zoho_books":
        assert len(set(keys)) == len(keys), "a fixed request isn't answered with the old refusal"


async def test_a_number_the_accountant_already_used_is_left_alone(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    await _start(client, founder, business, "zoho_books")
    inv = await _invoice(services, business)
    theirs = {"number": inv.number, "ref": "theirs", "total": 5.0, "balance": 5.0, "status": "sent"}
    ledgers._add("invoice", theirs)
    await _work(services)
    [problem] = (await _view(founder, business))["problems"]
    assert "already has a different" in problem["why"] and len(ledgers.rows["invoice"]) == 1


async def test_a_different_total_is_pointed_out(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    await _start(client, founder, business, "quickbooks")
    ledgers.tax_bp = 1200
    await _invoice(services, business)
    await _work(services)
    await _sync(services, business)
    [problem] = (await _view(founder, business))["problems"]
    assert problem["in_the_app"] and "1,120" in problem["why"] and "1,180" in problem["why"]
    assert len(ledgers.rows["invoice"]) == 1
    await founder.post(url(business, f"/finance/accounting-app/problems/{problem['id']}/retry"))
    assert (await _view(founder, business))["problems"] == [], "the owner has looked at it"


async def test_a_busy_app_is_asked_again_later_and_nothing_is_blamed(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    await _start(client, founder, business, "zoho_books")
    await _invoice(services, business)
    ledgers.busy = True
    await Worker(services).run_until_idle()
    async with services.db.session() as s:
        await s.execute(text("UPDATE jobs SET run_at = now() WHERE status = 'queued' AND run_at > now()"))
    await Worker(services).run_until_idle()
    assert await _rows(services, business, BookLink) == []
    ledgers.busy = False
    await _work(services)  # the same job, put off, not lost
    assert len(ledgers.rows["invoice"]) == 1


async def test_it_waits_for_the_answers_only_the_owner_has(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    await _invoice(services, business, tax=500)  # the app has no 5% tax
    first = await _start(client, founder, business, "xero")
    assert first["missing"] == ["tax 5%"] and not first["active"]
    assert first["chosen"]["sales"] == "200" and first["chosen"]["deposit"] == "b1", "the rest is filled in"
    await _sync(services, business)
    assert ledgers.rows["invoice"] == {}
    [sync] = await _rows(services, business, BookSync)
    body = {"connection_id": str(sync.connection_id), "taxes": {"500": "TAX18"}}
    second = (await founder.put(url(business, "/finance/accounting-app"), json=body)).json()
    assert second["missing"] == [] and second["active"]
    assert {t["id"] for t in second["options"]["taxes"]} == {"TAX18"}


async def test_only_invoices_from_the_chosen_day_are_copied_and_turning_off_stops_it(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    old = await _invoice(services, business)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        row = await s.get(Invoice, old.id)
        assert row is not None and row.issue_date is not None
        row.issue_date -= timedelta(days=60)
    await _start(client, founder, business, "zoho_books")
    await _work(services)
    assert ledgers.rows["invoice"] == {}
    assert (await founder.delete(url(business, "/finance/accounting-app"))).status_code == 204
    await _invoice(services, business)
    await _work(services)
    assert ledgers.rows["invoice"] == {}


def test_american_sales_tax_goes_in_as_our_amount() -> None:
    class Client:
        settings = {"companies": [{"id": REALM, "name": "Cakes", "country": "US"}]}

    app = acc.QuickBooks(Client(), REALM, {"sales": "1"})  # type: ignore[arg-type]
    day = utcnow().date()
    doc = acc.DocOut(uuid.uuid4(), "INV-1", "7", "USD", day, day, [acc.LineOut("Cake", 1, 10_000)], 10_825, "3")
    body = app._doc(doc)
    assert body["TxnTaxDetail"] == {"TxnTaxCodeRef": {"value": "3"}, "TotalTax": 8.25}
    assert body["Line"][0]["SalesItemLineDetail"]["TaxCodeRef"] == {"value": "TAX"}
    assert "GlobalTaxCalculation" not in body


def test_amounts_survive_the_trip_in_every_kind_of_currency() -> None:
    for currency, amount in (("INR", 1), ("USD", 123_456_789), ("JPY", 1_050), ("KWD", 12_345)):
        assert acc.minor(acc.money(amount, currency), currency) == amount


@pytest.mark.parametrize("which", APPS)
async def test_the_ai_asks_the_right_company_in_general_calls_too(
    which: str, services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    await _connect(client, founder, business, which)
    [row] = await _rows(services, business, AppConnection)
    ask = {
        "zoho_books": {"path": "/settings/taxes"},
        "quickbooks": {"path": "/query", "query": {"query": "select * from Item", "minorversion": "75"}},
        "xero": {"path": "/Accounts"},
    }[which]
    out = await dynamic.call_api_request(services, uuid.UUID(business["id"]), row, ask)
    assert out["status"] == 200, out


async def test_two_workers_refresh_a_sign_in_once(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], ledgers: Ledgers
) -> None:
    await _connect(client, founder, business, "quickbooks")
    [row] = await _rows(services, business, AppConnection)
    two = [AppClient(services, uuid.UUID(business["id"]), row) for _ in range(2)]
    for one in two:
        await one.token()
    signed_in = len(ledgers.tokens)
    await asyncio.gather(*(one._refresh() for one in two))
    assert len(ledgers.tokens) == signed_in + 1 and await two[0].token() == await two[1].token()


@pytest.mark.parametrize(
    ("which", "asked", "answer", "base"),
    [
        (
            "mailchimp",
            "https://login.mailchimp.com/oauth2/metadata",
            {"dc": "us7", "accountname": "Cakes", "api_endpoint": "https://us7.api.mailchimp.com"},
            "https://us7.api.mailchimp.com/3.0",
        ),
        (
            "docusign",
            "https://account.docusign.com/oauth/userinfo",
            {"accounts": [{"account_id": "acc", "base_uri": "https://eu.docusign.net", "account_name": "Cakes"}]},
            "https://eu.docusign.net/restapi/v2.1/accounts/acc",
        ),
    ],
)
async def test_apps_with_a_server_per_account_are_asked_where_it_is(
    which: str, asked: str, answer: dict[str, Any], base: str, services: Services
) -> None:
    app = APPS_BY_KEY[which]
    with respx.mock:
        respx.get(asked).mock(return_value=ok(answer))
        name, known = await _identify(services.http, app, {"access_token": "t"}, {})
    assert name == "Cakes" and app.api is not None and dynamic._fill(app.api["base"], known) == base
