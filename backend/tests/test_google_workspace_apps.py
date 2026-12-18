"""Google Chat, Google Meet and the Workspace directory: one Google sign-in each, read only, and what the AI reads
there (paths and fields as in Google's discovery documents)."""

from __future__ import annotations

from typing import Any

import httpx
import respx

from projectx.spine.apps import catalog

CHAT = "https://chat.googleapis.com/v1"
MEET = "https://meet.googleapis.com/v2"
DIRECTORY = "https://admin.googleapis.com/admin/directory/v1"


def b(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


async def _connect(client: httpx.AsyncClient, founder: Any, business: dict[str, Any], app: str) -> list[str]:
    res = await founder.put(
        b(business, "/apps/oauth-clients/google"),
        json={"client_id": "own-google-client", "client_secret": "own-google-secret"},
    )
    assert res.status_code == 200, res.text
    url = httpx.URL((await founder.post(b(business, f"/apps/{app}/connect"))).json()["url"])
    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://oauth2.googleapis.com/token").mock(
            return_value=httpx.Response(200, json={"access_token": f"tok-{app}", "expires_in": 3600})
        )
        mock.get("https://openidconnect.googleapis.com/v1/userinfo").mock(
            return_value=httpx.Response(200, json={"email": "ada@acme.example"})
        )
        res = await client.get(f"/oauth/apps/callback?code=c1&state={url.params['state']}", follow_redirects=False)
    assert res.status_code == 303 and f"connected={app}" in res.headers["location"], res.headers
    return str(url.params["scope"]).split()


def _act(founder: Any, business: dict[str, Any], key: str, **params: Any) -> Any:
    return founder.post(b(business, f"/apps/actions/{key}"), json={"params": params})


def test_the_three_google_apps_sign_in_with_google_and_only_read() -> None:
    for key, base in (
        ("google_chat", CHAT),
        ("google_meet", MEET),
        ("google_workspace_admin", DIRECTORY),
    ):
        app = catalog.APPS[key]
        assert app.connect == "oauth" and app.provider == "google" and not app.bridge, key
        assert app.api is not None and app.api["base"] == base, key
        assert all(s in ("openid", "email") or s.endswith(".readonly") for s in app.scopes), app.scopes
        assert app.actions, key


async def test_the_ai_reads_google_chat(client: httpx.AsyncClient, founder: Any, business: dict[str, Any]) -> None:
    scopes = await _connect(client, founder, business, "google_chat")
    assert catalog.G + "chat.messages.readonly" in scopes and catalog.G + "chat.messages" not in scopes
    with respx.mock(assert_all_called=False) as mock:
        spaces = mock.get(f"{CHAT}/spaces").mock(
            return_value=httpx.Response(
                200,
                json={
                    "spaces": [
                        {"name": "spaces/AAA1", "displayName": "Sales", "spaceType": "SPACE", "spaceUri": "u1"},
                        {"name": "spaces/DM2", "spaceType": "DIRECT_MESSAGE"},
                    ]
                },
            )
        )
        history = mock.get(f"{CHAT}/spaces/AAA1/messages").mock(
            return_value=httpx.Response(
                200,
                json={
                    "messages": [  # newest first, as asked
                        {"createTime": "2026-12-17T10:05:00Z", "sender": {"name": "users/2"}, "text": "Yes, Friday"},
                        {
                            "createTime": "2026-12-17T10:00:00Z",
                            "sender": {"name": "users/1", "displayName": "Ada"},
                            "text": "Can we ship the proposal?",
                        },
                    ]
                },
            )
        )
        listed = (await _act(founder, business, "google_chat.spaces")).json()
        assert [i["title"] for i in listed["items"]] == ["Sales", "Direct message"] and listed["untrusted"] is True
        assert spaces.calls[0].request.headers["authorization"] == "Bearer tok-google_chat"
        read = await _act(founder, business, "google_chat.history", space="AAA1")  # the bare id works too
        assert read.status_code == 200, read.text
        assert [(m["who"], m["text"]) for m in read.json()["messages"]] == [
            ("Ada", "Can we ship the proposal?"),
            ("users/2", "Yes, Friday"),
        ]
        assert history.calls[0].request.url.params["orderBy"] == "create_time DESC"
    bad = await _act(founder, business, "google_chat.history", space="spaces/AAA1/../../other")
    assert bad.status_code == 422


