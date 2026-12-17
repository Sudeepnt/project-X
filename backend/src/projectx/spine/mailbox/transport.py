"""Three ways to reach a mailbox, one interface: list what is new, read one mail as it came, send one.

- `ImapSmtp`: any provider, with the address and an app password. Free, and needs no approval from anyone.
- `Gmail` and `Outlook`: sign in with Google or Microsoft (Microsoft no longer accepts passwords for mail).

Reading never changes the mailbox: nothing is marked as read, moved or deleted.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import imaplib
import re
import socket
import ssl
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any, Protocol

import aiosmtplib
import httpx

from projectx.kernel.errors import ValidationFailed
from projectx.spine.mail import RecipientRefused
from projectx.spine.safe_fetch import resolve_public

TIMEOUT_S = 30
MAX_RAW = 12_000_000  # larger mails are cut: the text comes first, attachments aren't kept anyway
FIRST_READ = 200  # mails taken from before the mailbox was connected
IMAP_PORTS, SMTP_PORTS = (993, 143), (465, 587, 2525, 25)


class MailError(Exception):
    """Couldn't reach the mailbox right now; worth trying again."""


class MailLogin(Exception):
    """The mailbox refused the login: a person has to connect it again."""


@dataclass(frozen=True)
class Cursor:
    """Where reading got to. `uid` for IMAP, `after` (seconds since 1970) for the others."""

    validity: int = 0
    uid: int = 0
    after: int = 0

    @classmethod
    def load(cls, data: dict[str, Any]) -> Cursor:
        return cls(int(data.get("validity") or 0), int(data.get("uid") or 0), int(data.get("after") or 0))

    def dump(self) -> dict[str, Any]:
        return {"validity": self.validity, "uid": self.uid, "after": self.after}


class Transport(Protocol):
    async def new(self, cursor: Cursor, since: datetime, limit: int) -> list[str]:
        """Ids of mail after the cursor, oldest first. With an empty cursor: the latest since `since`."""

    async def raw(self, uid: str) -> tuple[bytes, datetime]: ...

    def move(self, cursor: Cursor, uid: str, received_at: datetime) -> Cursor: ...

    async def send(self, message: EmailMessage) -> str | None:
        """Returns the Message-ID if the provider gave it another one."""

    async def close(self) -> None: ...


# ---------------------------------------------------------------- reaching a server a customer typed in


async def connect(host: str, port: int, allowed: tuple[int, ...], *, private_ok: bool) -> socket.socket:
    """A connected socket to a public mail server. Our own network can't be reached through this, and the address
    that was checked is the one connected to."""
    host = host.strip().lower()
    if not private_ok:
        if port not in allowed:
            raise ValidationFailed(f"Use one of the usual mail ports: {', '.join(map(str, allowed))}")
        address = (await resolve_public(host, port))[0]
    else:
        address = host

    def open_socket() -> socket.socket:
        return socket.create_connection((address, port), timeout=TIMEOUT_S)

    try:
        return await asyncio.to_thread(open_socket)
    except OSError as exc:
        raise MailError(f"Couldn't reach {host} on port {port}") from exc


async def smtp_client(host: str, port: int, *, starttls: bool = True, private_ok: bool = False) -> aiosmtplib.SMTP:
    sock = await connect(host, port, SMTP_PORTS, private_ok=private_ok)
    sock.setblocking(False)
    client = aiosmtplib.SMTP(
        hostname=host, port=None, sock=sock, use_tls=port == 465, start_tls=starttls and port != 465, timeout=TIMEOUT_S
    )
    try:
        await client.connect()
    except (aiosmtplib.SMTPException, OSError, ssl.SSLError) as exc:
        sock.close()
        raise MailError(f"Couldn't open a mail session with {host}: {exc}") from exc
    return client


