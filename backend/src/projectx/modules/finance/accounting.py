"""Writing to the accounting app a business's accountant uses: Zoho Books, QuickBooks Online or Xero, in one shape.

Each can: say what it has to choose from (companies, income and bank accounts, taxes), find or create a customer, add an
invoice, credit note or payment, void an invoice, and say where an invoice stands. Everything that creates looks first,
so a call repeated after a crash finds what it made instead of making it twice.

Formats: Zoho Books (zoho.com/books/api/v3) and Xero (github.com/XeroAPI/Xero-OpenAPI) were read on 2026-12-17.
QuickBooks' reference can't be read without signing in; its formats were checked on 2026-12-18 against Intuit's own SDK
(`ipp-v3-java-data` and `-devkit` 6.7.0): fields, values, address, minor version 75 and `requestid` match. The SDK
voids with `include=void`; this sends `operation=void`, the form the API reference gives for an invoice.
"""

from __future__ import annotations

import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx

from projectx.kernel.money import Money
from projectx.spine.apps.service import AppClient


class Refused(Exception):
    """The accounting app didn't accept it; the message is its own explanation and is shown to the owner."""


class SlowDown(Exception):
    """Too many calls for now."""

    def __init__(self, seconds: float) -> None:
        super().__init__(f"wait {seconds:.0f}s")
        self.seconds = seconds


@dataclass(frozen=True)
class Choice:
    id: str
    name: str


@dataclass(frozen=True)
class TaxChoice:
    id: str
    name: str
    rate_bp: int


@dataclass(frozen=True)
class Choices:
    sales: list[Choice] = field(default_factory=list)  # where income goes (QuickBooks: the product or service sold)
    deposit: list[Choice] = field(default_factory=list)  # the account money arrives in
    taxes: list[TaxChoice] = field(default_factory=list)
    needs: tuple[str, ...] = ()  # which of sales and deposit this app can't do without


@dataclass(frozen=True)
class LineOut:
    description: str
    quantity: int
    unit_minor: int


@dataclass(frozen=True)
class DocOut:
    """An invoice or a credit note."""

    local_id: uuid.UUID
    number: str
    customer: str  # the customer's id in the app
    currency: str
    issued: date
    due: date
    lines: list[LineOut]
    total_minor: int
    tax: str | None  # the app's tax, None when nothing is charged
    notes: str = ""
    # India (Zoho Books): the place of supply's state code, the customer's GST treatment and GSTIN.
    place_of_supply: str | None = None
    gst_treatment: str | None = None
    buyer_tax_number: str | None = None


@dataclass(frozen=True)
class Made:
    id: str
    total_minor: int


@dataclass(frozen=True)
class SeenPayment:
    id: str
    amount_minor: int
    day: date | None


@dataclass(frozen=True)
class Seen:
    balance_minor: int
    payments: list[SeenPayment]
    gone: bool = False  # voided or deleted there


def money(amount_minor: int, currency: str) -> float:
    """The app's JSON number for an amount. Built from the exact decimal, so it always reads back as the same amount."""
    return float(Money(amount_minor, currency).major)


def minor(value: Any, currency: str) -> int:
    return Money.from_major(Decimal(str(value or 0)), currency).minor