async def test_the_ai_reads_what_was_said_in_a_meet_meeting(
    client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    assert await _connect(client, founder, business, "google_meet")
    record = "conferenceRecords/rec-1"
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{MEET}/conferenceRecords").mock(
            return_value=httpx.Response(
                200,
                json={
                    "conferenceRecords": [
                        {"name": record, "startTime": "2026-12-17T09:00:00Z", "endTime": "2026-12-17T09:40:00Z"},
                        {"name": "conferenceRecords/rec-2", "startTime": "2026-12-18T11:00:00Z"},
                    ]
                },
            )
        )
        mock.get(f"{MEET}/{record}/transcripts").mock(
            return_value=httpx.Response(200, json={"transcripts": [{"name": f"{record}/transcripts/t1"}]})
        )
        mock.get(f"{MEET}/conferenceRecords/rec-2/transcripts").mock(return_value=httpx.Response(200, json={}))
        mock.get(f"{MEET}/{record}/participants").mock(
            return_value=httpx.Response(
                200,
                json={
                    "participants": [
                        {"name": f"{record}/participants/p1", "signedinUser": {"displayName": "Ada Park"}},
                        {"name": f"{record}/participants/p2", "anonymousUser": {"displayName": "Guest"}},
                    ]
                },
            )
        )

        def entries(request: httpx.Request) -> httpx.Response:
            if request.url.params.get("pageToken") == "next":
                return httpx.Response(
                    200, json={"transcriptEntries": [{"participant": f"{record}/participants/p1", "text": "Agreed."}]}
                )
            first = [
                {"participant": f"{record}/participants/p1", "text": "The retainer starts in January."},
                {"participant": f"{record}/participants/p2", "text": "Send the contract today."},
            ]
            return httpx.Response(200, json={"transcriptEntries": first, "nextPageToken": "next"})

        mock.get(f"{MEET}/{record}/transcripts/t1/entries").mock(side_effect=entries)
        recent = (await _act(founder, business, "google_meet.recent")).json()["items"]
        assert [(i["id"], i["snippet"]) for i in recent] == [
            (record, "ended 2026-12-17T09:40:00Z"),
            ("conferenceRecords/rec-2", "still going"),
        ]
        said = (await _act(founder, business, "google_meet.transcript", meeting=record)).json()
        assert said["text"].splitlines() == [
            "Ada Park: The retainer starts in January.",
            "Guest: Send the contract today.",
            "Ada Park: Agreed.",
        ]
        assert said["truncated"] is False and said["untrusted"] is True
        none = (await _act(founder, business, "google_meet.transcript", meeting="rec-2")).json()
        assert none["text"] == "" and "No transcript" in none["note"]


async def test_the_ai_finds_people_in_the_workspace_directory(
    client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    scopes = await _connect(client, founder, business, "google_workspace_admin")
    assert catalog.G + "admin.directory.user.readonly" in scopes and catalog.G + "admin.directory.user" not in scopes
    with respx.mock(assert_all_called=False) as mock:
        users = mock.get(f"{DIRECTORY}/users").mock(
            return_value=httpx.Response(
                200,
                json={
                    "users": [
                        {"id": "1", "primaryEmail": "ada@acme.example", "name": {"fullName": "Ada Park"}},
                        {"id": "2", "primaryEmail": "old@acme.example", "suspended": True},
                    ]
                },
            )
        )
        found = (await _act(founder, business, "google_workspace_admin.people", query="park")).json()["items"]
        assert [(i["title"], i["snippet"].split()[-1]) for i in found] == [
            ("Ada Park", "ada@acme.example"),
            ("old@acme.example", "suspended"),
        ]
        sent = users.calls[0].request.url.params
        assert sent["customer"] == "my_customer" and sent["query"] == "park"