async def deliver(client: aiosmtplib.SMTP, message: EmailMessage, username: str | None, password: str | None) -> None:
    """Sign in, send, and say clearly which kind of refusal it was."""
    try:
        if username:
            await client.login(username, password or "")
        await client.send_message(message)
    except aiosmtplib.SMTPAuthenticationError as exc:
        raise MailLogin(f"The mail server refused the login ({exc.code})") from exc
    except aiosmtplib.SMTPRecipientsRefused as exc:
        if all(r.code >= 500 for r in exc.recipients):
            raise RecipientRefused(str(exc.recipients[0].message)[:300]) from exc
        raise MailError(str(exc.recipients[0].message)[:300]) from exc
    except (aiosmtplib.SMTPException, OSError) as exc:
        raise MailError(f"The mail server didn't take the message: {exc}") from exc
    finally:
        if client.is_connected:
            try:
                await client.quit()
            except (aiosmtplib.SMTPException, OSError):
                client.close()


# ---------------------------------------------------------------- IMAP and SMTP


class _Imap(imaplib.IMAP4):
    """imaplib over a socket that is already connected and checked."""

    def __init__(self, sock: socket.socket, host: str, tls: bool) -> None:
        self._ready = ssl.create_default_context().wrap_socket(sock, server_hostname=host) if tls else sock
        super().__init__(host, 0, TIMEOUT_S)

    def _create_socket(self, timeout: float | None) -> socket.socket:
        return self._ready


