"""The open-source Ontology SDK itself, unchanged, against this server: its generator makes a typed client from our
map, TypeScript checks a program written with it (`tests/sdk/check.ts`), and the program runs over a real connection.

It needs Node and `npm ci` in `tests/sdk`. Where they are missing it is skipped, except in the project's own checks on
GitHub, where a skip would hide a break."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from sqlalchemy import update

from projectx.modules.finance.models import Invoice
from projectx.services import Services
from projectx.spine.ontology.wire import ontology_rid
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact
from tests.conftest import new_business
from tests.test_ontology import _full_loop

HERE = Path(__file__).parent / "sdk"
READY = shutil.which("node") is not None and (HERE / "node_modules" / "@osdk" / "client").is_dir()


async def _invoice(services: Services, business: dict[str, Any], number: str) -> str:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        person = Contact(business_id=bid, email=f"{uuid.uuid4().hex[:8]}@example.com", name="Bo", stage="lead")
        s.add(person)
        await s.flush()
        inv = Invoice(
            business_id=bid, number=number, contact_id=person.id, source_key=number, currency="INR",
            lines=[{"description": "Work", "unit_minor": 5000, "quantity": 1, "amount_minor": 5000}],
            subtotal_minor=5000, total_minor=5000, status="draft", issue_date=date(2026, 12, 1),
            due_date=date(2026, 12, 31),
        )  # fmt: skip
        s.add(inv)
        await s.flush()
        return str(inv.id)


@pytest.mark.skipif(not READY and not os.environ.get("CI"), reason="needs node and `npm ci` in tests/sdk")
async def test_the_ontology_sdk_works_against_this_server(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    ids = {k: str(v) for k, v in (await _full_loop(services, founder, business)).items()}
    ids["draft"] = await _invoice(services, business, "D-1")
    ids["hidden"] = await _invoice(services, await new_business(founder), "X-1")
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        s.add_all(
            Contact(
                business_id=bid, email=f"i{n}-{uuid.uuid4().hex[:6]}@example.com", name=f"Person {n:02d}", stage="lead",
                source="import", lead_score=n * 10, company=["Acme", "Zed"][n % 2],
            )
            for n in range(7)
        )  # fmt: skip
        await s.execute(update(Business).where(Business.id == bid).values(name="Practice & Co"))
    edit = f"/api/v1/b/{bid}/map/edit"  # a law firm wrote its cases into its own map
    assert (await founder.post(f"{edit}/pieces/cases")).status_code == 200
    assert (await founder.post(f"{edit}/publish", json={})).status_code == 200
    made = {}
    for can in ("read", "ask"):
        out = await founder.post(f"/api/v1/b/{bid}/sdk-keys", json={"name": can, "can": can, "days": 7})
        made[can] = out.json()["key"]

    # A long keep-alive: TypeScript works for some seconds between the program's first request and its next.
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off", timeout_keep_alive=120)
    server = uvicorn.Server(config)
    running = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(10):
            while not server.started:  # noqa: ASYNC110 - the server has no event to wait on
                await asyncio.sleep(0.05)
        port = server.servers[0].sockets[0].getsockname()[1]
        address = f"http://127.0.0.1:{port}/api/v1/b/{bid}/sdk"
        async with httpx.AsyncClient() as outside:  # over the wire, with a key and nothing else
            held = {"authorization": f"Bearer {made['read']}"}
            assert (await outside.get(f"{address}/api/v2/ontologies", headers=held)).status_code == 200
        ran = await asyncio.create_subprocess_exec(
            "node", "run.mjs", cwd=HERE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            env={
                "PATH": os.environ["PATH"],
                "PX_SDK_ADDRESS": address,
                "PX_SDK_ONTOLOGY": ontology_rid(bid),
                "PX_SDK_KEY": made["read"],
                "PX_SDK_KEY_ASK": made["ask"],
                "PX_SDK_IDS": json.dumps(ids),
            },
        )  # fmt: skip
        said, _ = await asyncio.wait_for(ran.communicate(), 100)
    finally:
        server.should_exit = True
        await running
    assert ran.returncode == 0, said.decode()[-6000:]
    assert len(json.loads(said.decode().strip().splitlines()[-1])) == 11
