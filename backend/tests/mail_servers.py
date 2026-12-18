"""A small mail server for tests: real sockets, real SMTP and IMAP conversations, one account.

Only what the platform uses is understood; anything else gets an error, so a change in what we send shows up.
"""

from __future__ import annotations

import asyncio
import base64
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class MailServer:
    address: str = "hello@cafe.example"
    password: str = "app-password"
    inbox: dict[int, tuple[bytes, datetime]] = field(default_factory=dict)  # uid -> (raw mail, arrived)
    sent_folder: list[bytes] = field(default_factory=list)
    delivered: list[tuple[str, bytes]] = field(default_factory=list)  # (recipient, raw mail)
    refuses: set[str] = field(default_factory=set)  # recipients that don't exist
    envelope_from: list[str] = field(default_factory=list)  # MAIL FROM: where reports of failed delivery go
    validity: int = 7
    imap_port: int = 0
    smtp_port: int = 0
    commands: list[str] = field(default_factory=list)
    _servers: list[asyncio.Server] = field(default_factory=list)

    async def start(self) -> MailServer:
        imap = await asyncio.start_server(self._imap, "127.0.0.1", 0)
        smtp = await asyncio.start_server(self._smtp, "127.0.0.1", 0)
        self.imap_port, self.smtp_port = (s.sockets[0].getsockname()[1] for s in (imap, smtp))
        self._servers = [imap, smtp]
        return self

    async def stop(self) -> None:
        for server in self._servers:
            server.close()

    def arrive(self, raw: bytes | str, at: datetime | None = None) -> int:
        uid = max(self.inbox, default=0) + 1
        data = raw.encode() if isinstance(raw, str) else raw
        self.inbox[uid] = (data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"), at or datetime.now(UTC))
        return uid

    # ------------------------------------------------------------ IMAP

    async def _imap(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        def say(line: str) -> None:
            writer.write(line.encode() + b"\r\n")

        say("* OK ready")
        signed_in = False
        try:
            while line := (await reader.readline()).decode().rstrip("\r\n"):
                tag, _, rest = line.partition(" ")
                command = rest.split(" ")[0].upper()
                self.commands.append("LOGIN …" if command == "LOGIN" else rest)
                if command == "CAPABILITY":
                    say("* CAPABILITY IMAP4rev1")
                elif command == "LOGIN":
                    signed_in = rest == f'LOGIN {self.address} "{self.password}"'
                    if not signed_in:
                        say(f"{tag} NO wrong")
                        await writer.drain()
                        continue
                elif command == "LOGOUT":
                    say("* BYE")
                    say(f"{tag} OK")
                    break
                elif not signed_in:
                    say(f"{tag} BAD sign in first")
                    await writer.drain()
                    continue
                elif command == "EXAMINE":
                    say(f"* {len(self.inbox)} EXISTS")
                    say(f"* OK [UIDVALIDITY {self.validity}] valid")
                elif command == "LIST":
                    say('* LIST (\\HasNoChildren) "/" "INBOX"')
                    say('* LIST (\\HasNoChildren \\Sent) "/" "Sent Items"')
                elif command == "APPEND":
                    size = int(re.search(r"\{(\d+)\}$", rest)[1])  # type: ignore[index]
                    assert '"Sent Items"' in rest
                    say("+ go on")
                    await writer.drain()
                    self.sent_folder.append(await reader.readexactly(size))
                    await reader.readline()
                elif rest.upper().startswith("UID SEARCH UID"):
                    first = int(re.search(r"(\d+):\*", rest)[1])  # type: ignore[index]
                    last = max(self.inbox, default=0)
                    found = [u for u in self.inbox if u >= first] or ([last] if last else [])
                    say("* SEARCH " + " ".join(map(str, found)))
                elif rest.upper().startswith("UID SEARCH SINCE"):
                    since = datetime.strptime(rest.split()[-1], "%d-%b-%Y").replace(tzinfo=UTC)
                    found = [u for u, (_, at) in self.inbox.items() if at.date() >= since.date()]
                    say("* SEARCH " + " ".join(map(str, found)))
                elif rest.upper().startswith("UID FETCH"):
                    uid = int(rest.split()[2])
                    if uid in self.inbox:
                        raw, at = self.inbox[uid]
                        stamp = at.strftime("%d-%b-%Y %H:%M:%S +0000")
                        say(f'* 1 FETCH (UID {uid} INTERNALDATE "{stamp}" BODY[]<0> {{{len(raw)}}}')
                        writer.write(raw)
                        say(")")
                else:
                    say(f"{tag} BAD not understood")
                    await writer.drain()
                    continue
                say(f"{tag} OK done")
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    # ------------------------------------------------------------ SMTP

    async def _smtp(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        def say(line: str) -> None:
            writer.write(line.encode() + b"\r\n")

        say("220 ready")
        to: list[str] = []
        try:
            while line := (await reader.readline()).decode().rstrip("\r\n"):
                command = line.split(" ")[0].upper()
                if command == "EHLO":
                    say("250-test")
                    say("250 AUTH PLAIN")
                elif command == "AUTH":
                    _, user, word = base64.b64decode(line.split(" ")[2]).decode().split("\0")
                    say("235 ok" if (user, word) == (self.address, self.password) else "535 wrong")
                elif command == "MAIL":
                    to = []
                    self.envelope_from.append((re.search(r"<(.*?)>", line) or ["", ""])[1])
                    say("250 ok")
                elif command == "RCPT":
                    address = re.search(r"<(.+?)>", line)[1].lower()  # type: ignore[index]
                    if address in self.refuses:
                        say("550 5.1.1 no such person")
                    else:
                        to.append(address)
                        say("250 ok")
                elif command == "DATA":
                    say("354 go on")
                    await writer.drain()
                    body = await reader.readuntil(b"\r\n.\r\n")
                    self.delivered += [(a, body[:-5].replace(b"\r\n..", b"\r\n.")) for a in to]
                    say("250 ok")
                elif command == "QUIT":
                    say("221 bye")
                    break
                else:
                    say("250 ok" if command == "RSET" else "500 not understood")
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()