class ImapSmtp:
    def __init__(self, settings: dict[str, Any], secret: dict[str, Any], *, private_ok: bool = False) -> None:
        self.s, self._password, self.private_ok = settings, str(secret.get("password") or ""), private_ok
        self._imap: _Imap | None = None
        self._validity = 0

    @property
    def _plain(self) -> bool:
        """No encryption: only for a server on this install's own network, and only where that is allowed at all."""
        return self.private_ok and bool(self.s.get("plain"))

    @property
    def _username(self) -> str:
        return str(self.s.get("username") or self.s["address"])

    async def _open(self) -> _Imap:
        if self._imap is not None:
            return self._imap
        host, port = str(self.s["imap_host"]), int(self.s.get("imap_port") or 993)
        sock = await connect(host, port, IMAP_PORTS, private_ok=self.private_ok)

        def login() -> tuple[_Imap, int]:
            try:
                tls = port != 143 and not self._plain
                client = _Imap(sock, host, tls)
                if not tls and "STARTTLS" in client.capabilities:
                    client.starttls(ssl.create_default_context())
                elif not tls and not self.private_ok:
                    raise MailError("The mail server doesn't offer an encrypted connection")
            except (OSError, imaplib.IMAP4.error) as exc:
                sock.close()
                raise MailError(f"Couldn't open {host}: {exc}") from exc
            try:
                client.login(self._username, self._password)
            except imaplib.IMAP4.error as exc:
                client.shutdown()
                raise MailLogin("The mailbox refused the address or password") from exc
            client.select("INBOX", readonly=True)  # reading can't change anything
            _, values = client.response("UIDVALIDITY")
            return client, int(values[0] or 0) if values and values[0] else 0

        client, self._validity = await self._run(login)
        self._imap = client
        return client

    async def _run[T](self, work: Callable[[], T]) -> T:
        try:
            return await asyncio.to_thread(work)
        except (imaplib.IMAP4.abort, imaplib.IMAP4.error, OSError) as exc:
            raise MailError(f"The mailbox connection broke: {exc}") from exc

    async def new(self, cursor: Cursor, since: datetime, limit: int) -> list[str]:
        client = await self._open()
        known = cursor.uid and cursor.validity == self._validity

        def search() -> list[int]:
            if known:
                _, data = client.uid("SEARCH", "UID", f"{cursor.uid + 1}:*")
            else:  # first time, or the server renumbered the mailbox: what we already have is recognised by its id
                _, data = client.uid("SEARCH", "SINCE", since.strftime("%d-%b-%Y"))
            return sorted(int(x) for x in (data[0] or b"").split())

        uids = await self._run(search)
        # "n:*" always returns the last mail, even one already read, so the numbers are compared again here
        uids = [u for u in uids if u > cursor.uid][:limit] if known else uids[-FIRST_READ:]
        return [f"{self._validity}:{u}" for u in uids]

    async def raw(self, uid: str) -> tuple[bytes, datetime]:
        client = await self._open()
        number = uid.split(":")[1]

        def fetch() -> tuple[bytes, datetime]:
            _, data = client.uid("FETCH", number, f"(INTERNALDATE BODY.PEEK[]<0.{MAX_RAW}>)")
            part = next((d for d in data or [] if isinstance(d, tuple)), None)
            if part is None:
                raise LookupError("gone")
            stamp = imaplib.Internaldate2tuple(part[0]) or next(
                (t for d in data if isinstance(d, bytes) and (t := imaplib.Internaldate2tuple(d))), None
            )
            at = datetime.fromtimestamp(time.mktime(stamp), UTC) if stamp else datetime.now(UTC)
            return bytes(part[1]), at

        return await self._run(fetch)

    def move(self, cursor: Cursor, uid: str, received_at: datetime) -> Cursor:
        validity, number = (int(x) for x in uid.split(":"))
        return Cursor(validity, max(number, cursor.uid if cursor.validity == validity else 0))

    async def open_smtp(self) -> aiosmtplib.SMTP:
        port = int(self.s.get("smtp_port") or 465)
        return await smtp_client(str(self.s["smtp_host"]), port, starttls=not self._plain, private_ok=self.private_ok)

    async def try_out(self) -> None:
        """Both directions, for when a mailbox is being connected."""
        await self._open()
        smtp = await self.open_smtp()
        try:
            await smtp.login(self._username, self._password)
        except aiosmtplib.SMTPAuthenticationError as exc:
            raise MailLogin("Reading works, but the sending server refused the password") from exc
        except (aiosmtplib.SMTPException, OSError) as exc:
            raise MailError(f"Reading works, but the sending server doesn't: {exc}") from exc
        finally:
            smtp.close()

    async def send(self, message: EmailMessage) -> str | None:
        client = await self.open_smtp()
        await deliver(client, message, self._username, self._password)
        if not re.search(r"(gmail|googlemail|yahoo|aol|icloud|me)\.com$", str(self.s["smtp_host"])):
            await self._file_in_sent(message)  # those save sent mail themselves
        return None

    async def _file_in_sent(self, message: EmailMessage) -> None:
        """So the owner sees it in their own mail app too. Never worth failing a sent mail for."""

        async def work() -> None:
            client = await self._open()

            def append() -> None:
                _, folders = client.list()
                names = [f.decode(errors="replace") for f in folders or [] if isinstance(f, bytes)]
                sent = next((n for n in names if "\\Sent" in n), None) or next(
                    (n for n in names if re.search(r'"?(INBOX[./])?Sent( Items| Messages)?"?$', n)), None
                )
                if sent:
                    folder = sent.rsplit(' "', 1)[-1].rstrip('"') if sent.endswith('"') else sent.rsplit(" ", 1)[-1]
                    now = imaplib.Time2Internaldate(time.time())
                    client.append(f'"{folder}"', "(\\Seen)", now, message.as_bytes())

            await self._run(append)

        with contextlib.suppress(MailError, MailLogin, ValidationFailed):
            await work()

    async def close(self) -> None:
        client, self._imap = self._imap, None
        if client is not None:

            def bye() -> None:
                with contextlib.suppress(imaplib.IMAP4.error, OSError):
                    client.logout()

            await asyncio.to_thread(bye)


# ---------------------------------------------------------------- Google and Microsoft

Token = Callable[[bool], Awaitable[str]]  # token(force_refresh) -> access token


