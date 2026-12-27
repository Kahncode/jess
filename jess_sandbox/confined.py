"""A run's processes: started in namespaces of their own, and ended all together."""

import asyncio
import contextlib
import json
import os
import signal
import socket
from asyncio.subprocess import PIPE, Process
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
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
    # The run's end of the channel is its open file JESS_CHANNEL
    messages: asyncio.StreamReader
    to_run: asyncio.StreamWriter
    # Its files, as a tar, once the program ended
    left: asyncio.StreamReader
    # A handle on the first process of its namespace, whose end is that of every other. Not its number, which the kernel
    # gives again
    first: int | None = None
    _open: list[asyncio.BaseTransport] = field(default_factory=list)

    @classmethod
    async def start(cls, asked: Asked, command: Command = confine.command) -> Self:
        ours, theirs = socket.socketpair()
        with _pipe() as (told, telling), _pipe() as (left, leaving), theirs:
            files = {"told": telling, "channel": theirs.fileno(), "left": leaving}
            try:
                process = await asyncio.create_subprocess_exec(
                    *command(asked.program, asked.limits, **files),
                    stdin=PIPE,
                    stdout=PIPE,
                    stderr=PIPE,
                    # Never the service's own: a run can read what its first process was started with
                    env=confine.environment(asked.environment),
                    pass_fds=tuple(files.values()),
                    limit=_READ,
                )
            except BaseException:
                ours.close()
                raise
            messages, to_run = await asyncio.open_connection(sock=ours, limit=MOST_BYTES)
            status, status_end = await _reading(told)
            files_left, left_end = await _reading(left)
        run = cls(process, messages, to_run, files_left, _open=[status_end, left_end])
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
            for transport in self._open:
                transport.close()


@contextmanager
def _pipe() -> Iterator[tuple[int, int]]:
    """The reading end becomes a stream's, which closes it. The writing end is the run's: closed here once it has it."""
    reading, writing = os.pipe()
    try:
        yield reading, writing
    except BaseException:
        with contextlib.suppress(OSError):
            os.close(reading)
        raise
    finally:
        os.close(writing)


async def _reading(number: int) -> tuple[asyncio.StreamReader, asyncio.BaseTransport]:
    reader = asyncio.StreamReader(limit=_READ)
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(number, "rb", buffering=0)
    )
    return reader, transport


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
