"""The compliance calendar: country rules, own rules and licences become tasks in time; filings are recorded with
their reference, misses go to the incident register, and an audit bundle collects a period's records."""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import today_in, utcnow
from projectx.modules.compliance import service as compliance
from projectx.modules.compliance.calendars import CALENDARS, occurrences
from projectx.services import Services
from projectx.spine.incidents import Incident, sweep
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b


def _rule(country: str, key: str) -> Any:
    return next(r for r in CALENDARS[country] if r.key == key)


def test_rules_give_dated_occurrences() -> None:
    gst = occurrences(_rule("IN", "IN.gstr3b"), date(2026, 12, 1), date(2027, 1, 31))
    assert gst == [("2026-11", date(2026, 12, 20)), ("2026-12", date(2027, 1, 20))]
    vat = occurrences(_rule("GB", "GB.vat"), date(2026, 10, 1), date(2027, 3, 1))
    assert vat == [("2026-Q3", date(2026, 11, 6)), ("2026-Q4", date(2027, 2, 6))]
    assert [d for _, d in occurrences(_rule("US", "US.941"), date(2027, 1, 1), date(2027, 12, 31))] == [
        date(2027, 1, 31),
        date(2027, 4, 30),
        date(2027, 7, 31),
        date(2027, 10, 31),
    ]


async def test_the_calendar_makes_tasks_records_filings_and_misses(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        await s.execute(update(Business).where(Business.id == bid).values(country="IN"))
        biz = await s.get(Business, bid)
        assert biz is not None
        today = today_in(biz.timezone)
    soon = today + timedelta(days=5)
    lic = await founder.post(
        b(business, "/compliance/licences"),
        json={"name": "Trade licence", "number": "TL-1", "authority": "City", "expires_on": soon.isoformat()},
    )
    assert lic.status_code == 201
    rule = await founder.post(
        b(business, "/compliance/rules"),
        json={"key": "shop-act", "title": "Shop Act return", "yearly": [[soon.month, soon.day]], "lead_days": 10},
    )
    assert rule.status_code == 201, rule.text
    bad = await founder.post(b(business, "/compliance/rules"), json={"key": "x1", "title": "No date"})
    assert bad.status_code == 422

    cal = (await founder.get(b(business, "/compliance/calendar"))).json()
    keys = {i["rule_key"] for i in cal["items"]}
    assert "IN.gstr3b" in keys and "custom:shop-act" in keys and any(k.startswith("licence:") for k in keys)

    await compliance.daily(services, bid)
    cal = (await founder.get(b(business, "/compliance/calendar"))).json()["items"]
    renew = next(i for i in cal if i["rule_key"].startswith("licence:"))
    shop = next(i for i in cal if i["rule_key"] == "custom:shop-act")
    assert renew["status"] == "due" and renew["decision_id"] and shop["status"] == "due"
    assert all(i["status"] == "upcoming" for i in cal if i["due_date"] > (today + timedelta(days=14)).isoformat())

    new_expiry = (soon + timedelta(days=365)).isoformat()
    done = await founder.post(
        b(business, f"/decisions/{renew['decision_id']}/approve"),
        json={"result": {"reference": "RCPT-77", "new_expiry": new_expiry}},
    )
    assert done.status_code == 200, done.text
    await Worker(services).run_until_idle()
    cal = (await founder.get(b(business, "/compliance/calendar"))).json()["items"]
    renewed = next(i for i in cal if i["id"] == renew["id"])
    assert renewed["status"] == "filed" and renewed["reference"] == "RCPT-77"
    licences = (await founder.get(b(business, "/compliance/licences"))).json()["items"]
    assert licences[0]["expires_on"] == new_expiry

    async with services.db.tenant(bid) as s:  # the Shop Act return's date passes unfiled
        await s.execute(
            update(compliance.ComplianceItem)
            .where(compliance.ComplianceItem.id == uuid.UUID(shop["id"]))
            .values(due_date=today - timedelta(days=1))
        )
    await compliance.daily(services, bid)
    async with services.db.tenant(bid) as s:
        item = await s.get(compliance.ComplianceItem, uuid.UUID(shop["id"]))
        assert item is not None and item.status == "missed"
        await sweep(s, bid, utcnow())
        missed = await s.scalar(select(Incident).where(Incident.source_type == "compliance_item"))
        assert missed is not None and missed.severity == 1.0


async def test_an_audit_bundle_collects_the_records(services: Services, founder: Any, business: dict[str, Any]) -> None:
    made = await founder.post(
        b(business, "/compliance/audit-bundles"), json={"start": "2026-01-01", "end": "2026-12-31"}
    )
    assert made.status_code == 201, made.text
    assert set(made.json()["contents"]) == {"journal", "invoices", "bills", "bank", "filings", "approvals"}
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        row = await s.get(compliance.AuditBundle, uuid.UUID(made.json()["id"]))
        assert row is not None
    raw, _ = await services.blobs.get(row.blob_key)
    assert sorted(zipfile.ZipFile(io.BytesIO(raw)).namelist()) == [
        "approvals.csv",
        "bank.csv",
        "bills.csv",
        "filings.csv",
        "invoices.csv",
        "journal.csv",
    ]
