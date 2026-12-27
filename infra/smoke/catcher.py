"""A local mail catcher (smoke run, look.sh): takes every mail on 127.0.0.1 and saves it, envelope included.

Usage: catcher.py [folder] [port]
"""

from __future__ import annotations

import asyncio
import pathlib
import sys
import time

OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "mail")
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 1025


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    def say(line: str) -> None:
        writer.write(line.encode() + b"\r\n")

    say("220 catcher ready")
    sender, recipients = "", list[str]()
    try:
        while line := (await reader.readline()).decode(errors="replace").rstrip("\r\n"):
            command = line.split(" ")[0].upper()
            if command == "MAIL":
                sender, recipients = line, []
            elif command == "RCPT":
                recipients.append(line)
            elif command == "DATA":
                say("354 go on")
                await writer.drain()
                body = await reader.readuntil(b"\r\n.\r\n")
                envelope = f"X-Envelope: {sender} {' '.join(recipients)}\r\n".encode()
                (OUT / f"{time.time_ns()}.eml").write_bytes(envelope + body[:-5])
            elif command == "QUIT":
                say("221 bye")
                break
            say("250 catcher" if command in ("EHLO", "HELO") else "250 ok")
            await writer.drain()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()


async def main() -> None:
    server = await asyncio.start_server(handle, "127.0.0.1", PORT)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    asyncio.run(main())
