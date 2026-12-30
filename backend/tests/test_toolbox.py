"""The toolbox for a business: a person uses a tool, the AI calls one as a function, heavy work waits its turn,
what was made is kept a week, and our own people see how the tools run without seeing anyone's files."""

from __future__ import annotations

import base64
import io
import json
import uuid
import zipfile
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.toolbox import ai, registry, service
from projectx.spine.toolbox.models import ToolRun, ToolUse
from tests import toolbox_samples as s
from tests.conftest import new_business
from tests.test_blueprint_gaps import other_user
from tests.test_human_help import _operator, _staff


def tb(business: dict[str, Any], path: str = "") -> str:
    return f"/api/v1/b/{business['id']}/toolbox{path}"


async def _use(
    who: Any,
    business: dict[str, Any],
    key: str,
    options: dict[str, Any] | None = None,
    files: list[tuple[str, bytes]] | None = None,
    earlier: list[str] | None = None,
) -> Any:
    data: dict[str, Any] = {"options": json.dumps(options or {})}
    if earlier:
        data["earlier"] = earlier
    upload = [("files", (name, content, "application/octet-stream")) for name, content in files or []]
    return await who.post(tb(business, f"/use/{key}"), data=data, files=upload or None)


async def test_the_list_of_tools_and_a_quick_one(founder: Any, business: dict[str, Any]) -> None:
    listed = await founder.get(tb(business))
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert [g["title"] for g in body["groups"]][:3] == ["PDF", "Pictures", "Documents"]
    assert len(body["tools"]) == len(registry.all_tools()) and body["keep_days"] == 7
    merge = next(t for t in body["tools"] if t["key"] == "pdf.merge")
    assert merge["title"] == "Join PDFs into one" and merge["takes_words"] == "PDF" and merge["files"] == [2, 30]
    lock = next(t for t in body["tools"] if t["key"] == "pdf.lock")
    assert lock["options"]["properties"]["password"]["secret"] is True

    res = await _use(founder, business, "number.tax", {"amount": 1180, "rate": 18, "amount_is": "with tax in it"})
    assert res.status_code == 201, res.text
    done = res.json()
    assert done["status"] == "done" and done["by"] == "person" and done["by_name"] == "Ada Founder"
    assert done["facts"]["before_tax"] == "1,000" and done["note"] == "1,000 + 180 tax = 1,180."

    bad = await _use(founder, business, "number.tax", {"amount": -5})
    assert bad.status_code == 422 and "amount" in bad.json()["detail"]
    assert (await _use(founder, business, "no.such")).status_code == 404


