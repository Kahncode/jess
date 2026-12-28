"""
A dump, from the worker's side (tech §2.9, §4.8): its archives unpacked to the disk, then what is in each file.

Both are done in the confined process, which a file may have taken over. So what it says is checked again here: the paths,
the counts and the sizes. And no file ever has the name it came with: each is a number in one folder.
"""

import asyncio
import json
from asyncio.subprocess import PIPE, Process
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import IO, Self

from pydantic import ValidationError

from jess.parsing.model import Answered, Asked, Limits, ParseError, Problem, Sifted
from jess.parsing.parent import end_child, ended, slot, start_child
from jess.parsing.sifting import LENGTH
from jess.parsing.unpacking import HEADER, DumpLimits, Frame, may_be_archive, safe_path

_HEAD = 512
_MOST_FRAME = 1024 * 1024
# An archive in an archive that can't be opened is a file like any other
_LEFT_AS_IT_IS = {Problem.DAMAGED, Problem.PROTECTED}


@dataclass(frozen=True)
class Unpacked:
    """A file on the disk, and where it was in the dump: in `notes.zip/ideas/one.md`, it was in an archive in it."""

    number: int
    path: str


type Beat = Callable[[], Awaitable[None]]


class Unpacking:
    """One dump into `folder`, within the limits of all of it. `beat` is called as it goes on, and may stop it."""

    def __init__(self, folder: Path, beat: Beat, limits: DumpLimits = DumpLimits()) -> None:  # noqa: B008 - frozen
        self._folder, self._beat, self._limits = folder, beat, limits
        self._bytes = self._files = self._last = 0
        self.found: list[Unpacked] = []

    async def add(self, path: Path, name: str) -> None:
        """A file as it was added: the files in it, when it is an archive, else itself. It is moved there, or deleted."""
        try:
            async with asyncio.timeout(self._limits.seconds):
                is_archive = await self._open(path, "", 0)
        except TimeoutError:
            raise ParseError(Problem.TOOK_TOO_LONG) from None
        if is_archive:
            await asyncio.to_thread(path.unlink)
        else:
            self._last += 1
            target = self._folder / str(self._last)
            self._count(files=1, unpacked=(await asyncio.to_thread(path.stat)).st_size)
            await asyncio.to_thread(path.replace, target)
            self.found.append(Unpacked(self._last, safe_path(name)))

    async def _open(self, path: Path, within: str, depth: int) -> bool:
        """False: it isn't an archive."""
        if not may_be_archive(await asyncio.to_thread(_head, path)):
            return False
        if depth > self._limits.depth:
            raise ParseError(Problem.TOO_MUCH_INSIDE)
        already = len(self.found)
        try:
            if not await self._unpack(path, within):
                return False
        except ParseError as error:
            if depth == 0 or error.code not in _LEFT_AS_IT_IS:
                raise
            for each in self.found[already:]:
                await self._forget(each)
            del self.found[already:]
            return False
        for each in self.found[already:]:
            if await self._open(self._folder / str(each.number), each.path, depth + 1):
                self.found.remove(each)
                await self._forget(each)
        return True

    async def _forget(self, each: Unpacked) -> None:
        """Its place is free again. It still counts as a file: archives of nothing but archives end too."""
        path = self._folder / str(each.number)
        self._bytes -= (await asyncio.to_thread(path.stat)).st_size
        await asyncio.to_thread(path.unlink)

    def _count(self, *, files: int = 0, unpacked: int = 0) -> None:
        self._files += files
        self._bytes += unpacked
        if self._files > self._limits.files or self._bytes > self._limits.unpacked_bytes:
            raise ParseError(Problem.TOO_MUCH_INSIDE)

    async def _unpack(self, path: Path, within: str) -> bool:
        limits = Limits(seconds=self._limits.seconds)
        with await asyncio.to_thread(path.open, "rb") as archive:
            async with slot(), _running(("unpack", json.dumps(asdict(self._limits))), archive, limits) as process:
                return await self._receive(process, within)

    async def _receive(self, process: Process, within: str) -> bool:
        out: IO[bytes] | None = None
        path = ""
        try:
            while True:
                frame, content = await _next(process)
                await self._beat()
                if frame is Frame.FILE and out is None:
                    path = _path(content, within)
                    self._count(files=1)
                    self._last += 1
                    self.found.append(Unpacked(self._last, path))
                    out = await asyncio.to_thread((self._folder / str(self._last)).open, "wb")
                elif frame is Frame.DATA and out is not None:
                    self._count(unpacked=len(content))
                    await asyncio.to_thread(out.write, content)
                elif frame is Frame.END and out is not None:
                    await asyncio.to_thread(out.close)
                    out = None
                elif frame in {Frame.DONE, Frame.NOT_ONE} and out is None:
                    return frame is Frame.DONE
                elif frame is Frame.PROBLEM:
                    raise ParseError(_problem(content))
                else:
                    raise ParseError(Problem.STOPPED)
        finally:
            if out is not None:
                out.close()