class _Api:
    base = ""

    def __init__(self, http: httpx.AsyncClient, token: Token) -> None:
        self.http, self._token = http, token

    async def call(self, method: str, path: str, **kw: Any) -> httpx.Response:
        extra = kw.pop("headers", {})
        for again in (False, True):
            headers = {"Authorization": f"Bearer {await self._token(again)}", **extra}
            try:
                res = await self.http.request(method, f"{self.base}{path}", headers=headers, timeout=TIMEOUT_S, **kw)
            except httpx.HTTPError as exc:
                raise MailError(f"Couldn't reach the mailbox: {type(exc).__name__}") from exc
            if res.status_code != 401:
                break
        if res.status_code == 401:
            raise MailLogin("The mailbox ended this connection")
        if res.status_code == 403 and "insufficient" in res.text.lower():
            raise MailLogin("Permission to read or send mail wasn't given")
        if res.status_code == 404:
            raise LookupError("gone")
        if res.status_code >= 400:
            raise MailError(f"The mailbox answered {res.status_code}: {res.text[:200]}")
        return res

    def move(self, cursor: Cursor, uid: str, received_at: datetime) -> Cursor:
        return Cursor(after=max(cursor.after, int(received_at.timestamp())))

    @staticmethod
    def _start(cursor: Cursor, since: datetime) -> int:
        # Two minutes back: mail can be filed a little out of order, and mail already read is recognised by its id.
        return cursor.after - 120 if cursor.after else int(since.timestamp())

    async def close(self) -> None:
        return None


class Gmail(_Api):
    base = "https://gmail.googleapis.com/gmail/v1/users/me"

    async def new(self, cursor: Cursor, since: datetime, limit: int) -> list[str]:
        ids: list[str] = []
        params: dict[str, Any] = {"q": f"in:inbox after:{self._start(cursor, since)}", "maxResults": 100}
        for _ in range(10):
            body = (await self.call("GET", "/messages", params=params)).json()
            ids += [str(m["id"]) for m in body.get("messages") or []]
            if not body.get("nextPageToken") or (not cursor.after and len(ids) >= FIRST_READ):
                break
            params["pageToken"] = body["nextPageToken"]
        ids = ids if cursor.after else ids[:FIRST_READ]
        return ids[::-1]  # they come newest first

    async def raw(self, uid: str) -> tuple[bytes, datetime]:
        body = (await self.call("GET", f"/messages/{uid}", params={"format": "raw"})).json()
        data = base64.urlsafe_b64decode(str(body["raw"]) + "==")
        return data, datetime.fromtimestamp(int(body.get("internalDate") or 0) / 1000, UTC)

    async def send(self, message: EmailMessage) -> str | None:
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        sent = (await self.call("POST", "/messages/send", json={"raw": raw})).json()
        try:
            params = {"format": "metadata", "metadataHeaders": "Message-ID"}
            seen = (await self.call("GET", f"/messages/{sent['id']}", params=params)).json()
        except (MailError, LookupError, KeyError):
            return None  # it went out; only threading would miss the id
        headers = (seen.get("payload") or {}).get("headers") or []
        return next((str(h["value"]) for h in headers if str(h.get("name")).lower() == "message-id"), None)


class Outlook(_Api):
    base = "https://graph.microsoft.com/v1.0/me"
    _same_ids = {"Prefer": 'IdType="ImmutableId"'}  # otherwise the id changes when the owner files the mail

    async def new(self, cursor: Cursor, since: datetime, limit: int) -> list[str]:
        start = datetime.fromtimestamp(self._start(cursor, since), UTC)
        first = not cursor.after
        params: dict[str, Any] = {
            "$select": "id,receivedDateTime",
            "$filter": f"receivedDateTime ge {start:%Y-%m-%dT%H:%M:%SZ}",
            "$orderby": f"receivedDateTime {'desc' if first else 'asc'}",
            "$top": FIRST_READ if first else 500,
        }
        body = (await self.call("GET", "/mailFolders/inbox/messages", params=params, headers=self._same_ids)).json()
        ids = [str(m["id"]) for m in body.get("value") or []]
        return ids[::-1] if first else ids

    async def raw(self, uid: str) -> tuple[bytes, datetime]:
        meta = await self.call(
            "GET", f"/messages/{uid}", params={"$select": "receivedDateTime"}, headers=self._same_ids
        )
        data = await self.call("GET", f"/messages/{uid}/$value", headers=self._same_ids)
        return data.content, datetime.fromisoformat(str(meta.json()["receivedDateTime"]).replace("Z", "+00:00"))

    async def send(self, message: EmailMessage) -> str | None:
        data = base64.b64encode(message.as_bytes())
        await self.call("POST", "/sendMail", content=data, headers={"Content-Type": "text/plain"})
        return None