async def test_a_file_goes_in_a_file_comes_out_and_feeds_the_next_tool(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    res = await _use(founder, business, "pdf.merge", files=[("a.pdf", s.pdf()), ("b.pdf", s.pdf(2))])
    assert res.status_code == 201, res.text
    made = res.json()
    assert made["status"] == "done" and made["note"] == "2 files joined into one of 5 pages."
    assert [f["name"] for f in made["inputs"]] == ["a.pdf", "b.pdf"]
    (out,) = made["outputs"]
    assert out["name"] == "joined.pdf" and out["kind"] == "pdf" and out["id"] == f"{made['id']}:0"
    fetched = await client.get(out["url"].replace(services.settings.base_url, ""))
    assert fetched.status_code == 200 and fetched.content.startswith(b"%PDF-")

    # what one tool made is handed to the next, by its id
    info = await _use(founder, business, "pdf.info", earlier=[out["id"]])
    assert info.status_code == 201 and info.json()["facts"]["pages"] == 5
    assert (await _use(founder, business, "pdf.info", earlier=["not-an-id:0"])).status_code == 422

    # the files handed in are not kept; what was made is, under this business's own folder
    async with services.db.tenant(bid) as session:
        run = await session.get(ToolRun, uuid.UUID(made["id"]))
        assert run is not None and all("key" not in f for f in run.inputs)
        assert run.outputs[0]["key"].startswith(f"toolbox/{bid}/{run.id}/")
        used = list(await session.scalars(select(LedgerEvent).where(LedgerEvent.type == "spine.toolbox.used")))
    assert [e.data["tool"] for e in used] == ["pdf.merge", "pdf.info"] and used[0].data["files_out"] == 1

    listed = (await founder.get(tb(business, "/uses"))).json()["items"]
    assert [u["tool"] for u in listed] == ["pdf.info", "pdf.merge"]
    assert (await founder.get(tb(business, "/uses?limit=1"))).json()["next_cursor"]

    # a web page or a drawing a tool made is only ever downloaded, never shown by our own address
    asked = (await _use(founder, business, "doc.write", {"text": "# Hi <script>x</script>", "to": "html"})).json()
    await Worker(services).run_until_idle()
    page = (await founder.get(tb(business, f"/uses/{asked['id']}"))).json()
    shown = await client.get(page["outputs"][0]["url"].replace(services.settings.base_url, ""))
    assert shown.headers["content-type"] == "application/octet-stream"

    gone = await founder.client.delete(tb(business, f"/uses/{made['id']}"), headers=founder._h())
    assert gone.status_code == 204
    assert (await founder.get(tb(business, f"/uses/{made['id']}"))).status_code == 404
    with pytest.raises(NotFound):
        await services.blobs.get(run.outputs[0]["key"])


async def test_a_password_is_used_and_then_forgotten(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    res = await _use(founder, business, "pdf.lock", {"password": "s3cret!"}, [("a.pdf", s.pdf())])
    assert res.status_code == 201 and res.json()["status"] == "done"
    async with services.db.tenant(uuid.UUID(business["id"])) as session:
        run = await session.get(ToolRun, uuid.UUID(res.json()["id"]))
        assert run is not None and run.options == {} and "s3cret" not in json.dumps([run.inputs, run.outputs, run.note])
    opened = await _use(founder, business, "pdf.unlock", {"password": "wrong"}, [("l.pdf", s.locked_pdf())])
    assert opened.status_code == 201
    assert opened.json()["status"] == "failed" and opened.json()["error"] == "That is not the password for “l.pdf”."


async def test_heavy_work_waits_its_turn_and_everything_comes_as_one_zip(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    tool = registry.get("pdf.to_pictures")
    assert tool is not None and service.queued(tool)
    res = await _use(founder, business, "pdf.to_pictures", {"type": "jpg"}, [("report.pdf", s.pdf())])
    assert res.status_code == 201, res.text
    waiting = res.json()
    assert waiting["status"] == "waiting" and waiting["outputs"] == []
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as session:
        run = await session.get(ToolRun, uuid.UUID(waiting["id"]))
        assert run is not None
        held = run.inputs[0]["key"]
    assert (await services.blobs.get(held))[0] == s.pdf()

    await Worker(services).run_until_idle()
    done = (await founder.get(tb(business, f"/uses/{waiting['id']}"))).json()
    assert done["status"] == "done" and [f["name"] for f in done["outputs"]] == [
        f"report (page {n}).jpg" for n in (1, 2, 3)
    ]
    with pytest.raises(NotFound):
        await services.blobs.get(held)  # the file handed in is gone as soon as the work is done

    packed = await founder.get(tb(business, f"/uses/{waiting['id']}/zip"))
    assert packed.status_code == 200 and packed.headers["content-type"] == "application/zip"
    assert zipfile.ZipFile(io.BytesIO(packed.content)).namelist() == [f["name"] for f in done["outputs"]]


async def test_the_ai_calls_a_tool_as_a_function(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    listed = (await founder.get(tb(business, "/functions"))).json()["functions"]
    days = next(f for f in listed if f["name"] == "date_between")
    assert days["input_schema"]["required"] == ["start", "end"] and "working days" in days["description"]
    merge = next(f for f in listed if f["name"] == "pdf_merge")
    assert (
        merge["input_schema"]["properties"]["files"]["minItems"] == 2 and "files" in merge["input_schema"]["required"]
    )
    assert "secret" not in json.dumps(listed)  # markers for our own screen are not sent to a model

    # instead of counting days in its head, the model calls the function
    res = await founder.post(
        tb(business, "/functions/date_between"),
        json={"arguments": {"start": "2027-01-01", "end": "2027-01-31", "country": "IN"}, "agent": "assistant"},
    )
    assert res.status_code == 200, res.text
    assert res.json() == {
        "ok": True,
        "note": "30 days, of which 19 working days.",
        "facts": {
            "days": 30,
            "weeks": 4.3,
            "working_days": 19,
            "public_holidays_on_weekdays": ["2027-01-26 Republic Day"],
        },
    }

    # a wrong call is answered, not refused, so the model can put it right
    wrong = await founder.post(tb(business, "/functions/date_between"), json={"arguments": {"start": "soon"}})
    assert wrong.status_code == 200 and wrong.json()["ok"] is False and "start" in wrong.json()["error"]
    unknown = await founder.post(tb(business, "/functions/make_coffee"), json={"arguments": {}})
    assert unknown.json() == {"ok": False, "error": "There is no function called 'make_coffee'."}

    # our own code calls the same way, and hands one function's file to the next
    who = service.Who("ai", None, "gtm.content")
    written = await service.run_now(services, bid, "doc.write", {"text": "# Offer\n\nTwo lines.", "to": "pdf"}, who=who)
    assert written.status == "done" and written.outputs[0]["name"] == "document.pdf"
    async with services.db.tenant(bid) as session:
        read = await ai.call(session, services, bid, "pdf_text", {"files": [f"{written.id}:0"]}, agent="gtm.content")
    assert read["ok"] is True and "Offer" in read["text"] and read["files"][0]["kind"] == "txt"
    with pytest.raises(ValidationFailed, match="needs 2 to 30 files"):
        await service.run_now(services, bid, "pdf.merge", who=who)

    by_ai = (await founder.get(tb(business, "/uses?by=ai"))).json()["items"]
    assert {u["tool"] for u in by_ai} == {"date.between", "doc.write", "pdf.text"} and all(
        u["by"] == "ai" for u in by_ai
    )


async def test_each_person_sees_their_own_and_no_other_business_sees_any(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    res = await _use(founder, business, "text.count", {"text": "one two"})
    use_id = res.json()["id"]
    stranger = await other_user(app, "Stranger")
    theirs = await new_business(stranger)
    assert (await stranger.get(tb(business))).status_code == 404
    assert (await stranger.get(tb(theirs, f"/uses/{use_id}"))).status_code == 404
    assert (await stranger.get(tb(theirs, "/uses"))).json()["items"] == []
    assert (await _use(stranger, theirs, "pdf.info", earlier=[f"{use_id}:0"])).status_code == 422


async def test_files_go_after_a_week_and_a_runaway_is_stopped(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    made = (await _use(founder, business, "code.qr", {"text": "https://example.com"})).json()
    key_before = made["outputs"][0]["url"]
    assert key_before and await service.clear_old(services, bid) == 0
    async with services.db.tenant(bid) as session:
        await session.execute(update(ToolRun).values(created_at=utcnow() - timedelta(days=8)))
    assert await service.clear_old(services, bid) == 1
    after = (await founder.get(tb(business, f"/uses/{made['id']}"))).json()
    assert (
        after["cleared"] is True and after["outputs"][0]["url"] is None and after["outputs"][0]["name"] == "qr code.png"
    )
    assert (await _use(founder, business, "pdf.info", earlier=[f"{made['id']}:0"])).status_code == 422

    monkeypatch.setattr(service, "PER_DAY", 1)
    assert (await _use(founder, business, "text.count", {"text": "a"})).status_code == 201
    stopped = await _use(founder, business, "text.count", {"text": "a"})
    assert stopped.status_code == 402 and "limit" in stopped.json()["detail"]


async def test_our_people_use_the_tools_and_see_how_they_run_but_never_a_clients_work(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    async with services.db.session() as session:
        before = dict(
            (await session.execute(select(ToolUse.by, ToolUse.runs).where(ToolUse.tool == "picture.info"))).all()
        )
    await _use(founder, business, "picture.info", files=[("photo.jpg", s.jpg())])
    assert (await founder.get("/api/v1/bench/toolbox")).status_code == 403

    staff = await _staff(app, services)
    asha = await _operator(app, services, staff, "Asha")
    seen = await asha.get("/api/v1/bench/toolbox")
    assert seen.status_code == 200, seen.text
    body = seen.json()
    row = next(r for r in body["how_they_run"] if r["key"] == "picture.info")
    assert row["runs"] >= before.get("person", 0) + 1 and row["engine"] == "Pillow" and row["average_ms"] is not None
    assert "photo.jpg" not in seen.text and business["id"] not in seen.text
    rust = {e["name"] for e in body["built_on"] if e["written_in"] == "Rust"}
    assert {"oxipng (through pyoxipng)", "calamine (through python-calamine)", "VTracer"} <= rust
    assert all(e["licence"] and e["home"].startswith("https://") for e in body["built_on"])

    data = {"options": json.dumps({"text": "https://example.com", "type": "svg"})}
    made = await asha.post("/api/v1/bench/toolbox/use/code.qr", data=data)
    assert made.status_code == 200, made.text
    out = made.json()
    assert out["status"] == "done" and out["outputs"][0]["name"] == "qr code.svg"
    assert base64.b64decode(out["outputs"][0]["data"]).lstrip().startswith(b"<?xml")
    async with services.db.session() as session:
        staff_runs = await session.scalar(select(ToolUse.runs).where(ToolUse.tool == "code.qr", ToolUse.by == "staff"))
    assert (staff_runs or 0) >= 1


async def test_the_assistant_hands_exact_work_to_a_function_instead_of_guessing(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_assistant import ScriptedModel, _say, plan, step

    # with no model at all, the few plain cases still reach their function
    said = await _say(founder, business, "What is 18% of 2,400?")
    assert said["status"] == "done", said
    (result,) = said["results"]
    assert result["op"] == "use_tool" and result["tool"] == "number.percent" and result["say"] == "18% of 2,400 is 432"
    code = await _say(founder, business, "Make a QR code for https://example.com/menu")
    assert code["results"][0]["files"][0]["name"] == "qr code.png" and code["results"][0]["files"][0]["url"]

    # with a model: it is told the functions, a wrong call is sent back to it in words, and the second try works
    model = ScriptedModel()
    monkeypatch.setattr(services.gateway, "run", model.run)
    tax = {"amount": 1180, "rate": 18, "amount_is": "with tax in it"}
    model.script = [
        plan(step("use_tool", tool="number_tax", tool_input='{"amount": "lots"}')),
        plan(step("use_tool", tool="number_tax", tool_input=json.dumps(tax)), reflection="amount must be a number"),
    ]
    done = await _say(founder, business, "1180 with 18% GST in it: what is it before tax?")
    assert done["status"] == "done" and done["trials"] == 2, done
    assert done["results"][0]["facts"]["before_tax"] == "1,000" and "1,000 + 180 tax = 1,180." in done["reply"]
    first, second = model.requests
    assert "- number_tax: Add or take off tax. Inputs: amount, rate, amount_is" in first.system
    assert "pdf_merge" not in first.system  # only functions that need no file are offered to it here
    assert "number_tax was given wrong inputs" in second.messages[-1].content

    async with services.db.tenant(uuid.UUID(business["id"])) as session:
        runs = list(await session.scalars(select(ToolRun).order_by(ToolRun.created_at)))
    assert [(r.tool, r.by, r.by_agent) for r in runs] == [
        ("number.percent", "ai", "assistant"),
        ("code.qr", "ai", "assistant"),
        ("number.tax", "ai", "assistant"),
    ]
    assert all(str(r.by_user_id) == founder.user["id"] for r in runs)
