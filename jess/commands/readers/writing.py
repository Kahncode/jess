"""
The run that writes a reader (tech §2.9, §4.6; D149, D188): one typed answer of a model at a time, with no tool.

It gets the kind of the file, its size and how it is built (`jess.parsing.shapes`), and of a try that failed the script
it wrote, what the checks said and the error of code (`running`). It never gets a word of the file, so what it writes
can't come from one: the run isn't tainted, and the reader is kept without a question. The run that reads the file is.
"""

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.library.changing import Wanted, checked, keep
from jess.commands.library.installing import installed
from jess.commands.library.listing import offered
from jess.commands.library.recorded import Library
from jess.commands.models.roles import Role
from jess.commands.readers.kinds import FileKind
from jess.commands.readers.running import Reader, ReaderFailedError, run_reader
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.sources.queueing import STOPPED, CantReadError
from jess.db.database import data_root
from jess.db.fencing import RunStoppedError, check_fence
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.library.described import misshapen
from jess.library.tree import SHARED, Tree, is_test, script_path, test_of
from jess.parsing.shapes import Shape

TRIES = 3
_COMMANDS = frozenset({"library.keep"})
_NO_ANSWER = "The answer was cut, or didn't fit its type. Write a shorter script"


def _plain(text: str) -> str:
    return text.replace("\0", "")


class Script(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The whole of the script, then of its tests
    code: Annotated[str, Field(max_length=60_000), AfterValidator(_plain)]
    tests: Annotated[str, Field(max_length=60_000), AfterValidator(_plain)]


@dataclass(frozen=True)
class WrittenReader:
    # With the reader in it
    library: Library
    # What it read of the file it was written for
    parts: list[tuple[str, str]]


@dataclass(frozen=True)
class _Failed:
    script: Script | None
    why: str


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
        async with _run(reading) as held:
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


@asynccontextmanager
async def _run(reading: HeldRun) -> AsyncIterator[HeldRun]:
    async with reading.work().transaction() as session:
        # Not tainted, though the run that asks is: nothing the file says reaches it
        run_id = await open_run(session, NewRun(RunKind.MODEL, "run", parent_run_id=reading.id))
    async with hold(reading.record, reading.client, run_id) as held:
        try:
            yield held
        except RunStoppedError:
            raise
        except Exception as error:
            said = str(error) if isinstance(error, CommandError) else type(error).__name__
            await finish(held, Outcome(result=RunResult.FAILED, output=said))
            raise


async def _in_tries(held: HeldRun, library: Library, file: _File, told: str) -> WrittenReader | None:
    failed: _Failed | None = None
    for _ in range(TRIES):
        tried = await _try(held, library, file, told if failed is None else f"{told}\n\n{_again(failed)}")
        if isinstance(tried, WrittenReader):
            return tried
        failed = tried
    return None


async def _try(held: HeldRun, library: Library, file: _File, told: str) -> WrittenReader | _Failed:
    from jess.ai.failures import AnswerCutError, InvalidOutputError  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.sandbox.running import NoSandboxError  # noqa: PLC0415 - and so does the sandbox's

    path = script_path(file.kind.reader)
    try:
        script = await _answer(held, library, path, file.space_id, told)
    except AnswerCutError, InvalidOutputError:
        return _Failed(None, _NO_ANSWER)
    bench, files = Bench.of(held), _files(path, script)
    result = await checked(bench, library, files, tidy=True)
    if not result.passed:
        return _Failed(script, "\n\n".join(result.problems))
    reader = Reader(file.kind.reader, result.tree, await installed(bench, result.tree))
    try:
        parts = await run_reader(bench, reader, file.content)
    except ReaderFailedError as error:
        return _Failed(script, f"It passed its checks, then failed on the file. {error.why}")
    except NoSandboxError:
        # It was there for the checks. As a try, so that a file that breaks it isn't paid for again every hour
        return _Failed(script, "It passed its checks, then took the sandbox down with it on the file")
    wanted = Wanted(files, f"read {_said(file.kind)}")
    kept, _ = await keep(bench, held.work(_COMMANDS), wanted, library, made=result)
    return WrittenReader(kept, parts)


async def _answer(held: HeldRun, library: Library, path: str, space_id: UUID | None, told: str) -> Script:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    async with held.work().transaction() as session:
        user, name = await require_user(session), await assistant_name(session, data_root(session))
    purpose = Purpose(Role.RESEARCH, space_id=space_id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user, purpose)

    def problem(script: Script) -> str | None:
        tree = library.with_files(_files(path, script))
        wrong = misshapen(tree)
        if not wrong and not Reader(path.rpartition("/")[2].removesuffix(".py"), tree, {}).is_apart:
            wrong = ["A reader declares packages alone: no tool, host or key"]
        return "\n".join(wrong) or None

    return await structured(model, prompt("write-reader", name), told, Script, problem)


def _files(path: str, script: Script) -> dict[str, bytes | None]:
    return {path: script.code.encode(), test_of(path): script.tests.encode()}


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
    shared = [path for path in sorted(tree) if path.startswith(SHARED) and not is_test(path)]
    offers = [f"- {path}: {'; '.join(said)}" for path in shared if (said := offered(tree[path]))]
    return "\n".join([*lines, *(["", "What library/shared/ offers:", *offers] if offers else [])])


def _again(failed: _Failed) -> str:
    said: Sequence[str] = ["Your last try didn't work.", failed.why]
    if failed.script is not None:
        said = [*said, "The script was:", failed.script.code, "Its tests were:", failed.script.tests]
    return "\n\n".join(said)
