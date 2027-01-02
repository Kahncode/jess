"""One run, from the place it waits for to its last frame, over the connection Jess opened for it."""

import asyncio
import contextlib
import json
from asyncio import StreamReader, StreamWriter
from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass, field

from jess_sandbox import confine, watch
from jess_sandbox.asked import Asked, RefusedError
from jess_sandbox.confined import Command, Confined
from jess_sandbox.places import Places
from jess_sandbox.way_out import PROXIES, way_out
from shared.sandbox_frames import LEASE_SECONDS, MOST_BYTES, FrameError, Kind, Reason, frame, read_frame

_READ = 64 * 1024
_MEMORY_EVERY_SECONDS = 0.25
# Messages for a run that doesn't read them
_MOST_WAITING = 4 * MOST_BYTES
# A tar's own headers, beside what the files hold
_TAR_SPARE = 8 * 1024 * 1024


class _OverError(Exception):
    """The run ends here."""

    def __init__(self, reason: Reason) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class Session:
    reader: StreamReader
    writer: StreamWriter
    places: Places
    command: Command = confine.command
    lease_seconds: float = LEASE_SECONDS
    proxies: Mapping[str, tuple[str, int]] = field(default_factory=lambda: PROXIES)
    _printed: int = field(default=0, init=False)
    # Jess sent the empty frame that ends the run's files
    _all_sent: bool = field(default=False, init=False)

    async def serve(self) -> None:
        try:
            asked = await self._asked()
        except RefusedError as error:
            await self._say(Kind.REFUSED, json.dumps({"why": str(error)}).encode())
            return
        # Jess is listened to all along, the wait for a place included: closing the connection ends either
        heard: asyncio.Queue[tuple[Kind, bytes]] = asyncio.Queue(maxsize=1)
        async with asyncio.TaskGroup() as both:
            listening = both.create_task(self._listen(heard))
            running = both.create_task(self._run_in_place(asked, heard))
            listening.add_done_callback(lambda _: running.cancel())
            running.add_done_callback(lambda _: listening.cancel())

    async def _asked(self) -> Asked:
        with contextlib.suppress(TimeoutError, FrameError):
            async with asyncio.timeout(self.lease_seconds):
                first = await read_frame(self.reader)
            if first is not None and first[0] is Kind.START:
                return Asked.read(first[1])
        msg = "not a run"
        raise RefusedError(msg)

    async def _listen(self, heard: asyncio.Queue[tuple[Kind, bytes]]) -> None:
        """Until Jess closes, falls silent or says something that isn't the protocol's: each is a Stop."""
        with contextlib.suppress(TimeoutError, FrameError):
            while True:
                async with asyncio.timeout(self.lease_seconds):
                    said = await read_frame(self.reader)
                if said is None:
                    return
                if said[0] is not Kind.ALIVE:
                    await heard.put(said)

    async def _run_in_place(self, asked: Asked, heard: asyncio.Queue[tuple[Kind, bytes]]) -> None:
        async with self.places.one(for_chat=asked.for_chat, browser=asked.browser):
            run = await Confined.start(asked, self.command)
            try:
                await self._say(Kind.STARTED)
                async with self._way_out(run, asked):
                    reason, code = await self._outcome(run, asked, heard)
            finally:
                await run.end()
        if reason is not Reason.PROTOCOL:
            await self._rest_of_files(heard)
        await self._say(Kind.ENDED, json.dumps({"reason": reason, "exit_code": code}).encode())

    def _way_out(self, run: Confined, asked: Asked) -> AbstractAsyncContextManager[None]:
        if asked.way_out is None:
            return nullcontext()
        return way_out(run.gate, asked.way_out, self.proxies[asked.route])

    async def _rest_of_files(self, heard: asyncio.Queue[tuple[Kind, bytes]]) -> None:
        """
        Dropped, when the run ended before it had them all.

        Closing a connection with something unread resets it: Jess, still sending, would never read why the run ended.
        """
        while not self._all_sent:
            kind, content = await heard.get()
            self._all_sent = kind is not Kind.FILES or not content

    async def _outcome(
        self, run: Confined, asked: Asked, heard: asyncio.Queue[tuple[Kind, bytes]]
    ) -> tuple[Reason, int | None]:
        try:
            async with asyncio.timeout(asked.limits.seconds):
                return Reason.FINISHED, await self._through(run, asked, heard)
        except TimeoutError:
            return Reason.TIME, None
        except ExceptionGroup as group:
            over, others = group.split(_OverError)
            if over is None or others is not None:
                raise
            return _reason(over), None

    async def _through(self, run: Confined, asked: Asked, heard: asyncio.Queue[tuple[Kind, bytes]]) -> int:
        async with asyncio.TaskGroup() as during:
            beside = [
                during.create_task(self._pass_on(run, heard)),
                during.create_task(_memory(run, asked.limits.memory_mb)),
            ]
            # Each to its end, which comes once every process of the run is gone
            async with asyncio.TaskGroup() as printed:
                printed.create_task(self._messages(run))
                for stream, kind in ((run.out, Kind.OUT), (run.err, Kind.ERR)):
                    printed.create_task(self._output(stream, kind, asked.limits.output_kb * 1024))
                printed.create_task(self._left(run.left, asked.limits.files_mb * 1024 * 1024 + _TAR_SPARE))
            code = await run.process.wait()
            for each in beside:
                each.cancel()
        return code

    async def _pass_on(self, run: Confined, heard: asyncio.Queue[tuple[Kind, bytes]]) -> None:
        """The files first, until the empty frame, then messages."""
        files = run.process.stdin
        assert files is not None  # noqa: S101 - a pipe
        while True:
            kind, content = await heard.get()
            if kind is Kind.FILES and not self._all_sent:
                self._all_sent = not content
                # It may have ended before it read them all: the rest is dropped, and its exit says why
                if not files.is_closing():
                    with contextlib.suppress(ConnectionError):
                        files.write(content)
                        await files.drain()
                if self._all_sent:
                    files.close()
            elif kind is Kind.MESSAGE and b"\n" not in content:
                if run.to_run.transport.get_write_buffer_size() > _MOST_WAITING:
                    raise _OverError(Reason.MESSAGES)
                run.to_run.write(content + b"\n")
            else:
                raise _OverError(Reason.PROTOCOL)

    async def _messages(self, run: Confined) -> None:
        while True:
            try:
                line = await run.messages.readuntil(b"\n")
            except asyncio.IncompleteReadError, ConnectionError:
                return
            except asyncio.LimitOverrunError as error:
                raise _OverError(Reason.MESSAGES) from error
            await self._say(Kind.MESSAGE, line[:-1])

    async def _output(self, stream: StreamReader, kind: Kind, most: int) -> None:
        while said := await stream.read(_READ):
            allowed = said[: max(most - self._printed, 0)]
            self._printed += len(said)
            if allowed:
                await self._say(kind, allowed)
            if self._printed > most:
                raise _OverError(Reason.OUTPUT)

    async def _left(self, files: StreamReader, most: int) -> None:
        sent = 0
        while part := await files.read(_READ):
            sent += len(part)
            if sent > most:
                raise _OverError(Reason.FILES)
            await self._say(Kind.FILES, part)

    async def _say(self, kind: Kind, content: bytes = b"") -> None:
        # Jess has gone: the listener ends the run
        with contextlib.suppress(ConnectionError):
            self.writer.write(frame(kind, content))
            await self.writer.drain()


async def _memory(run: Confined, most_mb: int) -> None:
    while True:
        if await asyncio.to_thread(watch.memory_mb, run.process.pid) > most_mb:
            raise _OverError(Reason.MEMORY)
        await asyncio.sleep(_MEMORY_EVERY_SECONDS)


def _reason(over: BaseException) -> Reason:
    while isinstance(over, BaseExceptionGroup):
        over = over.exceptions[0]
    return over.reason if isinstance(over, _OverError) else Reason.PROTOCOL