# ---------------------------------------------------------------- finding the servers from the address

HOSTS: dict[str, tuple[str, str, int]] = {
    "google": ("imap.gmail.com", "smtp.gmail.com", 465),
    "yahoo": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com", 465),
    "icloud": ("imap.mail.me.com", "smtp.mail.me.com", 587),
    "zoho.in": ("imappro.zoho.in", "smtppro.zoho.in", 465),
    "zoho.eu": ("imappro.zoho.eu", "smtppro.zoho.eu", 465),
    "zoho": ("imappro.zoho.com", "smtppro.zoho.com", 465),
    "messagingengine": ("imap.fastmail.com", "smtp.fastmail.com", 465),
    "hostinger": ("imap.hostinger.com", "smtp.hostinger.com", 465),
    "titan.email": ("imap.titan.email", "smtp.titan.email", 465),
    "secureserver": ("imap.secureserver.net", "smtpout.secureserver.net", 465),
    "privateemail": ("mail.privateemail.com", "mail.privateemail.com", 465),
    "yandex": ("imap.yandex.com", "smtp.yandex.com", 465),
    "free zoho.in": ("imap.zoho.in", "smtp.zoho.in", 465),  # addresses on their own domain, not a business's
    "free zoho": ("imap.zoho.com", "smtp.zoho.com", 465),
}
MICROSOFT = ("outlook.com", "office365", "hotmail")
_DOMAINS = {
    "gmail.com": "google",
    "googlemail.com": "google",
    "yahoo.com": "yahoo",
    "yahoo.co.in": "yahoo",
    "icloud.com": "icloud",
    "me.com": "icloud",
    "zohomail.in": "free zoho.in",
    "zohomail.com": "free zoho",
    "fastmail.com": "messagingengine",
}


async def guess(http: httpx.AsyncClient, address: str) -> dict[str, Any]:
    """Servers for an address, from where its domain receives mail. `provider: microsoft` means it has to sign in."""
    domain = address.rsplit("@", 1)[-1].lower()
    if domain in ("outlook.com", "hotmail.com", "live.com", "msn.com"):
        return {"provider": "microsoft"}
    known = _DOMAINS.get(domain)
    if known is None:
        try:
            res = await http.get(
                "https://cloudflare-dns.com/dns-query",
                params={"name": domain, "type": "MX"},
                headers={"accept": "application/dns-json"},
                timeout=8,
            )
            mx = " ".join(str(a.get("data", "")).lower() for a in res.json().get("Answer") or [])
        except (httpx.HTTPError, ValueError):
            mx = ""
        if any(m in mx for m in MICROSOFT):
            return {"provider": "microsoft"}
        known = next((k for k in HOSTS if k in mx), None)
    if known is None:  # the usual names on a web host
        return {"provider": "imap", "imap_host": f"mail.{domain}", "smtp_host": f"mail.{domain}", "smtp_port": 465}
    imap_host, smtp_host, smtp_port = HOSTS[known]
    return {"provider": "imap", "imap_host": imap_host, "smtp_host": smtp_host, "smtp_port": smtp_port}


def first_read_from(now: datetime) -> datetime:
    return now - timedelta(days=14)
