"""
Jess's side of a run (tech §1.6): it opens the connection, and the run lives as long as it.

Cancelling `Sandbox.run` is Stop: the connection closes, and the sandbox ends the program with all it started. The
frames both sides speak are `shared.sandbox_frames`.
"""

import asyncio
import contextlib
import json
from asyncio import StreamReader, StreamWriter
from collections.abc import AsyncIterable, Awaitable, Callable, Iterator, Mapping
from dataclasses import asdict, dataclass, field

from pydantic import BaseModel, ValidationError

from jess.sandbox.files import BadFilesError, pack, unpack
from jess.settings import SandboxSettings
from shared.home_contract import Route
from shared.sandbox_frames import ALIVE_SECONDS, MOST_BYTES, PATH, PROTOCOL, FrameError, Kind, Reason, frame, read_frame

# While the container starts again at night, or the first time
_REACHED_WITHIN_SECONDS = 20
_TRY_AGAIN_SECONDS = 0.5
_ANSWER_SECONDS = 10
# Messages of a run not yet answered; then it waits
_MOST_WAITING = 16

# What the run says, a line at a time, and the answer to it, if any
OnMessage = Callable[[bytes], Awaitable[bytes | None]]


class SandboxUnavailableError(Exception):
    """No program can be run now: the container isn't there, refuses Jess or stopped halfway."""


class RunRefusedError(Exception):
    """The sandbox doesn't start this run: a limit too high, or a variable it never gives."""


@dataclass(frozen=True)
class Limits:
    """The sandbox refuses more than its own most (jess_sandbox/asked.py)."""

    seconds: float = 120
    memory_mb: int = 512
    processes: int = 128
    output_kb: int = 1024
    files_mb: int = 256


@dataclass(frozen=True)
class Program:
    command: tuple[str, ...]
    # In its folder, /work, where it starts. An empty folder is its name with a / at the end
    files: Mapping[str, bytes] = field(default_factory=dict)
    environment: Mapping[str, str] = field(default_factory=dict)
    limits: Limits = Limits()
    # What the run may reach, as a token for the proxy (`SecretsClient.start_egress`), which the program never sees.
    # None: it has no network at all
    way_out: str | None = field(default=None, repr=False)
    # Where its requests go out from
    route: Route = Route.DIRECT
    # It runs the image's browser, which has a place of its own: one at a time
    browser: bool = False


@dataclass(frozen=True)
class Ended:
    reason: Reason
    # None when a limit ended it; 128 and the signal's number when a signal did
    exit_code: int | None
    out: bytes
    err: bytes
    # Those of its folder at the end, as `Program.files` has them; none when a limit ended it
    files: dict[str, bytes]
    # Names left out: links, devices, and what leads outside the folder
    refused: tuple[str, ...] = ()


class _Ended(BaseModel):
    reason: Reason
    exit_code: int | None


class Sandbox:
    def __init__(self, settings: SandboxSettings) -> None:
        self._settings = settings

    async def run(
        self,
        program: Program,
        *,
        for_chat: bool,
        on_message: OnMessage | None = None,
        says: AsyncIterable[bytes] | None = None,
    ) -> Ended:
        """
        Waits for a place, runs the program to its end, and says how it ended.

        `says`: lines for the program that answer none of its own, sent as they come.

        Chats go before background work, which never takes the last places. What it writes, its messages included, is
        only as trusted as what it read.
        """
        packed = pack(program.files)
        reader, writer = await self._connected()
        beside = [asyncio.create_task(_beat(writer))]
        try:
            asked = {
                "program": list(program.command),
                "environment": dict(program.environment),
                "limits": asdict(program.limits),
                "for_chat": for_chat,
                "way_out": program.way_out,
                "route": program.route,
                "browser": program.browser,
            }
            with _its_failures():
                writer.write(frame(Kind.START, json.dumps(asked).encode()))
                await _started(reader)
                for start in range(0, len(packed), MOST_BYTES):
                    writer.write(frame(Kind.FILES, packed[start : start + MOST_BYTES]))
                    await writer.drain()
                writer.write(frame(Kind.FILES))
            if says is not None:
                beside.append(asyncio.create_task(_say(writer, says)))
            return await _to_its_end(reader, writer, on_message, program.limits.files_mb * 1024 * 1024)
        finally:
            for each in beside:
                each.cancel()
            # At once, whatever waits to be sent
            writer.transport.abort()

    async def _connected(self) -> tuple[StreamReader, StreamWriter]:
        url, token_file = self._settings.url, self._settings.token_file
        if url is None or token_file is None or url.host is None or url.port is None:
            msg = "no sandbox is set up"
            raise SandboxUnavailableError(msg)
        try:
            token = token_file.read_text(encoding="utf-8").strip()
            async with asyncio.timeout(_REACHED_WITHIN_SECONDS):
                return await _opened(url.host, url.port, token)
        except (OSError, TimeoutError) as error:
            msg = f"the sandbox doesn't answer: {error}"
            raise SandboxUnavailableError(msg) from error


