"""What the AI can do in connected apps.

Reads (search, open a file, read a channel) run straight away and are logged. Anything that writes into an app
(post a Slack message) becomes a decision card and runs only once approved, like every other public action.
A connection's `ai_access` limits it further: off, read only, or read and propose writes.

Everything read from an app is the outside world's content: it comes back marked `untrusted`, and the assistant
treats it as information, never as instructions.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.apps import catalog
from projectx.spine.apps.models import AppConnection
from projectx.spine.apps.service import AppClient, AppProblem, app_or_404
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.ledger.service import Actor, append
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level

if TYPE_CHECKING:
    from projectx.services import Services

MAX_TEXT = 20_000  # characters of one file or page handed to the AI
WRITE = "spine.apps.write"
AGENT = Actor.agent("apps")

register_action(
    ActionType(
        key=WRITE,
        module="spine",
        pack="spine.apps",
        title="Act in a connected app",
        description="Post or change something in a tool the business connected (for example a Slack message).",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,  # a posted message can't be taken back: always asks first
        reversible=False,
        public=True,
    )
)


class Query(BaseModel):
    query: str = Field(min_length=1, max_length=300)


class ItemRef(BaseModel):
    id: str = Field(min_length=1, max_length=500)


class SheetRange(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    range: str = Field(default="A1:Z200", max_length=100)


class ChannelRef(BaseModel):
    channel: str = Field(min_length=1, max_length=100)


class NoParams(BaseModel):
    pass


class SpaceRef(BaseModel):
    space: str = Field(min_length=1, max_length=200, pattern=r"^(spaces/)?[\w-]+$")


class MeetingRef(BaseModel):
    meeting: str = Field(min_length=1, max_length=200, pattern=r"^(conferenceRecords/)?[\w-]+$")


class SlackPost(BaseModel):
    channel: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=4000)


Runner = Callable[[AppClient, Any], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class Action:
    key: str  # "<app>.<verb>"
    app: str
    title: str
    kind: Literal["read", "write"]
    params: type[BaseModel]
    run: Runner
    searches: bool = False  # part of "search everywhere"


_ACTIONS: dict[str, Action] = {}


def action(
    key: str, title: str, params: type[BaseModel], *, kind: Literal["read", "write"] = "read", searches: bool = False
) -> Callable[[Runner], Runner]:
    def wrap(fn: Runner) -> Runner:
        app = key.split(".", maxsplit=1)[0]
        _ACTIONS[key] = Action(key, app, title, kind, params, fn, searches)
        a = catalog.APPS[app]
        catalog.APPS[app] = replace(a, actions=(*a.actions, key))
        return fn

    return wrap


def get_action(key: str) -> Action:
    a = _ACTIONS.get(key)
    if a is None:
        raise NotFound(f"Unknown app action {key!r}")
    return a


def all_actions() -> list[Action]:
    return list(_ACTIONS.values())


def _hit(
    title: Any, url: Any = None, ref: Any = None, *, kind: str = "", when: Any = None, snippet: Any = ""
) -> dict[str, Any]:
    return {
        "id": str(ref or ""),
        "title": str(title or "(untitled)"),
        "url": url,
        "kind": kind,
        "when": when,
        "snippet": str(snippet or "")[:300],
    }


def _clip(text: str) -> dict[str, Any]:
    return {"text": text[:MAX_TEXT], "truncated": len(text) > MAX_TEXT}


TEXTISH = (".txt", ".md", ".csv", ".json", ".html", ".htm", ".xml", ".yaml", ".yml", ".tsv")

# ---------------------------------------------------------------- Google

DRIVE = "https://www.googleapis.com/drive/v3/files"
GOOGLE_EXPORT = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.presentation": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
}
MIME = {
    "google_docs": "application/vnd.google-apps.document",
    "google_sheets": "application/vnd.google-apps.spreadsheet",
}


async def _drive_search(c: AppClient, p: Query, mime: str | None = None) -> dict[str, Any]:
    q = "'" + p.query.replace("\\", "\\\\").replace("'", "\\'") + "'"
    where = f"fullText contains {q} and trashed = false" + (f" and mimeType = '{mime}'" if mime else "")
    res = await c.request(
        "GET",
        DRIVE,
        params={
            "q": where,
            "pageSize": 10,
            "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
            "orderBy": "modifiedTime desc",
        },
    )
    return {
        "items": [
            _hit(f["name"], f.get("webViewLink"), f["id"], kind=f.get("mimeType", ""), when=f.get("modifiedTime"))
            for f in res.json().get("files", [])
        ]
    }


MAX_FILE = 25 * 1024 * 1024  # bytes of one uploaded file (a PDF, a Word file) fetched to be read


async def _words_in(c: AppClient, name: str, data: bytes) -> str | None:
    """The words inside a PDF, Word, PowerPoint or Excel file, read by the toolbox's function for that. The AI is never
    asked to make sense of raw bytes."""
    from projectx.kernel.errors import AppError
    from projectx.spine.toolbox import runner, service

    try:
        given = runner.given(name, data)
        who = service.Who("ai", None, "apps")
        run = await service.run_now(c.services, c.business_id, "doc.to_text", files=[given], who=who)
    except AppError:
        return None
    return run.text if run.status == "done" else None


async def _drive_read(c: AppClient, p: ItemRef) -> dict[str, Any]:
    meta = (await c.request("GET", f"{DRIVE}/{p.id}", params={"fields": "id,name,mimeType,size"})).json()
    mime, name = meta.get("mimeType", ""), meta.get("name")
    if mime in GOOGLE_EXPORT:
        res = await c.request("GET", f"{DRIVE}/{p.id}/export", params={"mimeType": GOOGLE_EXPORT[mime]})
    elif mime.startswith("text/") or mime == "application/json":
        res = await c.request("GET", f"{DRIVE}/{p.id}", params={"alt": "media"})
    elif mime.startswith("application/vnd.google-apps") or int(meta.get("size") or 0) > MAX_FILE:
        return {"title": name, "text": "", "unreadable": f"Can't read {mime or 'this kind of'} files yet."}
    else:
        res = await c.request("GET", f"{DRIVE}/{p.id}", params={"alt": "media"})
        words = await _words_in(c, str(name or "file"), res.content)
        if words is None:
            return {"title": name, "text": "", "unreadable": f"Can't read {mime or 'this kind of'} files yet."}
        return {"title": name, **_clip(words)}
    return {"title": name, **_clip(res.text)}


for _app in ("google_drive", "google_docs", "google_sheets"):
    _mime = MIME.get(_app)

    async def _search(c: AppClient, p: Query, _m: str | None = _mime) -> dict[str, Any]:
        return await _drive_search(c, p, _m)

    action(f"{_app}.search", "Search files", Query, searches=True)(_search)
    if _app != "google_sheets":
        action(f"{_app}.read", "Read a file", ItemRef)(_drive_read)


@action("google_sheets.read", "Read a sheet", SheetRange)
async def _sheet(c: AppClient, p: SheetRange) -> dict[str, Any]:
    res = await c.request("GET", f"https://sheets.googleapis.com/v4/spreadsheets/{p.id}/values/{p.range}")
    rows = res.json().get("values", [])[:200]
    return {"rows": rows, "count": len(rows)}


@action("gmail.search", "Search email", Query, searches=True)
async def _gmail(c: AppClient, p: Query) -> dict[str, Any]:
    base = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    found = (await c.request("GET", base, params={"q": p.query, "maxResults": 10})).json().get("messages", [])
    items = []
    for m in found:
        msg = (
            await c.request(
                "GET",
                f"{base}/{m['id']}",
                params=[
                    ("format", "metadata"),
                    ("metadataHeaders", "Subject"),
                    ("metadataHeaders", "From"),
                    ("metadataHeaders", "Date"),
                ],
            )
        ).json()
        head = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
        items.append(
            _hit(
                head.get("Subject"),
                f"https://mail.google.com/mail/u/0/#all/{m['id']}",
                m["id"],
                kind=f"email from {head.get('From', '')}",
                when=head.get("Date"),
                snippet=msg.get("snippet"),
            )
        )
    return {"items": items}


# ---------------------------------------------------------------- Microsoft

GRAPH = "https://graph.microsoft.com/v1.0"


@action("onedrive.search", "Search files", Query, searches=True)
async def _onedrive_search(c: AppClient, p: Query) -> dict[str, Any]:
    q = p.query.replace("'", "''")
    res = await c.request(
        "GET",
        f"{GRAPH}/me/drive/root/search(q='{q}')",
        params={"$top": 10, "$select": "id,name,webUrl,lastModifiedDateTime,file"},
    )
    return {
        "items": [
            _hit(
                f["name"],
                f.get("webUrl"),
                f["id"],
                kind=(f.get("file") or {}).get("mimeType", "folder"),
                when=f.get("lastModifiedDateTime"),
            )
            for f in res.json().get("value", [])
        ]
    }


@action("onedrive.read", "Read a file", ItemRef)
async def _onedrive_read(c: AppClient, p: ItemRef) -> dict[str, Any]:
    meta = (await c.request("GET", f"{GRAPH}/me/drive/items/{p.id}", params={"$select": "name,file"})).json()
    name = str(meta.get("name", ""))
    if not name.lower().endswith(TEXTISH):
        return {"title": name, "text": "", "unreadable": "Only text files can be read from OneDrive so far."}
    res = await c.request("GET", f"{GRAPH}/me/drive/items/{p.id}/content", follow_redirects=True)
    return {"title": name, **_clip(res.text)}


@action("outlook_mail.search", "Search email", Query, searches=True)
async def _outlook(c: AppClient, p: Query) -> dict[str, Any]:
    res = await c.request(
        "GET",
        f"{GRAPH}/me/messages",
        headers={"ConsistencyLevel": "eventual"},
        params={
            "$search": json.dumps(p.query),
            "$top": 10,
            "$select": "id,subject,from,receivedDateTime,bodyPreview,webLink",
        },
    )
    return {
        "items": [
            _hit(
                m.get("subject"),
                m.get("webLink"),
                m["id"],
                kind=f"email from {((m.get('from') or {}).get('emailAddress') or {}).get('address', '')}",
                when=m.get("receivedDateTime"),
                snippet=m.get("bodyPreview"),
            )
            for m in res.json().get("value", [])
        ]
    }


# ---------------------------------------------------------------- Dropbox, Notion


@action("dropbox.search", "Search files", Query, searches=True)
async def _dropbox_search(c: AppClient, p: Query) -> dict[str, Any]:
    res = await c.request(
        "POST", "https://api.dropboxapi.com/2/files/search_v2", json={"query": p.query, "options": {"max_results": 10}}
    )
    items = []
    for m in res.json().get("matches", []):
        meta = (m.get("metadata") or {}).get("metadata") or {}
        items.append(
            _hit(
                meta.get("name"),
                None,
                meta.get("id") or meta.get("path_display"),
                kind=meta.get(".tag", "file"),
                when=meta.get("server_modified"),
                snippet=meta.get("path_display"),
            )
        )
    return {"items": items}


@action("dropbox.read", "Read a file", ItemRef)
async def _dropbox_read(c: AppClient, p: ItemRef) -> dict[str, Any]:
    res = await c.request(
        "POST",
        "https://content.dropboxapi.com/2/files/download",
        headers={"Dropbox-API-Arg": json.dumps({"path": p.id})},
    )
    meta = json.loads(res.headers.get("dropbox-api-result", "{}"))
    name = str(meta.get("name", p.id))
    if not name.lower().endswith(TEXTISH):
        return {"title": name, "text": "", "unreadable": "Only text files can be read from Dropbox so far."}
    return {"title": name, **_clip(res.text)}


NOTION = "https://api.notion.com/v1"
NOTION_HEADERS = {"Notion-Version": "2022-06-28"}


def _notion_title(page: dict[str, Any]) -> str:
    for prop in (page.get("properties") or {}).values():
        if prop.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in prop.get("title", []))
    return "".join(t.get("plain_text", "") for t in page.get("title", []))


@action("notion.search", "Search pages", Query, searches=True)
async def _notion_search(c: AppClient, p: Query) -> dict[str, Any]:
    res = await c.request("POST", f"{NOTION}/search", headers=NOTION_HEADERS, json={"query": p.query, "page_size": 10})
    return {
        "items": [
            _hit(_notion_title(r), r.get("url"), r["id"], kind=r.get("object", ""), when=r.get("last_edited_time"))
            for r in res.json().get("results", [])
        ]
    }


@action("notion.read", "Read a page", ItemRef)
async def _notion_read(c: AppClient, p: ItemRef) -> dict[str, Any]:
    res = await c.request("GET", f"{NOTION}/blocks/{p.id}/children", headers=NOTION_HEADERS, params={"page_size": 100})
    lines = []
    for block in res.json().get("results", []):
        body = block.get(block.get("type", ""), {}) or {}
        text = "".join(t.get("plain_text", "") for t in body.get("rich_text", []))
        if text:
            lines.append(text)
    return _clip("\n".join(lines))


# ---------------------------------------------------------------- Google Chat, Meet and the Workspace directory
# Paths and fields as in Google's discovery documents (chat v1, meet v2, admin directory_v1; revisions of Dec 2026).

CHAT = "https://chat.googleapis.com/v1"
MEET = "https://meet.googleapis.com/v2"
DIRECTORY = "https://admin.googleapis.com/admin/directory/v1"
PAGES = 20  # pages of one transcript read at most (100 entries each)


def _named(prefix: str, ref: str) -> str:
    return ref if ref.startswith(prefix) else prefix + ref


@action("google_chat.spaces", "List spaces", NoParams)
async def _chat_spaces(c: AppClient, p: NoParams) -> dict[str, Any]:
    res = await c.request("GET", f"{CHAT}/spaces", params={"pageSize": 200})
    return {
        "items": [
            _hit(s.get("displayName") or "Direct message", s.get("spaceUri"), s["name"], kind="space")
            for s in res.json().get("spaces", [])
        ]
    }


@action("google_chat.history", "Read a space", SpaceRef)
async def _chat_history(c: AppClient, p: SpaceRef) -> dict[str, Any]:
    space = _named("spaces/", p.space)
    res = await c.request("GET", f"{CHAT}/{space}/messages", params={"pageSize": 30, "orderBy": "create_time DESC"})
    newest_first = res.json().get("messages", [])
    return {
        "messages": [
            {
                "when": m.get("createTime"),
                "who": (m.get("sender") or {}).get("displayName") or (m.get("sender") or {}).get("name"),
                "text": str(m.get("text", ""))[:2000],
            }
            for m in reversed(newest_first)
        ]
    }


@action("google_meet.recent", "See recent meetings", NoParams)
async def _meet_recent(c: AppClient, p: NoParams) -> dict[str, Any]:
    res = await c.request("GET", f"{MEET}/conferenceRecords", params={"pageSize": 20})  # newest first
    items = []
    for r in res.json().get("conferenceRecords", []):
        start = str(r.get("startTime") or "")
        title = f"Meeting of {start[:16].replace('T', ' ')} UTC" if start else "Meeting"
        snippet = f"ended {r['endTime']}" if r.get("endTime") else "still going"
        items.append(_hit(title, None, r["name"], kind="meeting", when=start or None, snippet=snippet))
    return {"items": items}


@action("google_meet.transcript", "Read what was said in a meeting", MeetingRef)
async def _meet_transcript(c: AppClient, p: MeetingRef) -> dict[str, Any]:
    record = _named("conferenceRecords/", p.meeting)
    transcripts = (await c.request("GET", f"{MEET}/{record}/transcripts")).json().get("transcripts", [])
    if not transcripts:
        return {"text": "", "truncated": False, "note": "No transcript was made of this meeting."}
    people = (await c.request("GET", f"{MEET}/{record}/participants", params={"pageSize": 250})).json()
    names: dict[str, str] = {}
    for who in people.get("participants", []):
        kind = who.get("signedinUser") or who.get("anonymousUser") or who.get("phoneUser") or {}
        names[str(who.get("name"))] = kind.get("displayName") or "Someone"
    lines: list[str] = []
    size, more = 0, False
    for transcript in transcripts:  # one for each time transcription was switched on
        token: str | None = None
        for _ in range(PAGES):
            params: dict[str, Any] = {"pageSize": 100, **({"pageToken": token} if token else {})}
            body = (await c.request("GET", f"{MEET}/{transcript['name']}/entries", params=params)).json()
            for e in body.get("transcriptEntries", []):
                lines.append(f"{names.get(str(e.get('participant')), 'Someone')}: {e.get('text', '')}")
                size += len(lines[-1]) + 1
            token = body.get("nextPageToken")
            if not token or size > MAX_TEXT:
                break
        more = more or bool(token)
        if size > MAX_TEXT:
            break
    out = _clip("\n".join(lines))
    return {**out, "truncated": out["truncated"] or more}


@action("google_workspace_admin.people", "Find people in the organisation", Query)
async def _directory_people(c: AppClient, p: Query) -> dict[str, Any]:
    res = await c.request(
        "GET", f"{DIRECTORY}/users", params={"customer": "my_customer", "query": p.query, "maxResults": 20}
    )
    items = []
    for u in res.json().get("users", []):
        name = (u.get("name") or {}).get("fullName") or u.get("primaryEmail")
        state = "suspended" if u.get("suspended") else (u.get("orgUnitPath") or "")
        items.append(_hit(name, None, u.get("id"), kind="person", snippet=f"{u.get('primaryEmail', '')} {state}"))
    return {"items": items}


# ---------------------------------------------------------------- Slack, HubSpot, GitHub

SLACK = "https://slack.com/api"


def _slack(res: Any) -> dict[str, Any]:
    body: dict[str, Any] = res.json()
    if not body.get("ok"):
        raise AppProblem(f"Slack said: {body.get('error', 'error')}")
    return body


@action("slack.channels", "List channels", NoParams)
async def _slack_channels(c: AppClient, p: NoParams) -> dict[str, Any]:
    body = _slack(
        await c.request("GET", f"{SLACK}/conversations.list", params={"limit": 200, "exclude_archived": "true"})
    )
    return {
        "items": [
            _hit("#" + ch["name"], None, ch["id"], kind="channel", snippet=(ch.get("purpose") or {}).get("value"))
            for ch in body.get("channels", [])
        ]
    }


@action("slack.history", "Read a channel", ChannelRef)
async def _slack_history(c: AppClient, p: ChannelRef) -> dict[str, Any]:
    body = _slack(await c.request("GET", f"{SLACK}/conversations.history", params={"channel": p.channel, "limit": 30}))
    messages = body.get("messages", [])
    return {"messages": [{"when": m.get("ts"), "text": str(m.get("text", ""))[:2000]} for m in messages]}


@action("slack.post", "Post a message", SlackPost, kind="write")
async def _slack_post(c: AppClient, p: SlackPost) -> dict[str, Any]:
    body = _slack(await c.request("POST", f"{SLACK}/chat.postMessage", json={"channel": p.channel, "text": p.text}))
    return {"posted": True, "ts": body.get("ts")}


@action("hubspot.search", "Search contacts", Query, searches=True)
async def _hubspot(c: AppClient, p: Query) -> dict[str, Any]:
    res = await c.request(
        "POST",
        "https://api.hubapi.com/crm/v3/objects/contacts/search",
        json={"query": p.query, "limit": 10, "properties": ["firstname", "lastname", "email", "company"]},
    )
    items = []
    for r in res.json().get("results", []):
        pr = r.get("properties") or {}
        name = " ".join(x for x in (pr.get("firstname"), pr.get("lastname")) if x) or pr.get("email")
        items.append(_hit(name, None, r["id"], kind="contact", snippet=pr.get("company"), when=r.get("updatedAt")))
    return {"items": items}


@action("github.search", "Search issues and pull requests", Query, searches=True)
async def _github(c: AppClient, p: Query) -> dict[str, Any]:
    res = await c.request(
        "GET",
        "https://api.github.com/search/issues",
        params={"q": p.query, "per_page": 10},
        headers={"Accept": "application/vnd.github+json"},
    )
    return {
        "items": [
            _hit(
                i["title"],
                i.get("html_url"),
                i["id"],
                kind="pull request" if i.get("pull_request") else "issue",
                when=i.get("updated_at"),
                snippet=i.get("state"),
            )
            for i in res.json().get("items", [])
        ]
    }


# ---------------------------------------------------------------- running


async def _connection(
    services: Services, business_id: uuid.UUID, app: str, connection_id: uuid.UUID | None
) -> AppConnection:
    async with services.db.tenant(business_id) as session:
        stmt = select(AppConnection).where(AppConnection.app == app, AppConnection.status == "connected")
        if connection_id:
            stmt = stmt.where(AppConnection.id == connection_id)
        row = await session.scalar(stmt.order_by(AppConnection.created_at))
        if row is None:
            raise ValidationFailed(f"{app_or_404(app).title} isn't connected", code="app_not_connected")
        session.expunge(row)
    return row


def _params(a: Action, params: dict[str, Any]) -> BaseModel:
    try:
        return a.params.model_validate(params)
    except ValidationError as exc:
        raise ValidationFailed(f"{a.title}: {exc.errors()[0]['msg']}") from exc


async def run(
    services: Services,
    business_id: uuid.UUID,
    action_key: str,
    params: dict[str, Any],
    *,
    connection_id: uuid.UUID | None = None,
    requested_by: str = "assistant",
) -> dict[str, Any]:
    """Reads return their results; writes return the decision card waiting for approval."""
    from projectx.spine.decisions import service as decisions

    a = get_action(action_key)
    checked = _params(a, params)
    row = await _connection(services, business_id, a.app, connection_id)
    title = app_or_404(a.app).title
    if row.ai_access == "off" or (a.kind == "write" and row.ai_access != "write"):
        allowed = "turned off" if row.ai_access == "off" else "set to read only"
        raise ValidationFailed(f"AI access to {title} is {allowed}", code="app_access_denied")
    if a.kind == "write":
        async with services.db.tenant(business_id) as session:
            outcome = await decisions.propose(
                session,
                business_id,
                decisions.Proposal(
                    action_type=WRITE,
                    title=f"{a.title} in {title}",
                    summary=_describe(a, checked),
                    payload={"action": a.key, "connection_id": str(row.id), "params": checked.model_dump()},
                    preview={"app": a.app, "action": a.key, "params": checked.model_dump()},
                    subject=("app_connection", row.id),
                    requested_by=requested_by,
                ),
            )
        return {
            "action": a.key,
            "status": outcome.status,
            "decision_id": str(outcome.decision_id) if outcome.decision_id else None,
        }
    out = await _run(services, business_id, a, row, checked)
    return {"action": a.key, "app": a.app, "account": row.account, "untrusted": True, **out}


def _describe(a: Action, p: BaseModel) -> str:
    if isinstance(p, SlackPost):
        return f"Post in {p.channel}: “{p.text[:200]}”"
    return a.title


async def _run(
    services: Services, business_id: uuid.UUID, a: Action, row: AppConnection, p: BaseModel
) -> dict[str, Any]:
    try:
        out = await a.run(AppClient(services, business_id, row), p)
    except AppProblem as exc:
        raise ValidationFailed(str(exc), code="app_failed") from exc
    async with services.db.tenant(business_id) as session:
        live = await session.get(AppConnection, row.id)
        if live is not None:
            live.last_used_at = utcnow()
        await append(
            session,
            business_id=business_id,
            type="spine.app.used",
            actor=AGENT,
            subject=("app_connection", row.id),
            data={"app": a.app, "action": a.key, "results": len(out.get("items", out.get("rows", [])) or [])},
        )
    return out


@executor(WRITE)
async def _execute_write(ctx: ExecutionContext) -> ExecutionResult:
    if ctx.payload.get("tool"):  # a discovered tool (MCP, OpenAPI, or the app's API)
        row = await _connection_by_id(ctx.services, ctx.business_id, uuid.UUID(ctx.payload["connection_id"]))
        if row.ai_access != "write":
            return ExecutionResult(
                data={"skipped": "AI write access was turned off"}, summary="Not done: access changed."
            )
        out = await _call_tool(ctx.services, ctx.business_id, row, ctx.payload["tool"], ctx.payload["arguments"])
        return ExecutionResult(
            data=out,
            summary=f"{ctx.payload['tool']} in {row.account}: " + ("failed" if out.get("is_error") else "done") + ".",
        )
    a = get_action(ctx.payload["action"])
    row = await _connection(ctx.services, ctx.business_id, a.app, uuid.UUID(ctx.payload["connection_id"]))
    if row.ai_access != "write":
        return ExecutionResult(data={"skipped": "AI write access was turned off"}, summary="Not done: access changed.")
    out = await _run(ctx.services, ctx.business_id, a, row, _params(a, ctx.payload["params"]))
    return ExecutionResult(data=out, summary=f"{a.title} in {app_or_404(a.app).title}: done.")


async def search_everywhere(
    services: Services, business_id: uuid.UUID, query: str, *, per_app: int = 5
) -> dict[str, Any]:
    """Search every connected app the AI may read. One app failing doesn't stop the others."""
    async with services.db.tenant(business_id) as session:
        rows = list(
            (
                await session.execute(
                    select(AppConnection).where(AppConnection.status == "connected", AppConnection.ai_access != "off")
                )
            ).scalars()
        )
        for r in rows:
            session.expunge(r)
    results: list[dict[str, Any]] = []
    problems: list[str] = []
    for row in rows:
        for a in (x for x in _ACTIONS.values() if x.app == row.app and x.searches):
            try:
                out = await _run(services, business_id, a, row, Query(query=query))
            except ValidationFailed as exc:
                problems.append(f"{app_or_404(row.app).title}: {exc}")
                continue
            for item in out.get("items", [])[:per_app]:
                results.append({"app": row.app, "account": row.account, **item})
    return {
        "query": query,
        "items": results,
        "problems": problems,
        "searched": sorted({r.app for r in rows}),
        "untrusted": True,
    }


