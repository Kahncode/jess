"""A file of a kind Jess has no reader of its own for (tech §2.9): read by a script of the library, written when none can."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID
from weakref import WeakKeyDictionary

from sqlalchemy import select

from jess.commands.library.changing import look_over
from jess.commands.library.installing import installed
from jess.commands.library.ran import EndedScript, record_script
from jess.commands.library.recorded import Library
from jess.commands.readers.kinds import FileKind, near
from jess.commands.readers.running import Reader, ReaderFailedError, run_reader
from jess.commands.readers.writing import write_reader
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import RunResult
from jess.commands.sources.queueing import CantReadError, Failure
from jess.db.library_models import LibraryFile
from jess.library.bench import Bench
from jess.library.tree import is_script, script_name, script_path
from jess.parsing import ParseError
from jess.parsing.model import Problem
from jess.parsing.shapes import Shape

_FAILS = Failure("reader_failed", "I read other files of this kind, but not this one. I keep it as it is", again=False)

# One reader is written at a time: another file of the kind waits for it, rather than have a second one written
_writing: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()


@dataclass(frozen=True)
class UnknownFile:
    content: bytes
    kind: FileKind
    shape: Shape
    space_id: UUID | None


async def read_unknown(held: HeldRun, file: UnknownFile) -> list[tuple[str, str]] | None:
    """Its text by parts. None: no reader could be written. Raises `CantReadError` when its kind's own fails on it."""
    bench = Bench.of(held)
    library = await look_over(bench)
    if (parts := await _read_by_one_there(held, bench, library, file)) is not None:
        return parts
    async with _writing.setdefault(asyncio.get_running_loop(), asyncio.Lock()):
        now = await look_over(bench)
        if now.in_use != library.in_use and (parts := await _read_by_one_there(held, bench, now, file)) is not None:
            return parts
        started = datetime.now(UTC)
        written = await write_reader(held, now, file.kind, file.shape, file.content, file.space_id)
    if written is None:
        return None
    await _record(held, written.library, file.kind.reader, started, None)
    return written.parts


async def _read_by_one_there(
    held: HeldRun, bench: Bench, library: Library, file: UnknownFile
) -> list[tuple[str, str]] | None:
    """None: none is there for its kind, and none of a near one reads it."""
    usable = await _usable(held, library, file.space_id)
    own = file.kind.reader
    names = [own] if own in usable else near(file.kind, usable)
    if own not in usable and library.seen(script_path(own)) != (None, None):
        # You changed it by hand and it doesn't pass, or it is for another space: never written over
        raise CantReadError(_FAILS)
    packages = await installed(bench, library.in_use) if names else {}
    for name in names:
        started = datetime.now(UTC)
        try:
            parts = await run_reader(bench, Reader(name, library.in_use, packages), file.content)
        except ReaderFailedError as error:
            if name != own:
                continue
            # A file never has a reader that others are read by written again: it may be damaged, or made for that
            await _record(held, library, name, started, error)
            if error.problem is Problem.STOPPED:
                raise CantReadError(_FAILS) from error
            raise ParseError(error.problem) from error
        await _record(held, library, name, started, None)
        return parts
    return None


async def _usable(held: HeldRun, library: Library, space_id: UUID | None) -> set[str]:
    query = select(LibraryFile.path, LibraryFile.space_id)
    async with held.work().transaction() as session:
        spaces = {path: space for path, space in (await session.execute(query)).all()}  # noqa: C416 - typed rows
    return {script_name(path) for path in library.in_use if is_script(path) and spaces.get(path) in {None, space_id}}


async def _record(
    held: HeldRun, library: Library, name: str, started: datetime, failed: ReaderFailedError | None
) -> None:
    version = library.version(script_path(name))
    assert version is not None  # noqa: S101 - it just ran
    # Never the file's words, which its passages have
    result, said = (RunResult.DELIVER, "Read a file") if failed is None else (RunResult.FAILED, failed.why)
    await record_script(held, EndedScript(name, version, started, result, said))