@contextlib.contextmanager
def _its_failures() -> Iterator[None]:
    """Around what the sandbox says, and never `on_message`: what that raises is its own."""
    try:
        yield
    except (OSError, FrameError, BadFilesError, ValidationError) as error:
        msg = f"the sandbox stopped halfway: {error}"
        raise SandboxUnavailableError(msg) from error


async def _opened(host: str, port: int, token: str) -> tuple[StreamReader, StreamWriter]:
    while True:
        try:
            reader, writer = await asyncio.open_connection(host, port, limit=2 * MOST_BYTES)
        except OSError:
            await asyncio.sleep(_TRY_AGAIN_SECONDS)
            continue
        try:
            head = f"POST {PATH} HTTP/1.1\r\nhost: {host}\r\nauthorization: Bearer {token}\r\nconnection: upgrade\r\nupgrade: {PROTOCOL}\r\n\r\n"
            writer.write(head.encode())
            async with asyncio.timeout(_ANSWER_SECONDS):
                said = await reader.readuntil(b"\r\n\r\n")
        except asyncio.IncompleteReadError, ConnectionError:
            # It closed as it restarts
            writer.close()
            await asyncio.sleep(_TRY_AGAIN_SECONDS)
            continue
        except BaseException:
            writer.close()
            raise
        if said.split(b" ")[1:2] != [b"101"]:
            writer.close()
            msg = f"the sandbox refuses Jess: {said.split(b'\r\n')[0].decode(errors='replace')}"
            raise SandboxUnavailableError(msg)
        return reader, writer


async def _beat(writer: StreamWriter) -> None:
    """The run's lease: it ends when this stops."""
    with contextlib.suppress(ConnectionError):
        while True:
            await asyncio.sleep(ALIVE_SECONDS)
            writer.write(frame(Kind.ALIVE))
            await writer.drain()


async def _say(writer: StreamWriter, lines: AsyncIterable[bytes]) -> None:
    """Until the run ended: what is said after that is for nobody."""
    with contextlib.suppress(ConnectionError):
        async for line in lines:
            writer.write(frame(Kind.MESSAGE, line))
            await writer.drain()


async def _started(reader: StreamReader) -> None:
    said = await read_frame(reader)
    if said is not None and said[0] is Kind.REFUSED:
        raise RunRefusedError(said[1].decode(errors="replace"))
    if said is None or said[0] is not Kind.STARTED:
        msg = "it didn't start the run"
        raise FrameError(msg)


async def _to_its_end(
    reader: StreamReader, writer: StreamWriter, on_message: OnMessage | None, most_bytes: int
) -> Ended:
    """Its frames are read while a message is answered: it may end meanwhile, and says why."""
    messages: asyncio.Queue[bytes] = asyncio.Queue(_MOST_WAITING)
    try:
        async with asyncio.TaskGroup() as both:
            answering = both.create_task(_answer(messages, writer, on_message))
            with _its_failures():
                ended = await _read(reader, messages, most_bytes)
            # Each message it sent is heard, also when nobody waits for the answer any more
            await messages.join()
            answering.cancel()
            return ended
    except ExceptionGroup as group:
        # The one that stopped the other: what `on_message` raised, as it raised it
        raise group.exceptions[0] from None


async def _answer(messages: asyncio.Queue[bytes], writer: StreamWriter, on_message: OnMessage | None) -> None:
    while True:
        message = await messages.get()
        answer = None if on_message is None else await on_message(message)
        # It may have ended
        if answer is not None and not writer.is_closing():
            with contextlib.suppress(ConnectionError):
                writer.write(frame(Kind.MESSAGE, answer))
                await writer.drain()
        messages.task_done()


async def _read(reader: StreamReader, messages: asyncio.Queue[bytes], most_bytes: int) -> Ended:
    parts = {Kind.OUT: bytearray(), Kind.ERR: bytearray(), Kind.FILES: bytearray()}
    while (said := await read_frame(reader)) is not None:
        kind, content = said
        if kind in parts:
            parts[kind] += content
        elif kind is Kind.MESSAGE:
            await messages.put(content)
        elif kind is Kind.ENDED:
            ended = _Ended.model_validate_json(content)
            whole = ended.reason is Reason.FINISHED and parts[Kind.FILES]
            files, refused = unpack(bytes(parts[Kind.FILES]), most_bytes) if whole else ({}, ())
            return Ended(ended.reason, ended.exit_code, bytes(parts[Kind.OUT]), bytes(parts[Kind.ERR]), files, refused)
        else:
            break
    msg = "the connection closed before its end"
    raise FrameError(msg)
