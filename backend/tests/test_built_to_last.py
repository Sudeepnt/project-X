"""The product keeps its promises as it grows: new tables, new keys, new models and new migrations can't slip past."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import select, text

from projectx.db.registry import metadata
from projectx.db.rls import RLS_EXEMPT
from projectx.kernel import keys
from projectx.kernel.time import utcnow
from projectx.modules.finance.payments import _sign, _unsign
from projectx.modules.gtm.compliance.service import erase_contact, export_contact
from projectx.modules.gtm.sales import LeadResearch, MeetingNote, Outreach
from projectx.modules.strategy.models import SimQuestion
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine import erasure, retention
from projectx.spine.assistant.models import AssistantTurn
from projectx.spine.gateway.gateway import ModelGateway
from projectx.spine.gateway.models import ModelCall
from projectx.spine.identity.security import csrf_token_for, csrf_valid
from projectx.spine.ledger.service import Actor
from projectx.spine.notifications.models import Notification
from projectx.spine.twin.models import Contact, Deal, Pipeline
from tests.conftest import new_business

# ---------------------------------------------------------------- the platform's secret can be changed


def _settings(secret: str, *old: str) -> Settings:
    return Settings(env="test", secret_key=SecretStr(secret), secret_keys_old=[SecretStr(o) for o in old])


def test_changing_the_secret_breaks_nothing_already_out_there() -> None:
    before, after = _settings("a" * 32), _settings("b" * 32, "a" * 32)
    ids = uuid.uuid4(), uuid.uuid4()
    link = _sign(keys.signing(before, "link"), "pay", *ids)
    assert _unsign(keys.checking(after, "link"), "pay", link) == ids  # a link sent last week still opens
    assert _unsign(keys.checking(_settings("b" * 32), "link"), "pay", link) is None  # unless the old one is dropped
    assert _unsign(keys.checking(after, "link"), "quote", link) is None  # and never as another kind of link
    csrf = csrf_token_for(b"session", keys.signing(before, "session"))
    assert csrf_valid(b"session", csrf, keys.checking(after, "session"))  # nobody is signed out mid-click
    assert keys.signing(after, "link") != keys.signing(before, "link")  # new things use the new secret
    third = _settings("c" * 32, "b" * 32, "a" * 32)
    assert keys.lasting(before, "mail-address") == keys.lasting(after, "mail-address")
    assert keys.lasting(before, "mail-address") == keys.lasting(third, "mail-address")  # stored hashes still match


def test_a_key_for_one_use_is_no_good_for_another() -> None:
    s = _settings("a" * 32)
    made = {use: keys.signing(s, use) for use in ("link", "form", "session", "unsubscribe", "file")}  # type: ignore[arg-type]
    assert len(set(made.values())) == len(made)


def test_nothing_reads_the_secret_directly() -> None:
    root = Path(keys.__file__).parents[1]
    allowed = {"kernel/keys.py", "settings.py"}
    found = [
        str(f.relative_to(root))
        for f in root.rglob("*.py")
        if re.search(r"settings\.secret_key\b", f.read_text()) and str(f.relative_to(root)) not in allowed
    ]
    assert found == [], "use projectx.kernel.keys instead"


# ---------------------------------------------------------------- what is kept, and for how long


def test_every_table_that_only_grows_has_a_decision() -> None:
    ruled = {r.table for r in retention.RULES}
    growing = {n for n, t in metadata.tables.items() if "updated_at" not in t.columns}
    undecided = sorted(growing - ruled - set(retention.KEPT))
    assert undecided == [], "add each to RULES or KEPT in spine/retention.py"
    assert sorted((ruled | set(retention.KEPT)) - set(metadata.tables)) == []  # no leftovers of tables that are gone
    for rule in retention.RULES:
        table = metadata.tables[rule.table]
        assert rule.column in table.columns and all(b in table.columns for b in rule.blank)
        assert all(table.columns[b].nullable for b in rule.blank)
        by_business = "business_id" in table.columns and rule.table not in RLS_EXEMPT
        assert (rule in retention.BUSINESS) == by_business, f"{rule.table} is cleared from the wrong place"


async def test_old_records_go_and_new_ones_stay(services: Services, founder: Any, business: dict[str, Any]) -> None:
    now = utcnow()
    mine, theirs = uuid.UUID(business["id"]), uuid.UUID((await new_business(founder))["id"])
    for bid in (mine, theirs):
        async with services.db.tenant(bid) as s:
            for days in (1, 500):
                at = now - timedelta(days=days)
                s.add(Notification(business_id=bid, kind="note", level="info", title=f"{days} days", created_at=at))
                s.add(
                    ModelCall(
                        business_id=bid, created_at=at, task="t", rung="small", provider="offline", model="m",
                        status="ok", request_hash="h", prompt={"p": days}, response={"r": days}, cost_micro_usd=7,
                    )
                )  # fmt: skip
    cleared = await retention.prune_business(services, mine)
    assert cleared["notifications"] == 1 and cleared["model_calls"] == 1
    for bid, titles in ((mine, {"1 days"}), (theirs, {"1 days", "500 days"})):  # only this business's rows
        async with services.db.tenant(bid) as s:
            assert {t for t in (await s.scalars(select(Notification.title))) if t.endswith("days")} == titles
    async with services.db.tenant(mine) as s:
        calls = (
            await s.execute(select(ModelCall.prompt, ModelCall.cost_micro_usd).order_by(ModelCall.created_at))
        ).all()
    assert calls == [(None, 7), ({"p": 1}, 7)]  # the words went; what it cost stays
    assert "model_calls" not in await retention.prune_business(services, mine)  # done once is done


async def test_the_platforms_own_rows_are_cleared(services: Services) -> None:
    key = f"test:{uuid.uuid4()}"
    async with services.db.session() as s:
        await s.execute(
            text("INSERT INTO auth_throttle (key, window_start, count) VALUES (:k, now() - interval '3 days', 1)"),
            {"k": key},
        )
    assert (await retention.prune_platform(services))["auth_throttle"] >= 1
    async with services.db.session() as s:
        assert await s.scalar(text("SELECT count(*) FROM auth_throttle WHERE key = :k"), {"k": key}) == 0


# ---------------------------------------------------------------- being forgotten


def test_every_table_that_points_at_a_person_has_a_decision() -> None:
    linked = {t.name for t in erasure.linked_tables(metadata)}
    assert sorted(linked - set(erasure.ERASED) - set(erasure.KEPT)) == [], "add each to spine/erasure.py"
    assert sorted((set(erasure.ERASED) | set(erasure.KEPT)) - linked) == []
    assert not set(erasure.ERASED) & set(erasure.KEPT)


async def test_a_forgotten_person_is_gone_from_everywhere(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    email = f"vera-{uuid.uuid4().hex[:8]}@example.com"
    async with services.db.tenant(bid) as s:
        person = Contact(business_id=bid, email=email, name="Vera Quillon", stage="lead")
        s.add(person)
        await s.flush()
        pipeline = await s.scalar(select(Pipeline).limit(1))
        assert pipeline is not None
        s.add_all(
            [
                Deal(
                    business_id=bid, contact_id=person.id, pipeline_id=pipeline.id, title="Vera Quillon: kitchen",
                    stage_key=pipeline.stages[0]["key"], currency="EUR", value_minor=5000, notes="Vera is moving house",
                ),
                LeadResearch(business_id=bid, contact_id=person.id, facts=[{"fact": "Vera likes tea"}]),
                MeetingNote(business_id=bid, contact_id=person.id, text="Vera said yes"),
                Outreach(business_id=bid, contact_id=person.id, subject="Hi Vera", body="Dear Vera"),
                ModelCall(
                    business_id=bid, task="t", rung="small", provider="offline", model="m", status="ok",
                    request_hash="h", prompt={"messages": [f"Write to {email}, Vera"]}, response={"text": "Dear Vera"},
                ),
                AssistantTurn(business_id=bid, text="Call vera quillon tomorrow", reply="I'll remind you"),
                SimQuestion(business_id=bid, text="What if Vera Quillon leaves?", text_hash="h", asked_as="member"),
            ]
        )  # fmt: skip
        cid = person.id
    async with services.db.tenant(bid) as s:
        person = await s.get_one(Contact, cid)
        exported = await export_contact(s, person)
        assert {"gtm_lead_research", "gtm_meeting_notes", "gtm_outreach"} <= set(exported["other_records"])
        await erase_contact(s, person, actor=Actor.system("test"))
    async with services.db.tenant(bid) as s:
        for table in ("contacts", "deals", "gtm_lead_research", "gtm_meeting_notes", "gtm_outreach", "model_calls",
                      "assistant_turns", "strategy_questions"):  # fmt: skip
            left = await s.scalar(text(f"SELECT count(*) FROM {table} t WHERE t::text ILIKE '%vera%'"))  # noqa: S608
            assert left == 0, table
        deal = await s.scalar(select(Deal).where(Deal.contact_id == cid))
        assert deal is not None and deal.value_minor == 5000  # the figures still add up
        assert await s.scalar(select(Outreach.status).where(Outreach.contact_id == cid)) == "skipped"


# ---------------------------------------------------------------- models and their prices


def test_a_model_without_a_price_stops_the_server_outside_development(services: Services) -> None:
    live = {
        "env": "prod", "secret_key": "s" * 40, "vault_master_key": "v" * 44, "base_url": "https://x.example",
        "web_url": "https://x.example", "smtp_host": "smtp.example.com", "openai_compat_base_url": "https://m.example",
    }  # fmt: skip
    with pytest.raises(RuntimeError, match="PX_LLM_PRICES"):
        ModelGateway(Settings(**live, llm_small="openai:brand-new-model"), services.db)  # type: ignore[arg-type]
    ModelGateway(Settings(**live, llm_small="offline:draft-small"), services.db)  # type: ignore[arg-type]
    ModelGateway(Settings(env="test", openai_compat_base_url="https://m.example", llm_small="openai:new"), services.db)


# ---------------------------------------------------------------- migrations that can run while people work

SAFE_FROM = 68  # earlier ones ran before there was anyone to disturb

RISKY = {
    r"op\.alter_column\([^)]*nullable=False": "make a column required in steps: add it empty, fill it, then require it",
    r"op\.alter_column\([^)]*new_column_name": "add a new column and move over; the running version reads the old name",
    r"op\.drop_column\(": "stop using it in one release, drop it in the next: say so with '# released:'",
    r"op\.drop_table\(": "stop using it in one release, drop it in the next: say so with '# released:'",
    r"op\.rename_table\(": "the running version still reads the old name",
}


def _new_migrations() -> list[Path]:
    folder = Path(__file__).parents[1] / "migrations" / "versions"
    return [f for f in sorted(folder.glob("0*.py")) if int(f.name[:4]) >= SAFE_FROM]


def problems(source: str) -> list[str]:
    upgrade = source.split("def upgrade", 1)[1].split("def downgrade", 1)[0]
    found = [why for pattern, why in RISKY.items() if re.search(pattern, upgrade) and "# released:" not in upgrade]
    created = set(re.findall(r'op\.create_table\(\s*"(\w+)"', upgrade))
    for call in re.findall(r"op\.create_index\((.*?)\n?\s*\)\n", upgrade, re.S):
        names = re.findall(r'"(\w+)"', call)
        on = next((n for n in names if n in metadata.tables), None)
        if on and on not in created and "postgresql_concurrently=True" not in call and "# small:" not in upgrade:
            found.append(f"index on {on}: build it with postgresql_concurrently=True in an autocommit_block")
    for call in re.findall(r"op\.add_column\((.*?)\n?\s*\)\n", upgrade, re.S):
        if "nullable=False" in call and "server_default" not in call:
            found.append("a new required column needs a server_default")
    return found


def test_new_migrations_can_run_while_the_product_is_in_use() -> None:
    assert {f.name: p for f in _new_migrations() if (p := problems(f.read_text()))} == {}


def test_the_migration_check_sees_trouble() -> None:
    bad = """
def upgrade() -> None:
    op.create_index("ix_contacts_x", "contacts", ["x"])
    op.add_column("contacts", sa.Column("y", sa.String(), nullable=False))
    op.drop_column("contacts", "z")
def downgrade() -> None: ...
"""
    assert len(problems(bad)) == 3