def _head(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(_HEAD)


def _path(content: bytes, within: str) -> str:
    try:
        said = json.loads(content)
    except ValueError:
        said = None
    if not isinstance(said, str) or not (path := safe_path(said)):
        raise ParseError(Problem.STOPPED)
    return f"{within}/{path}" if within else path


def _problem(content: bytes) -> Problem:
    try:
        return Problem(content.decode("ascii", "replace"))
    except ValueError:
        return Problem.STOPPED


async def _next(process: Process) -> tuple[Frame, bytes]:
    head = await _exactly(process, HEADER)
    length = int.from_bytes(head[1:], "big")
    try:
        frame = Frame(head[:1])
    except ValueError:
        raise ParseError(Problem.STOPPED) from None
    if length > _MOST_FRAME:
        raise ParseError(Problem.STOPPED)
    return frame, await _exactly(process, length)


async def _exactly(process: Process, count: int) -> bytes:
    assert process.stdout is not None  # noqa: S101 - it is a pipe
    try:
        return await process.stdout.readexactly(count)
    except asyncio.IncompleteReadError:
        raise ParseError(ended(await process.wait())) from None


@asynccontextmanager
async def _running(asked: Sequence[str], file: IO[bytes] | int, limits: Limits) -> AsyncIterator[Process]:
    process = await start_child(asked, file, limits)
    try:
        yield process
    finally:
        await end_child(process)


class Sifting:
    """
    Going through the files of a dump one by one, in one process as long as it holds.

    Use it as `async with`. A file it can't go through raises `ParseError`, and the next has a process of its own.
    """

    def __init__(self, limits: Limits = Limits(), most_bytes: int = 64 * 1024 * 1024) -> None:  # noqa: B008 - frozen
        self._limits, self._most = limits, most_bytes
        self._process: Process | None = None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._end()

    async def ask(self, path: Path, asked: Asked) -> Sifted:
        """`asked.size` is set here."""
        size = (await asyncio.to_thread(path.stat)).st_size
        if size > self._most:
            raise ParseError(Problem.TOO_MUCH_INSIDE)
        try:
            async with slot(), asyncio.timeout(self._limits.seconds):  # in this order: waiting for it isn't its time
                return await self._answer(path, asked.model_copy(update={"size": size}))
        except TimeoutError:
            await self._end()
            raise ParseError(Problem.TOOK_TOO_LONG) from None
        except ParseError as error:
            if error.code not in {Problem.DAMAGED, Problem.PROTECTED, Problem.TOO_MUCH_INSIDE}:
                await self._end()
            raise

    async def _answer(self, path: Path, asked: Asked) -> Sifted:
        # The time of one file is what limits it: the process itself may go on for the whole dump
        process = self._process or await start_child(
            ("sift",), PIPE, replace(self._limits, seconds=DumpLimits().seconds)
        )
        self._process = process
        assert process.stdin is not None  # noqa: S101 - it is a pipe
        question = asked.model_dump_json().encode()
        content = await asyncio.to_thread(path.read_bytes)
        try:
            process.stdin.write(len(question).to_bytes(LENGTH, "big") + question + content)
            await process.stdin.drain()
        except ConnectionError:
            raise ParseError(ended(await process.wait())) from None
        length = int.from_bytes(await _exactly(process, LENGTH), "big")
        if length > self._limits.output_bytes:
            raise ParseError(Problem.STOPPED)
        try:
            answered = Answered.model_validate_json(await _exactly(process, length))
        except ValidationError:
            raise ParseError(Problem.STOPPED) from None
        if answered.sifted is None:
            raise ParseError(answered.problem or Problem.STOPPED)
        return answered.sifted

    async def _end(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            await end_child(process)
