"""What `jess` may ask, on the `jess-sandbox` network alone: `POST /runs` with the token, and `GET /health`."""

import asyncio
import contextlib
import hmac
from asyncio import StreamReader, StreamWriter
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jess_sandbox import confine
from jess_sandbox.confined import Command
from jess_sandbox.places import Places
from jess_sandbox.session import Session
from jess_sandbox.way_out import PROXIES
from shared.sandbox_frames import LEASE_SECONDS, MOST_BYTES, PATH, PROTOCOL

_HEAD_SECONDS = 10
_MOST_HEAD = 16 * 1024
_RESTART_CHECK_SECONDS = 30
# After the nightly update window (host/jess_host/update/timer.py)
_RESTART_HOUR = 5


@dataclass
class Service:
    token_file: Path
    places: Places
    command: Command = confine.command
    lease_seconds: float = LEASE_SECONDS
    proxies: Mapping[str, tuple[str, int]] = field(default_factory=lambda: PROXIES)
    _sessions: set[asyncio.Task[None]] = field(default_factory=set)

    async def listen(self, host: str, port: int) -> asyncio.Server:
        return await asyncio.start_server(self._answer, host, port, limit=2 * MOST_BYTES)

    async def end_all(self) -> None:
        """Every run ends, its processes with it."""
        for session in self._sessions:
            session.cancel()
        await asyncio.gather(*self._sessions, return_exceptions=True)

    async def _answer(self, reader: StreamReader, writer: StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None  # noqa: S101 - a connection has one
        self._sessions.add(task)
        try:
            status = await self._refusal(reader)
            if status != "101 Switching Protocols":
                writer.write(f"HTTP/1.1 {status}\r\ncontent-length: 0\r\nconnection: close\r\n\r\n".encode())
                await writer.drain()
                return
            writer.write(f"HTTP/1.1 {status}\r\nconnection: upgrade\r\nupgrade: {PROTOCOL}\r\n\r\n".encode())
            await Session(reader, writer, self.places, self.command, self.lease_seconds, self.proxies).serve()
        except ConnectionError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError:
            pass
        finally:
            self._sessions.discard(task)
            writer.close()
            with contextlib.suppress(ConnectionError):
                await writer.wait_closed()

    async def _refusal(self, reader: StreamReader) -> str:
        async with asyncio.timeout(_HEAD_SECONDS):
            head = await reader.readuntil(b"\r\n\r\n")
        first, *lines = head.decode("latin-1").split("\r\n")
        headers = {name.strip().lower(): value.strip() for name, _, value in (line.partition(":") for line in lines)}
        if first.startswith("GET /health "):
            return "200 OK"
        if len(head) > _MOST_HEAD or not first.startswith(f"POST {PATH} "):
            return "404 Not Found"
        presented = headers.get("authorization", "").removeprefix("Bearer ").encode()
        token = self.token_file.read_text(encoding="utf-8").strip().encode()
        # An empty file is no token, not one that anyone has
        if not token or not hmac.compare_digest(presented, token):
            return "401 Unauthorized"
        if headers.get("upgrade") != PROTOCOL:
            return "426 Upgrade Required"
        return "101 Switching Protocols"


def next_restart(now: datetime) -> datetime:
    """Each night: what runs left anywhere goes with the container, which Docker starts again (tech §1.6)."""
    tonight = now.astimezone(UTC).replace(hour=_RESTART_HOUR, minute=0, second=0, microsecond=0)
    return tonight if tonight > now else tonight + timedelta(days=1)


async def _until_next_look() -> None:
    await asyncio.sleep(_RESTART_CHECK_SECONDS)


async def until_restart(
    places: Places, due: datetime, until_next_look: Callable[[], Awaitable[None]] = _until_next_look
) -> None:
    """Returns once it is due and no run is going on."""
    while datetime.now(UTC) < due or not places.idle:
        await until_next_look()
