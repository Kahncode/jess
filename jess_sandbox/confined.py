"""A run's processes: started in namespaces of their own, and ended all together."""

import asyncio
import contextlib
import json
import os
import signal
import socket
from asyncio.subprocess import PIPE, Process
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Self

from jess_sandbox import confine
from jess_sandbox.asked import Asked
from shared.sandbox_frames import MOST_BYTES

Command = Callable[..., Sequence[str]]
_READ = 64 * 1024


@dataclass
class Confined:
    process: Process
    # What it prints. Not through asyncio's own pipes: on some Python 3.14 releases, 3.14.4 among them, `process.wait()`
    # waits for their end too (gh-119710), which never comes once nobody reads a full one
    out: asyncio.StreamReader
    err: asyncio.StreamReader
    # The run's end of the channel is its open file JESS_CHANNEL
    messages: asyncio.StreamReader
    to_run: asyncio.StreamWriter
    # Its files, as a tar, once the program ended
    left: asyncio.StreamReader
    # Where it hands over what it listens on, when it has a way out (`way_out`)
    gate: socket.socket
    # A handle on the first process of its namespace, whose end is that of every other. Not its number, which the kernel
    # gives again
    first: int | None = None
    _open: list[asyncio.BaseTransport] = field(default_factory=list)

    @classmethod
    async def start(cls, asked: Asked, command: Command = confine.command) -> Self:
        # The process last: once it is there, nothing is waited for until `run.end` can end it
        async with (
            _pipe() as (status, status_end, telling),
            _pipe() as (files_left, left_end, leaving),
            _pipe() as (printed, out_end, outing),
            _pipe() as (errors, err_end, erring),
            _channel() as (messages, to_run, theirs),
            _gate() as (gate, handing),
        ):
            files = {"told": telling, "channel": theirs, "left": leaving}
            if asked.way_out is not None:
                files["gate"] = handing
            process = await asyncio.create_subprocess_exec(
                *command(asked.program, asked.limits, **files),
                stdin=PIPE,
                stdout=outing,
                stderr=erring,
                # Never the service's own: a run can read what its first process was started with
                env=confine.environment(asked.environment),
                pass_fds=tuple(files.values()),
            )
        ends = [status_end, left_end, out_end, err_end]
        run = cls(process, printed, errors, messages, to_run, files_left, gate, _open=ends)
        try:
            run.first = await _first_process(status)
        except BaseException:
            await run.end()
            raise
        return run

    async def end(self) -> None:
        """Every process of the run, gone when it returns."""
        try:
            if self.first is not None:
                with contextlib.suppress(ProcessLookupError):
                    signal.pidfd_send_signal(self.first, signal.SIGKILL)
            if self.process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    self.process.kill()
            await self.process.wait()
            if self.first is not None:
                # The kernel ends a namespace's first process only after all the others
                await _ended(self.first)
                # bubblewrap ends without burying it, which leaves it to this process, the container's first
                with contextlib.suppress(ChildProcessError):
                    os.waitid(os.P_PIDFD, self.first, os.WEXITED | os.WNOHANG)  # noqa: ASYNC222 - it never waits
        finally:
            if self.first is not None:
                os.close(self.first)
                self.first = None
            self.to_run.close()
            self.gate.close()
            for transport in self._open:
                transport.close()


@asynccontextmanager
async def _pipe() -> AsyncIterator[tuple[asyncio.StreamReader, asyncio.BaseTransport, int]]:
    """
    A pipe's stream, its transport, and its writing end, which is the run's: closed here once it has it.

    The transport alone closes the reading end. Closed twice by its number, it could be another run's file by then.
    """
    reading, writing = os.pipe()
    try:
        reader = asyncio.StreamReader(limit=_READ)
        transport, _ = await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(reading, "rb", buffering=0)
        )
        try:
            yield reader, transport, writing
        except BaseException:
            transport.close()
            raise
    finally:
        os.close(writing)


@asynccontextmanager
async def _channel() -> AsyncIterator[tuple[asyncio.StreamReader, asyncio.StreamWriter, int]]:
    """Our end as streams, and the run's, closed here once it has it."""
    ours, theirs = socket.socketpair()
    with theirs:
        reader, writer = await asyncio.open_connection(sock=ours, limit=MOST_BYTES)
        try:
            yield reader, writer, theirs.fileno()
        except BaseException:
            writer.close()
            raise


@asynccontextmanager
async def _gate() -> AsyncIterator[tuple[socket.socket, int]]:
    ours, theirs = socket.socketpair()
    ours.setblocking(False)  # noqa: FBT003 - its only argument
    with theirs:
        try:
            yield ours, theirs.fileno()
        except BaseException:
            ours.close()
            raise


async def _first_process(status: asyncio.StreamReader) -> int | None:
    """Bubblewrap says it before the program starts. None: it couldn't make the namespaces, or all has ended."""
    line = await status.readline()
    with contextlib.suppress(ProcessLookupError):
        return os.pidfd_open(int(json.loads(line)["child-pid"])) if line else None
    return None


async def _ended(process: int) -> None:
    loop, ended = asyncio.get_running_loop(), asyncio.Event()
    loop.add_reader(process, ended.set)
    try:
        await ended.wait()
    finally:
        loop.remove_reader(process)
