"""The business as objects for programs (docs/ONTOLOGY.md): what the open-source Ontology SDK asks, answered from our
own records, by the same rules as our screens. `test_sdk_client.py` does it again with the SDK itself."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, update

from projectx.db.base import Base
from projectx.modules.finance.models import Invoice
from projectx.modules.people.models import Employee
from projectx.modules.strategy.models import Objective
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.modules import load_modules
from projectx.spine.ontology import asks, functions, names, schema, wire
from projectx.spine.ontology.models import SdkKey
from projectx.spine.ontology.schema import Sight
from projectx.spine.policy.actions import get_action
from projectx.spine.tenancy import areas
from projectx.spine.tenancy.models import Membership
from projectx.spine.twin import objects, rows
from projectx.spine.twin.models import Contact
from tests.conftest import Session, new_business, sign_up
from tests.test_ontology import _full_loop


def base(business: dict[str, Any]) -> str:
    return f"/api/v1/b/{business['id']}/sdk/api/v2/ontologies"


def ours(business: dict[str, Any]) -> str:
    return f"{base(business)}/{wire.ontology_rid(uuid.UUID(business['id']))}"


class Program:
    """A program with a key, or a signed-in person's page: it asks the way the SDK does."""

    def __init__(self, who: Any, business: dict[str, Any], key: str | None = None) -> None:
        self.client: httpx.AsyncClient = who.client if isinstance(who, Session) else who
        self.headers = {"authorization": f"Bearer {key}"} if key else {"X-CSRF-Token": who.csrf}
        self.at = ours(business)

    async def get(self, path: str) -> httpx.Response:
        return await self.client.get(self.at + path, headers=self.headers)

    async def post(self, path: str, body: Any) -> httpx.Response:
        return await self.client.post(self.at + path, json=body, headers=self.headers)

    async def load(self, objects_: Any, **more: Any) -> dict[str, Any]:
        out = await self.post("/objectSets/loadObjects", {"objectSet": objects_, "select": [], **more})
        assert out.status_code == 200, out.text
        found: dict[str, Any] = out.json()
        return found

    async def refused(self, path: str, body: Any) -> tuple[int, str]:
        out = await self.post(path, body)
        assert out.status_code >= 400, out.text
        assert out.json()["errorDescription"] and out.json()["errorCode"]
        return out.status_code, out.json()["errorName"]

    async def types(self) -> set[str]:
        return {t["apiName"] for t in (await self.get("/objectTypes")).json()["data"]}


def every(name: str) -> dict[str, Any]:
    return {"type": "base", "objectType": name}


def only(of: dict[str, Any] | str, where: dict[str, Any]) -> dict[str, Any]:
    return {"type": "filter", "objectSet": every(of) if isinstance(of, str) else of, "where": where}


def eq(field: str, value: Any) -> dict[str, Any]:
    return {"type": "eq", "field": field, "value": value}


def follow(of: dict[str, Any], link: str) -> dict[str, Any]:
    return {"type": "searchAround", "objectSet": of, "link": link}


async def _join(services: Services, other: httpx.AsyncClient, business: dict[str, Any], **how: Any) -> Session:
    person = await sign_up(other, name="Second Person")
    async with services.db.session() as s:
        s.add(Membership(user_id=uuid.UUID(person.user["id"]), business_id=uuid.UUID(business["id"]), **how))
    return person


@pytest.fixture
async def another(app: Any) -> Any:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _people(services: Services, business: dict[str, Any], n: int, **more: Any) -> list[uuid.UUID]:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        made = [
            Contact(
                business_id=bid,
                email=f"p{i}-{uuid.uuid4().hex[:6]}@example.com",
                name=f"Person {i:02d}",
                stage="lead",
                **more,
            )
            for i in range(n)
        ]
        s.add_all(made)
        await s.flush()
        return [c.id for c in made]


# ---------------------------------------------------------------- the map


def test_the_map_is_made_from_our_own_and_every_part_of_it_holds() -> None:
    types = schema.all_types()
    assert {t.path for t in types.values()} == {p for t in objects.TYPES for p in t.models}
    assert {t.kind.kind for t in types.values()} == {t.kind for t in objects.TYPES}
    for t in types.values():
        assert t.primary in t.properties and t.title_property in t.properties, t.name
        columns = objects.table(t.path).columns
        for x in t.links.values():
            there = types[x.to]
            assert x.here in columns and x.there in objects.table(there.path).columns, (t.name, x.name)
            assert x.many or x.there == there.key  # "one" always means one: it is found by its own id
        for p in t.properties.values():
            assert not any(h in p.column for h in objects._HIDDEN), (t.name, p.column)
        # Whose rows they are is known for every one: one business's, or shared by the businesses they name.
        assert "business_id" in columns or t.table in rows.SHARED, t.name
        assert "businessId" not in t.properties
    assert names.camel("total_minor") == "totalMinor" and names.pascal("credit_note") == "CreditNote"
    assert types["Invoice"].links["contact"].to == "Client" and types["Client"].links["invoices"].many


def test_which_department_every_type_belongs_to_is_decided() -> None:
    """A new table shows up for a person let into one department only once somebody has said which one it is."""
    undecided = [
        t.table
        for t in schema.all_types().values()
        if t.area is None and t.table.split("_", 1)[0] not in schema.WHOLE_BUSINESS and t.table not in schema.BY_ROW
    ]
    assert undecided == [], "add each to spine/ontology/schema.py"
    assert {t.area for t in schema.all_types().values()} - {None} <= set(areas.AREAS)