class Accounting(ABC):
    title = ""

    def __init__(self, client: AppClient, company: str, settings: dict[str, Any]) -> None:
        self.client, self.company, self.settings = client, company, settings
        self.attempt = 0  # how often this record was refused before; see _key

    def _key(self, what: str, local_id: uuid.UUID) -> str:
        """The app's own guard against doing one thing twice. It changes after a refusal, or the app would repeat its
        old answer once the reason is fixed."""
        return f"{what}{self.attempt}-{local_id.hex}"

    @abstractmethod
    async def choices(self) -> Choices: ...

    @abstractmethod
    async def customer(self, local_id: uuid.UUID, name: str, email: str | None, currency: str) -> str: ...

    @abstractmethod
    async def invoice(self, doc: DocOut) -> Made: ...

    @abstractmethod
    async def void(self, external_id: str) -> None: ...

    @abstractmethod
    async def payment(
        self, local_id: uuid.UUID, doc: str, customer: str, amount_minor: int, currency: str, day: date, how: str
    ) -> str: ...

    @abstractmethod
    async def credit(self, doc: DocOut, invoice: str, applied_minor: int) -> Made: ...

    @abstractmethod
    async def look(self, external_id: str, currency: str) -> Seen: ...

    async def _json(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        headers = {"Accept": "application/json", **(kwargs.pop("headers", None) or {})}
        res = await self.client.send(method, url, headers=headers, **kwargs)
        if res.status_code == 429:
            raise SlowDown(_retry_after(res))
        try:
            body = res.json() if res.content else {}
        except ValueError:
            body = {}
        if res.status_code >= 500:
            raise SlowDown(300)  # their side is down: the same thing is tried again later
        if res.status_code >= 400:
            raise Refused(self._problem(body) or f"{self.title} answered {res.status_code}")
        return body if isinstance(body, dict) else {}

    def _problem(self, body: Any) -> str | None:
        return None


def _retry_after(res: httpx.Response) -> float:
    try:
        return min(max(float(res.headers.get("retry-after", "60")), 5), 3600)
    except ValueError:
        return 60


def taken(title: str, number: str) -> Refused:
    return Refused(
        f"{title} already has a different {number}. Change the invoice prefix in Finance settings, so that the numbers "
        "don't clash."
    )


# ---------------------------------------------------------------- Zoho Books


class ZohoBooks(Accounting):
    title = "Zoho Books"

    async def _call(self, method: str, path: str, body: dict[str, Any] | None = None, **params: Any) -> dict[str, Any]:
        host = str(self.client.settings.get("api_domain") or "https://www.zohoapis.com")
        params["organization_id"] = self.company
        return await self._json(method, f"{host}/books/v3{path}", params=params, json=body)

    def _problem(self, body: Any) -> str | None:
        return str(body["message"]) if isinstance(body, dict) and body.get("message") else None

    async def choices(self) -> Choices:
        taxes = (await self._call("GET", "/settings/taxes", per_page=200)).get("taxes", [])
        return Choices(
            taxes=[
                TaxChoice(str(t["tax_id"]), str(t["tax_name"]), round(Decimal(str(t["tax_percentage"])) * 100))
                for t in taxes
                if t.get("status", "active").lower() == "active"
            ]
        )

    async def customer(self, local_id: uuid.UUID, name: str, email: str | None, currency: str) -> str:
        find: dict[str, Any] = {"contact_type": "customer", **({"email": email} if email else {"contact_name": name})}
        found = (await self._call("GET", "/contacts", None, **find)).get("contacts", [])
        if found:
            return str(found[0]["contact_id"])
        body: dict[str, Any] = {"contact_name": name[:200], "contact_type": "customer"}
        if email:
            first, _, last = name.partition(" ")
            body["contact_persons"] = [
                {"first_name": first[:100], "last_name": last[:100], "email": email, "is_primary_contact": True}
            ]
        return str((await self._call("POST", "/contacts", body))["contact"]["contact_id"])

    def _doc(self, doc: DocOut) -> dict[str, Any]:
        line: dict[str, Any] = {"tax_id": doc.tax} if doc.tax else {}
        if self.settings.get("sales"):
            line["account_id"] = self.settings["sales"]
        return {
            "customer_id": doc.customer,
            "date": doc.issued.isoformat(),
            "is_inclusive_tax": False,
            "line_items": [
                {
                    "name": item.description[:100],
                    "description": item.description,
                    "quantity": item.quantity,
                    "rate": money(item.unit_minor, doc.currency),
                    **line,
                }
                for item in doc.lines
            ],
            "reference_number": doc.local_id.hex,
            **self._gst(doc),
        }

    @staticmethod
    def _gst(doc: DocOut) -> dict[str, Any]:
        """Zoho Books India works out CGST and SGST or IGST from the place of supply, so it must be told it."""
        out: dict[str, Any] = {}
        if doc.place_of_supply:
            out["place_of_supply"] = doc.place_of_supply
        if doc.gst_treatment:
            out["gst_treatment"] = doc.gst_treatment
        if doc.buyer_tax_number:
            out["gst_no"] = doc.buyer_tax_number
        return out

    async def invoice(self, doc: DocOut) -> Made:
        found = (await self._call("GET", "/invoices", invoice_number=doc.number)).get("invoices", [])
        row = next((i for i in found if i.get("invoice_number") == doc.number), None)
        if row is not None and row.get("reference_number") != doc.local_id.hex:
            raise taken(self.title, doc.number)
        if row is None:
            body = self._doc(doc) | {"invoice_number": doc.number, "due_date": doc.due.isoformat()}
            made = await self._call("POST", "/invoices", body, ignore_auto_number_generation="true")
            row = made["invoice"]
        external_id = str(row["invoice_id"])
        if row.get("status") == "draft":  # we sent it already; here it only has to count as sent
            await self._call("POST", f"/invoices/{external_id}/status/sent")
        return Made(external_id, minor(row["total"], doc.currency))

    async def void(self, external_id: str) -> None:
        await self._call("POST", f"/invoices/{external_id}/status/void")

    async def payment(
        self, local_id: uuid.UUID, doc: str, customer: str, amount_minor: int, currency: str, day: date, how: str
    ) -> str:
        found = (await self._call("GET", "/customerpayments", reference_number=local_id.hex)).get(
            "customerpayments", []
        )
        if found:
            return str(found[0]["payment_id"])
        amount = money(amount_minor, currency)
        body = {
            "customer_id": customer,
            "payment_mode": "banktransfer" if how in ("bank", "manual") else "autotransaction",
            "amount": amount,
            "date": day.isoformat(),
            "reference_number": local_id.hex,
            "invoices": [{"invoice_id": doc, "amount_applied": amount}],
        }
        if self.settings.get("deposit"):
            body["account_id"] = self.settings["deposit"]
        return str((await self._call("POST", "/customerpayments", body))["payment"]["payment_id"])

    async def credit(self, doc: DocOut, invoice: str, applied_minor: int) -> Made:
        found = (await self._call("GET", "/creditnotes", creditnote_number=doc.number)).get("creditnotes", [])
        row = next((c for c in found if c.get("creditnote_number") == doc.number), None)
        if row is not None and row.get("reference_number") != doc.local_id.hex:
            raise taken(self.title, doc.number)
        if row is None:
            body = self._doc(doc) | {"creditnote_number": doc.number}
            made = await self._call("POST", "/creditnotes", body, ignore_auto_number_generation="true")
            row = made["creditnote"]
        external_id = str(row["creditnote_id"])
        if minor(row.get("balance", row["total"]), doc.currency) > 0 and applied_minor > 0:
            applied = [{"invoice_id": invoice, "amount_applied": money(applied_minor, doc.currency)}]
            await self._call("POST", f"/creditnotes/{external_id}/invoices", {"invoices": applied})
        return Made(external_id, minor(row["total"], doc.currency))

    async def look(self, external_id: str, currency: str) -> Seen:
        row = (await self._call("GET", f"/invoices/{external_id}"))["invoice"]
        paid = (await self._call("GET", f"/invoices/{external_id}/payments")).get("payments", [])
        return Seen(
            minor(row.get("balance"), currency),
            [
                SeenPayment(
                    str(p["payment_id"]), minor(p.get("amount_applied", p.get("amount")), currency), _day(p.get("date"))
                )
                for p in paid
            ],
            gone=row.get("status") == "void",
        )


# ---------------------------------------------------------------- QuickBooks Online


class QuickBooks(Accounting):
    title = "QuickBooks"
    MINOR_VERSION = "75"

    @property
    def _american(self) -> bool:
        return any(
            c["id"] == self.company and c.get("country") == "US" for c in self.client.settings.get("companies") or []
        )

    async def _call(self, method: str, path: str, body: dict[str, Any] | None = None, **params: Any) -> dict[str, Any]:
        base = f"https://quickbooks.api.intuit.com/v3/company/{self.company}"
        params["minorversion"] = self.MINOR_VERSION
        return await self._json(method, f"{base}{path}", params=params, json=body)

    def _problem(self, body: Any) -> str | None:
        errors = (body.get("Fault") or {}).get("Error") or [{}] if isinstance(body, dict) else [{}]
        said = errors[0].get("Detail") or errors[0].get("Message")
        return str(said) if said else None

    async def _find(self, entity: str, where: str) -> list[dict[str, Any]]:
        query = f"select * from {entity} {where} maxresults 200"  # noqa: S608 - QuickBooks' own language, values quoted
        out = await self._call("GET", "/query", query=query)
        return list((out.get("QueryResponse") or {}).get(entity, []))

    async def choices(self) -> Choices:
        items = await self._find("Item", "where Active = true")
        accounts = await self._find("Account", "where Active = true and AccountType in ('Bank', 'Other Current Asset')")
        rates = {r["Id"]: r for r in await self._find("TaxRate", "where Active = true")}
        taxes = []
        for code in await self._find("TaxCode", "where Active = true"):
            details = (code.get("SalesTaxRateList") or {}).get("TaxRateDetail", [])
            parts = [rates.get((d.get("TaxRateRef") or {}).get("value")) for d in details]
            if parts and all(parts):
                total = sum(Decimal(str(p.get("RateValue") or 0)) for p in parts if p)
                taxes.append(TaxChoice(str(code["Id"]), str(code["Name"]), round(total * 100)))
        return Choices(
            sales=[Choice(str(i["Id"]), str(i["Name"])) for i in items if i.get("Type") in ("Service", "NonInventory")],
            deposit=[Choice(str(a["Id"]), str(a["Name"])) for a in accounts if a.get("AccountType") == "Bank"],
            taxes=taxes,
            needs=("sales",),
        )

    async def customer(self, local_id: uuid.UUID, name: str, email: str | None, currency: str) -> str:
        clean = re.sub(r"[:\t\n]", " ", name).strip()[:400]
        if email and (found := await self._find("Customer", f"where PrimaryEmailAddr = '{_quoted(email)}'")):
            return str(found[0]["Id"])
        if found := await self._find("Customer", f"where DisplayName = '{_quoted(clean)}'"):
            same = (found[0].get("PrimaryEmailAddr") or {}).get("Address", "").lower() == (email or "").lower()
            if same or not email:
                return str(found[0]["Id"])
            clean = f"{clean} ({email})"[:500]  # two people with one name: QuickBooks wants them told apart
        body: dict[str, Any] = {"DisplayName": clean, "CurrencyRef": {"value": currency}}
        if email:
            body["PrimaryEmailAddr"] = {"Address": email}
        return str(
            (await self._call("POST", "/customer", body, requestid=self._key("cust", local_id)))["Customer"]["Id"]
        )

    def _doc(self, doc: DocOut) -> dict[str, Any]:
        def line(item: LineOut) -> dict[str, Any]:
            detail: dict[str, Any] = {
                "ItemRef": {"value": str(self.settings["sales"])},
                "Qty": item.quantity,
                "UnitPrice": money(item.unit_minor, doc.currency),
            }
            if self._american:
                detail["TaxCodeRef"] = {"value": "TAX" if doc.tax else "NON"}
            elif doc.tax:
                detail["TaxCodeRef"] = {"value": doc.tax}
            return {
                "DetailType": "SalesItemLineDetail",
                "Amount": money(item.quantity * item.unit_minor, doc.currency),
                "Description": item.description[:4000],
                "SalesItemLineDetail": detail,
            }

        body: dict[str, Any] = {
            "CustomerRef": {"value": doc.customer},
            "CurrencyRef": {"value": doc.currency},
            "DocNumber": doc.number[:21],
            "TxnDate": doc.issued.isoformat(),
            "Line": [line(item) for item in doc.lines],
            "PrivateNote": f"ref {doc.local_id.hex}",
        }
        if doc.tax and self._american:  # lines only say taxable or not there; the amount is ours, not worked out again
            tax = doc.total_minor - sum(item.quantity * item.unit_minor for item in doc.lines)
            body["TxnTaxDetail"] = {"TxnTaxCodeRef": {"value": doc.tax}, "TotalTax": money(tax, doc.currency)}
        elif doc.tax:
            body["GlobalTaxCalculation"] = "TaxExcluded"
        return body

    async def _once(self, entity: str, path: str, doc: DocOut, extra: dict[str, Any]) -> dict[str, Any]:
        for row in await self._find(entity, f"where DocNumber = '{_quoted(doc.number[:21])}'"):
            if doc.local_id.hex in str(row.get("PrivateNote", "")):
                return row
            raise taken(self.title, doc.number)
        made = await self._call("POST", path, self._doc(doc) | extra, requestid=self._key("doc", doc.local_id))
        return dict(made[entity])

    async def invoice(self, doc: DocOut) -> Made:
        row = await self._once("Invoice", "/invoice", doc, {"DueDate": doc.due.isoformat()})
        return Made(str(row["Id"]), minor(row["TotalAmt"], doc.currency))

    async def void(self, external_id: str) -> None:
        row = (await self._call("GET", f"/invoice/{external_id}"))["Invoice"]
        await self._call("POST", "/invoice", {"Id": external_id, "SyncToken": row["SyncToken"]}, operation="void")

    async def payment(
        self, local_id: uuid.UUID, doc: str, customer: str, amount_minor: int, currency: str, day: date, how: str
    ) -> str:
        ref = local_id.hex[-21:]
        if found := await self._find("Payment", f"where PaymentRefNum = '{ref}'"):
            return str(found[0]["Id"])
        amount = money(amount_minor, currency)
        body: dict[str, Any] = {
            "CustomerRef": {"value": customer},
            "CurrencyRef": {"value": currency},
            "TotalAmt": amount,
            "TxnDate": day.isoformat(),
            "PaymentRefNum": ref,
            "Line": [{"Amount": amount, "LinkedTxn": [{"TxnId": doc, "TxnType": "Invoice"}]}],
        }
        if self.settings.get("deposit"):
            body["DepositToAccountRef"] = {"value": str(self.settings["deposit"])}
        return str((await self._call("POST", "/payment", body, requestid=self._key("pay", local_id)))["Payment"]["Id"])

    async def credit(self, doc: DocOut, invoice: str, applied_minor: int) -> Made:
        row = await self._once("CreditMemo", "/creditmemo", doc, {})
        if applied_minor > 0 and minor(row.get("RemainingCredit", row["TotalAmt"]), doc.currency) > 0:
            amount = money(applied_minor, doc.currency)  # QuickBooks joins the two with a payment of nothing
            link = {
                "CustomerRef": {"value": doc.customer},
                "CurrencyRef": {"value": doc.currency},
                "TotalAmt": 0,
                "TxnDate": doc.issued.isoformat(),
                "Line": [
                    {"Amount": amount, "LinkedTxn": [{"TxnId": invoice, "TxnType": "Invoice"}]},
                    {"Amount": amount, "LinkedTxn": [{"TxnId": str(row["Id"]), "TxnType": "CreditMemo"}]},
                ],
            }
            await self._call("POST", "/payment", link, requestid=self._key("link", doc.local_id))
        return Made(str(row["Id"]), minor(row["TotalAmt"], doc.currency))

    async def look(self, external_id: str, currency: str) -> Seen:
        row = (await self._call("GET", f"/invoice/{external_id}"))["Invoice"]
        ids = [str(t["TxnId"]) for t in row.get("LinkedTxn", []) if t.get("TxnType") == "Payment"]
        paid = []
        for payment_id in ids:
            p = (await self._call("GET", f"/payment/{payment_id}"))["Payment"]
            applied = sum(
                minor(line.get("Amount"), currency)
                for line in p.get("Line", [])
                if any(str(t.get("TxnId")) == external_id for t in line.get("LinkedTxn", []))
            )
            if minor(p.get("TotalAmt"), currency) > 0:  # a payment of nothing only joins a credit note
                paid.append(SeenPayment(payment_id, applied, _day(p.get("TxnDate"))))
        gone = minor(row.get("TotalAmt"), currency) == 0 and "Voided" in str(row.get("PrivateNote", ""))
        return Seen(minor(row.get("Balance"), currency), paid, gone)


def _quoted(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


# ---------------------------------------------------------------- Xero


class Xero(Accounting):
    title = "Xero"
    API = "https://api.xero.com/api.xro/2.0"

    async def _call(
        self, method: str, path: str, body: dict[str, Any] | None = None, *, key: str | None = None, **params: Any
    ) -> dict[str, Any]:
        headers = {"xero-tenant-id": self.company}
        if key:
            headers["Idempotency-Key"] = key
        return await self._json(method, f"{self.API}{path}", params=params, json=body, headers=headers)

    def _problem(self, body: Any) -> str | None:
        if not isinstance(body, dict):
            return None
        words = [e.get("Message") for x in body.get("Elements", []) for e in x.get("ValidationErrors", [])]
        return " ".join(w for w in words if w) or body.get("Detail") or body.get("Message")

    async def choices(self) -> Choices:
        accounts = (await self._call("GET", "/Accounts", where='Status=="ACTIVE"')).get("Accounts", [])
        rates = (await self._call("GET", "/TaxRates")).get("TaxRates", [])
        return Choices(
            sales=[
                Choice(str(a["Code"]), str(a["Name"]))
                for a in accounts
                if a.get("Type") in ("REVENUE", "SALES") and a.get("Code")
            ],
            deposit=[Choice(str(a["AccountID"]), str(a["Name"])) for a in accounts if a.get("Type") == "BANK"],
            taxes=[
                TaxChoice(str(t["TaxType"]), str(t["Name"]), round(Decimal(str(t.get("EffectiveRate") or 0)) * 100))
                for t in rates
                if t.get("Status") == "ACTIVE" and t.get("CanApplyToRevenue")
            ],
            needs=("sales", "deposit"),
        )

    async def customer(self, local_id: uuid.UUID, name: str, email: str | None, currency: str) -> str:
        def where(text: str) -> str:
            return text.replace("\\", "").replace('"', "")

        # ContactNumber is ours: it finds the same person again whatever happens to the name
        rows = (await self._call("GET", "/Contacts", where=f'ContactNumber=="{local_id}"')).get("Contacts", [])
        if not rows and email:
            rows = (await self._call("GET", "/Contacts", where=f'EmailAddress=="{where(email)}"')).get("Contacts", [])
        if rows:
            return str(rows[0]["ContactID"])
        body = {"Name": name[:255], "ContactNumber": str(local_id)}
        if email:
            body["EmailAddress"] = email
            if (await self._call("GET", "/Contacts", where=f'Name=="{where(name[:255])}"')).get("Contacts"):
                body["Name"] = f"{name[:150]} ({email})"[:255]  # Xero wants every name once
        made = await self._call("POST", "/Contacts", {"Contacts": [body]}, key=self._key("contact", local_id))
        return str(made["Contacts"][0]["ContactID"])

    def _doc(self, doc: DocOut) -> dict[str, Any]:
        return {
            "Contact": {"ContactID": doc.customer},
            "Date": doc.issued.isoformat(),
            "CurrencyCode": doc.currency,
            "LineAmountTypes": "Exclusive" if doc.tax else "NoTax",
            "Status": "AUTHORISED",
            "Reference": doc.local_id.hex,
            "LineItems": [
                {
                    "Description": item.description[:4000],
                    "Quantity": item.quantity,
                    "UnitAmount": money(item.unit_minor, doc.currency),
                    "AccountCode": str(self.settings["sales"]),
                    **({"TaxType": doc.tax} if doc.tax else {}),
                }
                for item in doc.lines
            ],
        }

    async def invoice(self, doc: DocOut) -> Made:
        rows = (await self._call("GET", "/Invoices", InvoiceNumbers=doc.number)).get("Invoices", [])
        row = next((i for i in rows if i.get("Status") not in ("VOIDED", "DELETED")), None)
        if row is not None and row.get("Reference") != doc.local_id.hex:
            raise taken(self.title, doc.number)
        if row is None:
            body = self._doc(doc) | {
                "Type": "ACCREC",
                "InvoiceNumber": doc.number,
                "DueDate": doc.due.isoformat(),
                "SentToContact": True,
            }
            made = await self._call("POST", "/Invoices", {"Invoices": [body]}, key=self._key("invoice", doc.local_id))
            row = made["Invoices"][0]
        return Made(str(row["InvoiceID"]), minor(row["Total"], doc.currency))

    async def void(self, external_id: str) -> None:
        body = {"Invoices": [{"InvoiceID": external_id, "Status": "VOIDED"}]}
        await self._call("POST", f"/Invoices/{external_id}", body)

    async def payment(
        self, local_id: uuid.UUID, doc: str, customer: str, amount_minor: int, currency: str, day: date, how: str
    ) -> str:
        row = (await self._call("GET", f"/Invoices/{doc}"))["Invoices"][0]
        for p in row.get("Payments", []):
            if p.get("Reference") == local_id.hex:
                return str(p["PaymentID"])
        body = {
            "Invoice": {"InvoiceID": doc},
            "Account": {"AccountID": str(self.settings["deposit"])},
            "Date": day.isoformat(),
            "Amount": money(amount_minor, currency),
            "Reference": local_id.hex,
        }
        made = await self._call("PUT", "/Payments", {"Payments": [body]}, key=self._key("payment", local_id))
        return str(made["Payments"][0]["PaymentID"])

    async def credit(self, doc: DocOut, invoice: str, applied_minor: int) -> Made:
        where = f'CreditNoteNumber=="{doc.number}"'
        rows = (await self._call("GET", "/CreditNotes", where=where)).get("CreditNotes", [])
        row = next((c for c in rows if c.get("Status") not in ("VOIDED", "DELETED")), None)
        if row is not None and row.get("Reference") != doc.local_id.hex:
            raise taken(self.title, doc.number)
        if row is None:
            body = self._doc(doc) | {"Type": "ACCRECCREDIT", "CreditNoteNumber": doc.number}
            made = await self._call(
                "PUT", "/CreditNotes", {"CreditNotes": [body]}, key=self._key("credit", doc.local_id)
            )
            row = made["CreditNotes"][0]
        external_id = str(row["CreditNoteID"])
        if applied_minor > 0 and minor(row.get("RemainingCredit", row["Total"]), doc.currency) > 0:
            applied = {
                "Amount": money(applied_minor, doc.currency),
                "Date": doc.issued.isoformat(),
                "Invoice": {"InvoiceID": invoice},
            }
            await self._call(
                "PUT",
                f"/CreditNotes/{external_id}/Allocations",
                {"Allocations": [applied]},
                key=self._key("apply", doc.local_id),
            )
        return Made(external_id, minor(row["Total"], doc.currency))

    async def look(self, external_id: str, currency: str) -> Seen:
        row = (await self._call("GET", f"/Invoices/{external_id}"))["Invoices"][0]
        return Seen(
            minor(row.get("AmountDue"), currency),
            [
                SeenPayment(str(p["PaymentID"]), minor(p.get("Amount"), currency), _day(p.get("Date")))
                for p in row.get("Payments", [])
                if p.get("Status", "AUTHORISED") != "DELETED"
            ],
            gone=row.get("Status") in ("VOIDED", "DELETED"),
        )


def _day(value: Any) -> date | None:
    """ "2026-12-17", or Xero's older "/Date(1797465600000+0000)/"."""
    text = str(value or "")
    if m := re.match(r"/Date\((\d+)", text):
        return datetime.fromtimestamp(int(m[1]) / 1000, UTC).date()
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


APPS: dict[str, type[Accounting]] = {"zoho_books": ZohoBooks, "quickbooks": QuickBooks, "xero": Xero}
