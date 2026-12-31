"""
The run that writes a reader (tech §2.9, §4.6; D149, D188): one typed answer of a model at a time, with no tool.

It gets the kind of the file, its size and how it is built (`jess.parsing.shapes`), and of a try that failed the script
it wrote, what the checks said and the error of code (`running`). It never gets a word of the file, so what it writes
can't come from one: the run isn't tainted, and the reader is kept without a question. The run that reads the file is.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from jess.commands.library.changing import Wanted, checked, keep
from jess.commands.library.installing import installed
from jess.commands.library.recorded import Library
from jess.commands.library.writing_alone import KEEPS, Asked, Failed, told_of_shared, written
from jess.commands.readers.kinds import FileKind
from jess.commands.readers.running import Reader, ReaderFailedError, run_reader
from jess.commands.runs.apart import run_apart
from jess.commands.runs.leases import HeldRun, finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.sources.queueing import STOPPED, CantReadError
from jess.db.fencing import RunStoppedError, check_fence
from jess.library.bench import Bench
from jess.library.tree import Tree, script_path
from jess.parsing.shapes import Shape

TRIES = 3


@dataclass(frozen=True)
class WrittenReader:
    # With the reader in it
    library: Library
    # What it read of the file it was written for
    parts: list[tuple[str, str]]


@dataclass(frozen=True)
class _File:
    content: bytes
    kind: FileKind
    space_id: UUID | None


async def write_reader(  # noqa: PLR0913, PLR0917 - the file, by what each part of it is for
    reading: HeldRun, library: Library, kind: FileKind, shape: Shape, content: bytes, space_id: UUID | None
) -> WrittenReader | None:
    """Written, checked, tried on the file, then kept. None: none of its tries read it, and nothing is kept."""
    try:
        # Not tainted, though the run that asks is: nothing the file says reaches it
        async with run_apart(reading) as held:
            told = _told(kind, shape, library.in_use)
            written = await _in_tries(held, library, _File(content, kind, space_id), told)
            said = f"Wrote {kind.reader}" if written else f"Wrote no reader in {TRIES} tries"
            await finish(held, Outcome(result=RunResult.DELIVER if written else RunResult.FAILED, output=said))
            return written
    except RunStoppedError:
        async with reading.work().transaction() as session:
            # Both, unless it was this one alone
            await check_fence(session)
        raise CantReadError(STOPPED) from None


async def _in_tries(held: HeldRun, library: Library, file: _File, told: str) -> WrittenReader | None:
    failed: Failed | None = None
    for _ in range(TRIES):
        tried = await _try(held, library, file, told if failed is None else f"{told}\n\n{failed.again()}")
        if isinstance(tried, WrittenReader):
            return tried
        failed = tried
    return None


async def _try(held: HeldRun, library: Library, file: _File, told: str) -> WrittenReader | Failed:
    from jess.sandbox.running import NoSandboxError  # noqa: PLC0415 - the sandbox's code uses the commands

    name = file.kind.reader
    script = await written(held, library, Asked(name, "write-reader", told, _wrong_needs(name), file.space_id))
    if isinstance(script, Failed):
        return script
    bench, files = Bench.of(held), script.files(name)
    result = await checked(bench, library, files, tidy=True)
    if not result.passed:
        return Failed(script, "\n\n".join(result.problems))
    reader = Reader(name, result.tree, await installed(bench, result.tree))
    try:
        parts = await run_reader(bench, reader, file.content)
    except ReaderFailedError as error:
        return Failed(script, f"It passed its checks, then failed on the file. {error.why}")
    except NoSandboxError:
        # It was there for the checks. As a try, so that a file that breaks it isn't paid for again every hour
        return Failed(script, "It passed its checks, then took the sandbox down with it on the file")
    wanted = Wanted(files, f"read {_said(file.kind)}")
    kept, _ = await keep(bench, held.work(KEEPS), wanted, library, made=result)
    return WrittenReader(kept, parts)


def _wrong_needs(name: str) -> Callable[[Tree], str | None]:
    def wrong(tree: Tree) -> str | None:
        return None if Reader(name, tree, {}).is_apart else "A reader declares packages alone: no tool, host or key"

    return wrong


def _said(kind: FileKind) -> str:
    return f"files that end with .{kind.ending}" if kind.ending else "a new kind of file"


def _told(kind: FileKind, shape: Shape, tree: Tree) -> str:
    """All that a model learns of the file. Each part is a number, or one of the names code has."""
    ending = f"Its name ends with .{kind.ending}." if kind.ending else "Its name has no ending."
    lines = [
        f"Write {script_path(kind.reader)}, whose tests import library.scripts.{kind.reader}.",
        f"The file: {kind.start.replace('_', ' ') or 'empty'}. {ending} How it is built, as code found it:",
        json.dumps(shape.model_dump(exclude_defaults=True), separators=(",", ":")),
    ]
    return "\n".join([*lines, *told_of_shared(tree)])