def test_every_action_is_one_of_ours_and_names_what_it_is_about() -> None:
    load_modules()
    types = schema.all_types()
    for a in asks.every():
        assert get_action(a.key) is not None, a.key
        assert all(i.of in types for i in a.inputs if i.kind == "object"), a.name
    assert not {"approve", "decide"} & {a.name for a in asks.every()}  # saying yes is for people


async def test_the_whole_map_reads_the_way_the_sdk_takes_it(founder: Any, business: dict[str, Any]) -> None:
    program = Program(founder, business)
    listed = (await founder.client.get(base(business), headers=program.headers)).json()["data"]
    assert listed[0]["rid"] == wire.ontology_rid(uuid.UUID(business["id"]))
    assert (await program.get("")).json()["displayName"] == business["name"]
    full = (await program.get("/fullMetadata")).json()
    assert len(full["objectTypes"]) == len(schema.all_types()) and len(full["actionTypes"]) == len(asks.every())
    invoice = full["objectTypes"]["Invoice"]
    assert invoice["objectType"]["primaryKey"] == "id"
    assert invoice["objectType"]["properties"]["totalMinor"]["dataType"] == {"type": "long"}
    assert invoice["objectType"]["properties"]["dueDate"]["dataType"] == {"type": "date"}
    sides = {x["apiName"]: x for x in invoice["linkTypes"]}
    assert sides["contact"]["cardinality"] == "ONE" and sides["contact"]["foreignKeyPropertyApiName"] == "contactId"
    assert sides["payments"]["cardinality"] == "MANY"
    one = (await program.get("/objectTypes/Invoice/fullMetadata")).json()
    assert one == invoice
    assert (await program.get("/objectTypes/Invoice/outgoingLinkTypes/contact")).json() == sides["contact"]
    some = (await program.post("/metadata", {"objectTypes": ["Deal"], "actionTypes": ["sendInvoice"]})).json()
    assert list(some["objectTypes"]) == ["Deal"] and list(some["actionTypes"]) == ["sendInvoice"]
    assert some["queryTypes"] == {}
    assert (await program.get("/actionTypes/sendInvoice")).json()["parameters"]["invoice"]["dataType"][
        "type"
    ] == "object"


def _value(column: Any, rows_: dict[str, uuid.UUID], business_id: uuid.UUID) -> Any:
    """Something believable for any column, so every type has one full record."""
    kind = type(column.type).__name__
    if column.name == "currency":
        return "INR"
    if column.foreign_keys:
        return {"businesses": business_id, **rows_}.get(next(iter(column.foreign_keys)).column.table.name)
    if kind == "UUID":
        return uuid.uuid4()
    if kind == "JSONB":
        return {"salary_minor": 77_700, "note": "kept"}
    if kind == "ARRAY":
        return ["one", "two"]
    if kind in ("String", "Text", "CITEXT"):
        return ("t" + uuid.uuid4().hex)[: column.type.length or 40]
    if kind == "Boolean":
        return True
    if kind in ("Integer", "BigInteger", "SmallInteger", "Numeric", "Float"):
        return 7
    if kind == "Date":
        return date(2026, 12, 1)
    return datetime(2026, 12, 1, 9, 30, 0, 123456, tzinfo=UTC) if kind == "DateTime" else None