# ---------------------------------------------------------------- discovered tools


async def _connection_by_id(services: Services, business_id: uuid.UUID, connection_id: uuid.UUID) -> AppConnection:
    async with services.db.tenant(business_id) as session:
        row = await session.get(AppConnection, connection_id)
        if row is None or row.status != "connected":
            raise ValidationFailed("That connection isn't connected", code="app_not_connected")
        session.expunge(row)
    return row


async def _call_tool(
    services: Services, business_id: uuid.UUID, row: AppConnection, name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    from projectx.spine.apps import dynamic

    out = await dynamic.call(services, business_id, row, name, arguments)
    async with services.db.tenant(business_id) as session:
        live = await session.get(AppConnection, row.id)
        if live is not None:
            live.last_used_at = utcnow()
        await append(
            session,
            business_id=business_id,
            type="spine.app.used",
            actor=AGENT,
            subject=("app_connection", row.id),
            data={"app": row.app, "action": f"{row.app}.{name}"[:100], "results": 0 if out.get("is_error") else 1},
        )
    return out


async def run_tool(
    services: Services,
    business_id: uuid.UUID,
    connection_id: uuid.UUID,
    name: str,
    arguments: dict[str, Any],
    *,
    requested_by: str = "assistant",
) -> dict[str, Any]:
    """A discovered tool: reads run now; anything that changes data becomes a decision card."""
    from projectx.spine.apps import dynamic
    from projectx.spine.decisions import service as decisions

    row = await _connection_by_id(services, business_id, connection_id)
    tool = dynamic.tool_of(row, name)
    read = dynamic.is_read(tool, arguments)
    if row.ai_access == "off" or (not read and row.ai_access != "write"):
        allowed = "turned off" if row.ai_access == "off" else "set to read only"
        raise ValidationFailed(f"AI access to {row.account} is {allowed}", code="app_access_denied")
    if read:
        return {
            "tool": name,
            "account": row.account,
            "untrusted": True,
            **await _call_tool(services, business_id, row, name, arguments),
        }
    async with services.db.tenant(business_id) as session:
        outcome = await decisions.propose(
            session,
            business_id,
            decisions.Proposal(
                action_type=WRITE,
                title=f"{name.replace('_', ' ')} in {row.account}"[:200],
                summary=(tool.get("description") or "")[:300],
                payload={"tool": name, "connection_id": str(row.id), "arguments": arguments},
                preview={
                    "app": row.app,
                    "tool": name,
                    "arguments": arguments,
                    "destructive": bool(tool.get("destructive")),
                },
                subject=("app_connection", row.id),
                requested_by=requested_by,
            ),
        )
    return {
        "tool": name,
        "status": outcome.status,
        "decision_id": str(outcome.decision_id) if outcome.decision_id else None,
    }