async def test_every_type_can_be_read_and_holds_what_our_own_pages_count(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    """One record of each of the 116 types, every column filled: listed, fetched, sorted, followed, and counted the
    same here as on the Twin's own page."""
    bid = uuid.UUID(business["id"])
    types = schema.all_types()
    wanted = {t.table for t in types.values()}
    made: dict[str, uuid.UUID] = {}
    async with services.db.tenant(bid) as s:
        needed = set(wanted)
        for table in reversed(Base.metadata.sorted_tables):  # …and what they can't be without
            if table.name in needed:
                needed |= {f.column.table.name for c in table.columns if not c.nullable for f in c.foreign_keys}
        for table in Base.metadata.sorted_tables:
            if table.name not in needed - {"businesses", "users"}:
                continue
            ident = uuid.uuid4()
            values = {
                c.name: ident if c.name == "id" else _value(c, made, bid) for c in table.columns if c.computed is None
            }
            if table.name == "contacts":
                values |= {"status": "won", "stage": "customer", "side_state": "at_risk"}
            if table.name == "map_versions":
                values |= {"shape": {}}  # read on every request, so it has to be a map
            await s.execute(table.insert().values(values))
            made[table.name] = ident
    program = Program(founder, business)
    counted = {k["kind"]: k["count"] for k in (await founder.get(f"/api/v1/b/{bid}/twin/kinds")).json()["items"]}
    held: dict[str, int] = {}
    for name, t in types.items():
        page = await program.load(every(name), pageSize=3, orderBy={"fields": [{"field": t.title_property}]})
        held[t.kind.kind] = held.get(t.kind.kind, 0) + int(page["totalCount"])
        for found in page["data"]:
            assert found["__apiName"] == name and found["__title"]
            assert (await program.get(f"/objects/{name}/{found['__primaryKey']}")).json() == found
    assert held == counted and min(held.values()) >= 1
    full = (await program.load(every("Invoice"), pageSize=1, orderBy={"fields": [{"field": "taxRateBp"}]}))["data"][0]
    assert set(full) >= {"totalMinor", "dueDate", "createdAt", "lines"} and full["totalMinor"] == "7"
    assert full["createdAt"] == "2026-12-01T09:30:00.123456Z" and full["dueDate"] == "2026-12-01"


async def test_every_link_can_be_followed_from_every_type(founder: Any, business: dict[str, Any]) -> None:
    program = Program(founder, business)
    count = [{"type": "count", "name": "count"}]
    for name, t in schema.all_types().items():
        for link in t.links.values():
            ask = {"objectSet": follow(every(name), link.name), "aggregation": count, "groupBy": []}
            out = await program.post("/objectSets/aggregate", ask)
            assert out.status_code == 200, (name, link.name, out.text)


# ---------------------------------------------------------------- reading


async def test_from_a_client_to_their_deals_and_invoices(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ids = await _full_loop(services, founder, business)
    program = Program(founder, business)
    client = only("Client", eq("id", str(ids["client"])))
    (deal,) = (await program.load(follow(client, "deals")))["data"]
    assert deal["__primaryKey"] == str(ids["deal"]) and deal["title"] == "Brand refresh"
    assert deal["valueMinor"] == "120000"  # whole money, as text, so nothing is rounded on the way
    (invoice,) = (await program.load(follow(follow(client, "deals"), "invoices")))["data"]
    assert invoice["__primaryKey"] == str(ids["invoice"]) and invoice["status"] == "paid"
    assert json.loads(invoice["lines"])[0]["description"] == "Brand refresh"
    (payment,) = (await program.load(follow(follow(client, "invoices"), "payments")))["data"]
    assert payment["__primaryKey"] == str(ids["payment"])
    (back,) = (await program.load(follow(only("Invoice", eq("status", "paid")), "contact")))["data"]
    assert back["__primaryKey"] == str(ids["client"]) and back["__title"] == "Loop Client"
    said = (await program.get(f"/objects/Deal/{ids['deal']}/links/invoices")).json()
    assert [x["__primaryKey"] for x in said["data"]] == [str(ids["invoice"])]
    one = await program.get(f"/objects/Deal/{ids['deal']}/links/invoices/{ids['invoice']}")
    assert one.json()["number"] == invoice["number"]
    assert (await program.get(f"/objects/Deal/{ids['deal']}/links/invoices/{ids['deal']}")).status_code == 404
    asked = (await program.load(follow(only("Invoice", eq("id", str(ids["invoice"]))), "decisions")))["data"]
    assert "finance.send_invoice" in {d["actionType"] for d in asked}


async def test_filters_mean_what_they_say_also_for_empty_values(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ids = await _people(services, business, 6, source="import")
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        for n, i in enumerate(ids[:4]):
            await s.execute(
                update(Contact)
                .where(Contact.id == i)
                .values(company=["Acme Labs", "acme retail", "Zed", ""][n], lead_score=n * 10, tags=["vip"][: n % 2])
            )
    program = Program(founder, business)

    async def names_of(where: dict[str, Any]) -> list[str]:
        found = await program.load(only("Person", where), orderBy={"fields": [{"field": "name", "direction": "asc"}]})
        assert found["totalCount"] == str(len(found["data"]))
        return [p["name"][-2:] for p in found["data"]]

    def f(kind: str, field: str, value: Any) -> dict[str, Any]:
        return {"type": kind, "field": field, "value": value}

    assert await names_of(eq("company", "Zed")) == ["02"]
    # "Not Zed" is everyone else, the ones without a company too.
    assert await names_of({"type": "not", "value": eq("company", "Zed")}) == ["00", "01", "03", "04", "05"]
    assert await names_of(f("isNull", "company", True)) == ["03", "04", "05"]
    assert await names_of(f("isNull", "company", False)) == ["00", "01", "02"]
    assert await names_of(f("startsWith", "company", "ACME")) == ["00", "01"]
    assert await names_of(f("containsAllTerms", "company", "labs acme")) == ["00"]
    assert await names_of(f("containsAnyTerm", "company", "labs zed")) == ["00", "02"]
    assert await names_of(f("containsAllTermsInOrder", "company", "acme labs")) == ["00"]
    assert await names_of(f("containsAllTermsInOrder", "company", "labs acme")) == []
    assert await names_of(f("containsAllTermsInOrderPrefixLastTerm", "company", "acme re")) == ["01"]
    assert await names_of(f("wildcard", "company", "*c?e*")) == ["00", "01"]
    assert await names_of(f("startsWith", "company", "%")) == []  # a sign, not a wildcard
    assert await names_of(f("containsAnyTerm", "company", ".*")) == []
    assert await names_of(f("in", "company", ["Zed", "Acme Labs"])) == ["00", "02"]
    assert await names_of(f("in", "company", [])) == []
    assert await names_of(f("gte", "leadScore", 10)) == ["01", "02", "03"]
    assert await names_of(f("contains", "tags", "vip")) == ["01", "03"]
    both = {"type": "and", "value": [f("gt", "leadScore", 0), f("lt", "leadScore", 30)]}
    assert await names_of(both) == ["01", "02"]
    either = {"type": "or", "value": [eq("company", "Zed"), f("eq", "leadScore", "30")]}
    assert await names_of(either) == ["02", "03"]
    assert await names_of(eq("id", "not-an-id")) == []
    named = {"type": "eq", "propertyIdentifier": {"type": "property", "apiName": "company"}, "value": "Zed"}
    assert await names_of(named) == ["02"]
    today = date.today()
    assert await names_of(f("lt", "createdAt", f"{today - timedelta(days=2)}T00:00:00Z")) == []

    zed, acme = only("Person", eq("company", "Zed")), only("Person", f("startsWith", "company", "acme"))
    everyone = only("Person", eq("source", "import"))
    for kind, count in (("union", 3), ("intersect", 0)):
        assert (await program.load({"type": kind, "objectSets": [zed, acme]}))["totalCount"] == str(count)
    left = await program.load({"type": "subtract", "objectSets": [everyone, zed]})
    assert left["totalCount"] == "5"  # the ones without a company are not lost
    picked = {"type": "static", "objects": [f"ri.projectx.main.object.Person.{ids[1]}"]}
    assert (await program.load(picked))["data"][0]["name"] == "Person 01"


async def test_pages_follow_each_other_without_a_gap_or_a_repeat(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ids = await _people(services, business, 9)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        for n, i in enumerate(ids):  # equal companies, and some with none: the order must still be one order
            await s.execute(update(Contact).where(Contact.id == i).values(company=[None, "A", "B"][n % 3]))
    program = Program(founder, business)
    for way in ("asc", "desc"):
        order = {"fields": [{"field": "company", "direction": way}]}
        seen: list[str] = []
        token: str | None = None
        while True:
            page = await program.load(every("Person"), orderBy=order, pageSize=2, pageToken=token)
            assert page["totalCount"] == "9" and len(page["data"]) <= 2
            seen += [p.get("company", "-") for p in page["data"]]
            token = page.get("nextPageToken")
            if token is None:
                break
        letters = ["A", "B"] if way == "asc" else ["B", "A"]
        assert seen == [c for c in letters for _ in range(3)] + ["-"] * 3
    first = await program.load(every("Person"), pageSize=4)
    assert [p["__primaryKey"] for p in first["data"]] == sorted(map(str, ids), reverse=True)[:4]  # newest first
    again = {"objectSet": only("Person", eq("company", "A")), "pageToken": first["nextPageToken"]}
    assert await program.refused("/objectSets/loadObjects", again) == (400, "InvalidPageToken")
    few = await program.load(every("Person"), select=["name"], pageSize=1, excludeRid=True)
    assert set(few["data"][0]) == {"__apiName", "__primaryKey", "__title", "name"}


async def test_counting_and_adding_up_is_exact(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    (person,) = await _people(services, business, 1)
    async with services.db.tenant(bid) as s:
        for n, (status, total) in enumerate(
            (("paid", 1000), ("paid", 2001), ("sent", 500), ("draft", 9_007_199_254_740_993))
        ):
            s.add(
                Invoice(
                    business_id=bid, number=f"T-{n}", contact_id=person, source_key=f"t{n}", currency="INR", lines=[],
                    subtotal_minor=total, total_minor=total, status=status, issue_date=date(2026, 11 + n % 2, 5),
                    due_date=date(2026, 12, 20) if n else None,
                )
            )  # fmt: skip
    program = Program(founder, business)

    async def work_out(set_: Any, aggregation: list[Any], by: list[Any]) -> dict[str, Any]:
        out = await program.post(
            "/objectSets/aggregate", {"objectSet": set_, "aggregation": aggregation, "groupBy": by}
        )
        assert out.status_code == 200, out.text
        assert out.json()["accuracy"] == "ACCURATE"
        found: dict[str, Any] = out.json()
        return found

    def total(kind: str, **more: Any) -> dict[str, Any]:
        return {"type": kind, "field": "totalMinor", "name": f"totalMinor.{kind}", **more}

    count = {"type": "count", "name": "count"}
    paid = only("Invoice", eq("status", "paid"))
    (line,) = (await work_out(paid, [count, total("sum"), total("avg"), total("max")], []))["data"]
    assert line == {
        "group": {},
        "metrics": [
            {"name": "count", "value": 2},
            {"name": "totalMinor.sum", "value": 3001},
            {"name": "totalMinor.avg", "value": 1500.5},
            {"name": "totalMinor.max", "value": 2001},
        ],
    }
    (none,) = (await work_out(only("Invoice", eq("status", "void")), [count, total("sum")], []))["data"]
    assert none["metrics"] == [{"name": "count", "value": 0}, {"name": "totalMinor.sum"}]  # nothing, not zero
    by_status = {"type": "exact", "field": "status"}
    groups = await work_out(every("Invoice"), [{**count, "direction": "DESC"}, total("sum")], [by_status])
    assert groups["data"][0]["group"] == {"status": "paid"} and len(groups["data"]) == 3
    top = await work_out(every("Invoice"), [count], [{**by_status, "maxGroupCount": 1}])
    assert len(top["data"]) == 1 and top["excludedItems"] == 2  # what was left out is said
    due = {"type": "exact", "field": "dueDate"}
    assert (await work_out(every("Invoice"), [count], [due]))["excludedItems"] == 1
    empty = await work_out(every("Invoice"), [count], [{**due, "includeNullValues": True}])
    assert {"dueDate": None} in [g["group"] for g in empty["data"]]
    steps = await work_out(paid, [count], [{"type": "fixedWidth", "field": "totalMinor", "fixedWidth": 1000}])
    assert sorted(g["group"]["totalMinor"] for g in steps["data"]) == [1000, 2000]
    ranges = [{"startValue": 0, "endValue": 1000}, {"startValue": 1000, "endValue": 5000}]
    spread = await work_out(every("Invoice"), [count], [{"type": "ranges", "field": "totalMinor", "ranges": ranges}])
    assert {g["group"]["totalMinor"]["startValue"]: g["metrics"][0]["value"] for g in spread["data"]} == {0: 1, 1000: 2}
    months = {"type": "duration", "field": "issueDate", "value": 1, "unit": "MONTHS"}
    by_month = await work_out(every("Invoice"), [count], [months])
    assert sorted(g["group"]["issueDate"] for g in by_month["data"]) == ["2026-11-01", "2026-12-01"]


async def test_what_is_not_supported_is_refused_never_guessed(founder: Any, business: dict[str, Any]) -> None:
    program = Program(founder, business)
    load, add = "/objectSets/loadObjects", "/objectSets/aggregate"
    count = [{"type": "count", "name": "count"}]
    for path, body, name in (
        (load, {"objectSet": every("Nothing")}, "ObjectTypeNotFound"),
        (load, {"objectSet": only("Invoice", eq("nothing", 1))}, "PropertiesNotFound"),
        (load, {"objectSet": only("Invoice", eq("businessId", business["id"]))}, "PropertiesNotFound"),
        (load, {"objectSet": only("Invoice", eq("lines", "x"))}, "PropertiesNotFilterable"),
        (load, {"objectSet": only("Invoice", eq("totalMinor", "12.5"))}, "InvalidPropertyValue"),
        (load, {"objectSet": only("Invoice", eq("totalMinor", 10**30))}, "InvalidPropertyValue"),
        (load, {"objectSet": only("Invoice", eq("dueDate", "soon"))}, "InvalidPropertyValue"),
        (load, {"objectSet": only("Invoice", eq("status", "a\x00b"))}, "InvalidPropertyValue"),
        (load, {"objectSet": only("Invoice", {"type": "regex", "field": "status", "value": "(a+)+$"})}, "NotSupported"),
        (
            load,
            {"objectSet": only("Invoice", {"type": "withinPolygon", "field": "status", "value": []})},
            "NotSupported",
        ),
        (load, {"objectSet": only("Invoice", {"type": "gt", "field": "id", "value": "a"})}, "NotSupported"),
        (load, {"objectSet": {"type": "nearestNeighbors", "objectSet": every("Invoice")}}, "NotSupported"),
        (load, {"objectSet": {"type": "interfaceBase", "interfaceType": "X"}}, "NotSupported"),
        (load, {"objectSet": {"type": "union", "objectSets": [every("Invoice"), every("Deal")]}}, "NotSupported"),
        (load, {"objectSet": follow(every("Invoice"), "nothing")}, "LinkTypeNotFound"),
        (load, {"objectSet": "Invoice"}, "InvalidObjectSet"),
        (load, {"objectSet": every("Invoice"), "orderBy": {"fields": [{"field": "lines"}]}}, "PropertiesNotSortable"),
        (load, {"objectSet": every("Invoice"), "orderBy": {"orderType": "relevance", "fields": []}}, "NotSupported"),
        (load, {"objectSet": every("Invoice"), "pageToken": "made-up"}, "InvalidPageToken"),
        (load, {"objectSet": every("Invoice"), "loadPropertySecurities": True}, "NotSupported"),
        (add, {"objectSet": every("Invoice"), "aggregation": []}, "InvalidAggregation"),
        (add, {"objectSet": every("Invoice"), "aggregation": [{"type": "sum", "field": "status"}]}, "NotSupported"),
        (add, {"objectSet": every("Invoice"), "aggregation": [{"type": "approximatePercentile"}]}, "NotSupported"),
        (
            add,
            {"objectSet": every("Invoice"), "aggregation": count, "groupBy": [{"type": "exact", "field": "lines"}]},
            "NotSupported",
        ),
        ("/objectSets/createTemporary", {"objectSet": every("Invoice")}, "NotSupported"),
        ("/actions/sendInvoice/applyBatch", {"requests": []}, "NotSupported"),
    ):
        assert (await program.refused(path, body))[1] == name, (path, body)
    deep: dict[str, Any] = every("Invoice")
    for _ in range(30):
        deep = only(deep, eq("status", "paid"))
    assert await program.refused(load, {"objectSet": deep}) == (400, "ObjectSetTooLarge")
    missing = await program.get(f"/objects/Invoice/{uuid.uuid4()}")
    assert missing.status_code == 404 and missing.json()["errorName"] == "ObjectNotFound"
    assert missing.json()["errorCode"] == "NOT_FOUND"
    elsewhere = await founder.client.get(f"{base(business)}/ri.other/objectTypes")
    assert elsewhere.status_code == 404 and elsewhere.json()["errorName"] == "OntologyNotFound"
    unread = await founder.client.post(
        ours(business) + load, content="[1", headers={**program.headers, "content-type": "application/json"}
    )
    assert unread.status_code == 400 and unread.json()["errorCode"] == "INVALID_ARGUMENT"


# ---------------------------------------------------------------- who sees what


async def test_another_business_is_never_reached(services: Services, founder: Any, business: dict[str, Any]) -> None:
    other = await new_business(founder)
    (theirs,) = await _people(services, other, 1)
    program = Program(founder, business)
    assert (await program.get(f"/objects/Person/{theirs}")).status_code == 404
    named = {"type": "static", "objects": [f"ri.projectx.main.object.Person.{theirs}"]}
    assert (await program.load(named))["totalCount"] == "0"
    assert (await program.load(every("Person")))["totalCount"] == "0"
    stranger = f"/api/v1/b/{uuid.uuid4()}/sdk/api/v2/ontologies"
    refused = await founder.client.get(stranger)
    assert refused.status_code == 404 and refused.json()["errorCode"] == "NOT_FOUND"


async def test_pay_and_staff_records_are_for_the_owner_and_admins(
    services: Services, founder: Any, business: dict[str, Any], another: httpx.AsyncClient
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        s.add(Employee(business_id=bid, name="Ira", email="ira@example.com", role="Designer", currency="INR",
                       monthly_salary_minor=77_700, start_date=date(2026, 1, 1)))  # fmt: skip
        for metric in ("people.monthly_payroll_minor", "finance.revenue_mtd_minor"):
            s.add(
                Objective(business_id=bid, title=f"Target {metric}", metric=metric, target=5, due_date=date(2027, 1, 1))
            )
        for action in ("people.send_offer", "finance.send_invoice"):
            s.add(
                Decision(business_id=bid, action_type=action, kind="approval", level=1, title=f"Card {action} 77,700",
                         payload={"salary_minor": 77_700, "deep": [{"salary_minor": 77_700}]}, requested_by="t")
            )  # fmt: skip
    owner = Program(founder, business)
    assert (await owner.load(every("Employee")))["data"][0]["monthlySalaryMinor"] == "77700"
    assert (await owner.load(every("Decision")))["totalCount"] == "2"
    editor = Program(await _join(services, another, business, role="editor"), business)
    hidden = {t.name for t in schema.all_types().values() if t.table in objects.ADMINS_ONLY}
    assert {"Employee", "PayrollRun", "Candidate", "Access", "Backup"} <= hidden
    assert await editor.types() == set(schema.all_types()) - hidden
    full = (await editor.get("/fullMetadata")).text
    assert "monthlySalaryMinor" not in full and "rateMinor" not in full and "offerJob" not in full
    assert await editor.refused("/objectSets/loadObjects", {"objectSet": every("Employee")}) == (
        404,
        "ObjectTypeNotFound",
    )
    # …nor by walking there from something they may see.
    around = {"objectSet": follow(every("Contract"), "employee")}
    assert await editor.refused("/objectSets/loadObjects", around) == (404, "LinkTypeNotFound")
    cards = await editor.load(every("Decision"))
    assert [d["actionType"] for d in cards["data"]] == ["finance.send_invoice"]
    assert "77700" not in json.dumps(cards) and "salary" not in json.dumps(cards)
    count = {"objectSet": every("Decision"), "aggregation": [{"type": "count", "name": "count"}], "groupBy": []}
    assert (await editor.post("/objectSets/aggregate", count)).json()["data"][0]["metrics"][0]["value"] == 1
    assert [o["metric"] for o in (await editor.load(every("Objective")))["data"]] == ["finance.revenue_mtd_minor"]


async def test_a_person_let_into_one_department_sees_only_that(
    services: Services, founder: Any, business: dict[str, Any], another: httpx.AsyncClient
) -> None:
    ids = await _full_loop(services, founder, business)
    person = await _join(services, another, business, role="editor", areas=["finance"])
    accountant = Program(person, business)
    seen = await accountant.types()
    assert {"Invoice", "Payment", "Bill", "Decision"} <= seen
    assert not seen & {"Client", "Person", "Deal", "Contract", "Project", "Post", "SkillRule", "Reminder", "Meeting"}
    assert {schema.all_types()[t].area for t in seen} == {"finance", None}
    (invoice,) = (await accountant.load(every("Invoice")))["data"]
    assert invoice["__primaryKey"] == str(ids["invoice"])
    around = {"objectSet": follow(every("Invoice"), "contact")}
    assert await accountant.refused("/objectSets/loadObjects", around) == (404, "LinkTypeNotFound")
    cards = (await accountant.load(every("Decision"), pageSize=100))["data"]
    assert cards and {areas.of_action(d["actionType"]) for d in cards} == {"finance"}
    offered = {a["apiName"] for a in (await accountant.get("/actionTypes")).json()["data"]}
    assert "sendInvoice" in offered and not offered & {"publishContent", "publishWebsite", "offerJob", "changePrice"}
    ask = {"parameters": {"line": "Hour", "newPriceMinor": "1", "why": "x"}}
    assert await accountant.refused("/actions/changePrice/apply", ask) == (404, "ActionTypeNotFound")


def test_what_a_sight_leaves_out_no_link_leads_to() -> None:
    bid = uuid.uuid4()
    for sight in (Sight(bid, "viewer"), Sight(bid, "editor", ("gtm",)), Sight(bid, "admin", ("people",))):
        for t in sight.types.values():
            assert all(x.to in sight.types for x in t.links.values())


# ---------------------------------------------------------------- asking for something


async def _draft(services: Services, business: dict[str, Any]) -> str:
    from projectx.modules.finance.service import create_invoice
    from projectx.spine.tenancy.models import Business

    bid = uuid.UUID(business["id"])
    (person,) = await _people(services, business, 1)
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        inv, _ = await create_invoice(
            s, biz, source_key=f"t:{person}", lines=[{"description": "Work", "unit_minor": 50_000}], contact_id=person
        )
        return str(inv.id)


async def _cards(services: Services, business: dict[str, Any], action: str) -> list[Decision]:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        return list(await s.scalars(select(Decision).where(Decision.action_type == action)))


async def test_asking_for_an_invoice_to_be_sent_waits_for_a_person(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    invoice = await _draft(services, business)
    program = Program(founder, business)
    before = len(await _cards(services, business, "finance.send_invoice"))
    ask = {"parameters": {"invoice": invoice}}
    could = await program.post("/actions/sendInvoice/apply", {**ask, "options": {"mode": "VALIDATE_ONLY"}})
    assert could.json() == {
        "validation": {
            "result": "VALID",
            "submissionCriteria": [],
            "parameters": {"invoice": {"result": "VALID", "evaluatedConstraints": [], "required": True}},
        }
    }
    assert len(await _cards(services, business, "finance.send_invoice")) == before  # finding out changes nothing
    done = (
        await program.post(
            "/actions/sendInvoice/apply", {**ask, "options": {"mode": "VALIDATE_AND_EXECUTE", "returnEdits": "ALL"}}
        )
    ).json()
    assert done["returnValue"]["status"] == "waiting" and "yes" in done["returnValue"]["message"]
    card = next(c for c in await _cards(services, business, "finance.send_invoice") if c.status == "pending")
    assert done["returnValue"]["decisionId"] == str(card.id)
    assert done["edits"]["edits"][0]["primaryKey"] == str(card.id)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        inv = await s.get(Invoice, uuid.UUID(invoice))
        assert inv is not None and inv.status == "draft"  # nothing went out
        told = await s.scalar(select(LedgerEvent).where(LedgerEvent.type == "spine.sdk.asked"))
        assert told is not None and told.data["action"] == "finance.send_invoice" and told.data.get("key_id") is None
    twice = (await program.post("/actions/sendInvoice/apply", ask)).json()
    assert twice["returnValue"]["decisionId"] == str(card.id)  # asked twice is one card
    # The person says yes on the Decisions page, as with any other card.
    said = await founder.post(f"/api/v1/b/{business['id']}/decisions/{card.id}/approve", json={})
    assert said.status_code == 200


async def test_an_action_that_cannot_be_done_says_why_and_leaves_nothing(
    services: Services, founder: Any, business: dict[str, Any], another: httpx.AsyncClient
) -> None:
    invoice = await _draft(services, business)
    program = Program(founder, business)

    async def why(name: str, parameters: dict[str, Any], who: Program = program) -> list[str]:
        out = await who.post(f"/actions/{name}/apply", {"parameters": parameters})
        assert out.status_code == 200, out.text
        said = out.json()
        assert said["validation"]["result"] == "INVALID" and "returnValue" not in said
        return [c["configuredFailureMessage"] for c in said["validation"]["submissionCriteria"]]

    assert await why("sendInvoice", {}) == ["Invoice: this is needed."]
    assert "that you can see" in (await why("sendInvoice", {"invoice": str(uuid.uuid4())}))[0]
    assert (
        "whole number" in (await why("creditInvoice", {"invoice": invoice, "amountMinor": "1.5", "reason": "late"}))[0]
    )
    assert await why("creditInvoice", {"invoice": invoice, "amountMinor": "-5", "reason": "late"})
    assert await why("creditInvoice", {"invoice": invoice, "amountMinor": "500", "reason": "late"})  # not sent yet
    assert await why("changePrice", {"line": "Nothing", "newPriceMinor": 5, "why": "x"}) == [
        "Add the line to the price book first"
    ]
    assert await program.refused("/actions/sendInvoice/apply", {"parameters": {"x": 1}}) == (400, "UnknownParameter")
    assert (await program.refused("/actions/nothing/apply", {"parameters": {}}))[1] == "ActionTypeNotFound"
    viewer = Program(await _join(services, another, business, role="viewer"), business)
    offered = {a["apiName"] for a in (await viewer.get("/actionTypes")).json()["data"]}
    assert "sendInvoice" in offered
    for name in offered:  # may look, may ask for nothing: said before anything is read or tried
        refused = await viewer.post(f"/actions/{name}/apply", {"parameters": {"invoice": invoice}})
        assert refused.status_code == 403 and refused.json()["errorCode"] == "PERMISSION_DENIED", name
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        assert not await s.scalar(
            select(func.count()).select_from(LedgerEvent).where(LedgerEvent.type == "spine.sdk.asked")
        )


async def test_the_other_actions_reach_the_same_doors(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    """A price, a contract, an order, a website: each becomes the card its own screen would make."""
    from projectx.modules.legal.models import Contract
    from projectx.modules.ops.delivery import Vendor
    from projectx.spine.tenancy.models import Business

    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        biz.settings = {**(biz.settings or {}), "sales": {"price_book": {"Hour": 1000}}}
        vendor = Vendor(business_id=bid, name="Paper House", email="paper@example.com", currency="INR")
        contract = Contract(business_id=bid, kind="customer", title="Work", counterparty="Acme", source_key="t",
                            currency="INR", body="We agree.")  # fmt: skip
        s.add_all([vendor, contract])
        await s.flush()
        ids = {"vendor": str(vendor.id), "contract": str(contract.id)}
    program = Program(founder, business)
    due = str(date.today() + timedelta(days=10))
    for name, parameters, key in (
        ("changePrice", {"line": "Hour", "newPriceMinor": "1200", "why": "Costs rose"}, "strategy.change_price"),
        (
            "sendContractForSignature",
            {"contract": ids["contract"], "signers": [{"name": "Bo", "email": "bo@example.com"}]},
            "legal.send_for_signature",
        ),
        (
            "orderFromVendor",
            {"vendor": ids["vendor"], "description": "Paper", "amountMinor": "9000", "dueOn": due},
            "ops.send_purchase_order",
        ),
    ):
        out = (await program.post(f"/actions/{name}/apply", {"parameters": parameters})).json()
        assert out["returnValue"]["status"] == "waiting", (name, out)
        (card,) = await _cards(services, business, key)
        assert str(card.id) == out["returnValue"]["decisionId"] and card.status == "pending"
    bad = {"contract": ids["contract"], "signers": [{"name": "Bo", "email": "nobody"}]}
    said = (await program.post("/actions/sendContractForSignature/apply", {"parameters": bad})).json()
    assert said["validation"]["result"] == "INVALID"


# ---------------------------------------------------------------- functions


async def test_our_built_in_tools_are_functions(founder: Any, business: dict[str, Any]) -> None:
    program = Program(founder, business)
    offered = {q["apiName"]: q for q in (await program.get("/queryTypes")).json()["data"]}
    assert set(offered) == set(functions.every()) and len(offered) > 50
    known = offered["numberMargin"]
    assert known["parameters"]["cost"] == {
        "description": "What it costs you.",
        "dataType": {"type": "double"},
        "required": True,
    }
    given = {"cost": 60, "price": 100}
    out = await program.post("/queries/numberMargin/execute", {"parameters": given})
    assert out.status_code == 200, out.text
    assert "40" in out.json()["value"]["note"]
    wrong = await program.post("/queries/numberMargin/execute", {"parameters": {"nothing": 1}})
    assert wrong.status_code == 400 and wrong.json()["errorName"] == "UnknownParameter"
    said = await program.post("/queries/pdfMerge/execute", {"parameters": {"files": ["made-up"]}})
    assert said.status_code == 400 and "not a file" in said.json()["errorDescription"]
    assert (await program.post("/queries/nothing/execute", {"parameters": {}})).status_code == 404


# ---------------------------------------------------------------- keys


async def _key(founder: Any, business: dict[str, Any], **how: Any) -> dict[str, Any]:
    made = await founder.post(f"/api/v1/b/{business['id']}/sdk-keys", json={"name": "Report", **how})
    assert made.status_code == 201, made.text
    found: dict[str, Any] = made.json()
    return found


async def test_a_key_reads_for_one_business_and_nothing_else(
    services: Services, founder: Any, business: dict[str, Any], another: httpx.AsyncClient
) -> None:
    await _people(services, business, 2)
    key = await _key(founder, business)
    program = Program(another, business, key["key"])
    assert (await program.load(every("Person")))["totalCount"] == "2"
    # Made by the owner, but never an admin: no staff, no pay.
    types = await program.types()
    assert not types & {"Employee", "Candidate", "PayrollRun", "Access", "Backup"} and "Invoice" in types
    refused = await program.refused("/actions/sendInvoice/apply", {"parameters": {"invoice": str(uuid.uuid4())}})
    assert refused == (403, "ApplyActionPermissionDenied")
    held = {"authorization": f"Bearer {key['key']}"}
    for path in ("/decisions", "/twin/kinds", "/finance/invoices", "/sdk-keys", "/export"):
        assert (await another.get(f"/api/v1/b/{business['id']}{path}", headers=held)).status_code == 401, path
    other = await new_business(founder)
    away = await Program(another, other, key["key"]).get("/objectTypes")
    assert away.status_code == 401 and away.json()["errorCode"] == "UNAUTHORIZED"
    for bad in ("pxk_made-up", "something"):
        assert (await Program(another, business, bad).get("/objectTypes")).status_code == 401
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        row = await s.get(SdkKey, uuid.UUID(key["id"]))
        assert row is not None and row.last_used_at is not None
        assert key["key"].encode() not in row.token_hash and row.ending == key["key"][-4:]
        events = list(await s.scalars(select(LedgerEvent).where(LedgerEvent.type == "spine.sdk.key_changed")))
        assert [e.data["status"] for e in events] == ["made"] and key["key"] not in json.dumps(events[0].data)


async def test_a_key_that_may_ask_gets_a_card_and_stops_when_taken_back(
    services: Services, founder: Any, business: dict[str, Any], another: httpx.AsyncClient
) -> None:
    invoice = await _draft(services, business)
    key = await _key(founder, business, can="ask", days=7)
    program = Program(another, business, key["key"])
    out = (await program.post("/actions/sendInvoice/apply", {"parameters": {"invoice": invoice}})).json()
    assert out["returnValue"]["status"] == "waiting"
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        told = await s.scalar(select(LedgerEvent).where(LedgerEvent.type == "spine.sdk.asked"))
        assert told is not None and told.data["key_id"] == key["id"]
    for name in ("offerJob", "removeAccess"):
        assert await program.refused(f"/actions/{name}/apply", {"parameters": {}}) == (404, "ActionTypeNotFound")
    assert (await program.refused("/actions/sendBoardReport/apply", {"parameters": {}}))[0] == 403
    listed = (await founder.get(f"/api/v1/b/{business['id']}/sdk-keys")).json()
    assert listed["items"][0]["status"] == "working" and "key" not in listed["items"][0]
    gone = await founder.post(f"/api/v1/b/{business['id']}/sdk-keys/{key['id']}/take-back")
    assert gone.json()["status"] == "taken_back"
    assert (await program.get("/objectTypes")).status_code == 401


async def test_a_key_ends_with_its_time_and_with_its_maker(
    services: Services, founder: Any, business: dict[str, Any], another: httpx.AsyncClient, app: Any
) -> None:
    bid = uuid.UUID(business["id"])
    admin = await _join(services, another, business, role="admin")
    late, theirs = await _key(founder, business), await _key(admin, business)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as outside:
        assert (await Program(outside, business, late["key"]).get("")).status_code == 200
        assert (await Program(outside, business, theirs["key"]).get("")).status_code == 200
        async with services.db.tenant(bid) as s:
            await s.execute(
                update(SdkKey)
                .where(SdkKey.id == uuid.UUID(late["id"]))
                .values(expires_at=func.now() - timedelta(days=1))
            )
            await s.execute(
                update(Membership)
                .where(Membership.user_id == uuid.UUID(admin.user["id"]), Membership.business_id == bid)
                .values(areas=["finance"])
            )
        assert (await Program(outside, business, late["key"]).get("")).status_code == 401
        assert "Invoice" in (seen := await Program(outside, business, theirs["key"]).types()) and "Person" not in seen
        async with services.db.session() as s:
            member = await s.get(Membership, (uuid.UUID(admin.user["id"]), bid))
            await s.delete(member)
        assert (await Program(outside, business, theirs["key"]).get("")).status_code == 404


async def test_only_the_owner_and_admins_make_keys(
    services: Services, founder: Any, business: dict[str, Any], another: httpx.AsyncClient
) -> None:
    editor = await _join(services, another, business, role="editor")
    at = f"/api/v1/b/{business['id']}/sdk-keys"
    assert (await editor.post(at, json={"name": "Mine"})).status_code == 403
    assert (await editor.get(at)).status_code == 403
    assert (await founder.post(at, json={"name": "Long", "days": 4000})).status_code == 422
    assert (await founder.client.post(at, json={"name": "No token of the page"})).status_code == 403
