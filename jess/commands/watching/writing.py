"""
The run that writes a script that watches (tech §3.3, D199): one typed answer of a model at a time, with no tool.

It gets the words of the page, or the service's answer, once nothing in them seems to give orders, and what you want to
be told of, or the number of a goal to read there. What it writes is checked as any script, then tried on that text: it has to recognise it, and to say what the
model itself read there.
"""

import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.library.changing import Wanted, checked, keep, look_over
from jess.commands.library.recorded import Library
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.watching.keeping import PREFIX, KeepWatch, is_only_a_watch
from jess.commands.watching.reading import Read, Target, read_now
from jess.commands.watching.running import CantTellError, run_watch
from jess.db.database import data_root
from jess.db.fencing import RunStoppedError
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.library.tree import script_path, test_of
from jess.library.watching import Look, Seen

TRIES = 3
# Of the text, for the model. The script gets all of it
_SHOWN = 30_000
_COMMANDS = frozenset({KeepWatch.command})
_NO_ANSWER = "The answer was cut, or didn't fit its type. Write a shorter script"
_SLUG = 40


def _plain(text: str) -> str:
    return text.replace("\0", "")


class WatchScript(BaseModel):
    """`can_tell` false: the text says nothing of it, and never would. The rest is then empty."""

    model_config = ConfigDict(extra="forbid")
    can_tell: bool
    # Whether it has happened already, as the text says
    happened: bool = False
    # For a script that reads a number: that number, as the text has it today
    number: float | None = None
    code: Annotated[str, Field(max_length=30_000), AfterValidator(_plain)] = ""
    tests: Annotated[str, Field(max_length=30_000), AfterValidator(_plain)] = ""


class NothingToWatchError(CommandError):
    code = "nothing_to_watch"

    def __init__(self) -> None:
        super().__init__("What is there says nothing about it, so I can't tell from there. Another page may")


class NoWatchWrittenError(CommandError):
    code = "no_watch_written"

    def __init__(self) -> None:
        super().__init__(f"I tried {TRIES} times to write what would look there, and none worked")


@dataclass(frozen=True)
class Asked:
    # After "when": "the ski pass goes on sale". Of a number: what it is, "what is left of the loan, in euros"
    says: str
    target: Target
    space_id: UUID | None
    # The script there is, to mend, and what it said of the text. None: a new one
    script: str | None = None
    why: str = ""
    # Where the page was at first
    lands: str | None = None
    # It reads a number, and tells of nothing
    of_number: bool = False


@dataclass(frozen=True)
class Written:
    script: str
    read: Read
    seen: Seen
    happened: bool


@dataclass(frozen=True)
class _At:
    """What each try works with."""

    held: HeldRun
    asked: Asked
    library: Library
    read: Read
    name: str


def _named(says: str) -> str:
    slug = "_".join(re.findall(r"[a-z0-9]+", says.lower()))[:_SLUG].strip("_")
    return f"{PREFIX}{slug or 'page'}_{uuid.uuid4().hex[:6]}"


async def write_watch(asking: HeldRun, asked: Asked) -> Written:
    """Written, checked, tried on what is there now, then kept. Raises a `CommandError`, and nothing is kept."""
    async with _run(asking) as held:
        library = await look_over(Bench.of(held))
        read = await read_now(held, asked.target, asked.lands)
        written = await _in_tries(_At(held, asked, library, read, asked.script or _named(asked.says)))
        await finish(held, Outcome(result=RunResult.DELIVER, output=f"Wrote {written.script}"))
        return written


@asynccontextmanager
async def _run(asking: HeldRun) -> AsyncIterator[HeldRun]:
    async with asking.work().transaction() as session:
        new = NewRun(RunKind.MODEL, "run", parent_run_id=asking.id, item_id=asking.item_id, tainted=True)
        run_id = await open_run(session, new)
    async with hold(asking.record, asking.client, run_id) as held:
        try:
            yield held
        except RunStoppedError:
            raise
        except Exception as error:
            said = str(error) if isinstance(error, CommandError) else type(error).__name__
            await finish(held, Outcome(result=RunResult.FAILED, output=said))
            raise


async def _in_tries(at: _At) -> Written:
    told = _told(at)
    failed = _before(at)
    for _ in range(TRIES):
        tried = await _try(at, f"{told}\n\n{failed}" if failed else told)
        if isinstance(tried, Written):
            return tried
        failed = tried
    raise NoWatchWrittenError


async def _try(at: _At, told: str) -> Written | str:
    """What went wrong, for the next one."""
    from jess.ai.failures import AnswerCutError, InvalidOutputError  # noqa: PLC0415 - `jess.ai` uses the commands

    try:
        said = await _answer(at, told)
    except AnswerCutError, InvalidOutputError:
        return _NO_ANSWER
    if not said.can_tell:
        raise NothingToWatchError
    path, bench = script_path(at.name), Bench.of(at.held)
    files = {path: said.code.encode(), test_of(path): said.tests.encode()}
    result = await checked(bench, at.library, files, tidy=True)
    if not result.passed:
        return _again("\n\n".join(result.problems), said)
    try:
        seen = await run_watch(bench, at.name, result.tree[path], Look(text=at.read.text))
    except CantTellError as error:
        return _again(f"It passed its checks, then failed on the text above. {error}", said)
    if (wrong := _differs(at.asked, seen, said)) is not None:
        return _again(wrong, said)
    does = f"read {at.asked.says}" if at.asked.of_number else f"tell when {at.asked.says}"
    wanted = Wanted(files, does[:200], at.asked.space_id)
    await keep(bench, at.held.work(_COMMANDS), wanted, at.library, made=result, by=KeepWatch)
    return Written(at.name, at.read, seen, said.happened)


def _differs(asked: Asked, seen: Seen, said: WatchScript) -> str | None:
    """What the script sees beside what the model read itself, when they aren't the same."""
    if asked.of_number:
        if seen.number is not None and seen.number == said.number:
            return None
        return f"On the text above, number is {seen.number}, and you say {said.number}"
    if seen.came_true is not None and seen.came_true != said.happened:
        return f"On the text above, came_true is {seen.came_true}, and you say {said.happened}"
    return None


async def _answer(at: _At, told: str) -> WatchScript:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.reader import Material, read_outside  # noqa: PLC0415

    held, path = at.held, script_path(at.name)
    async with held.work().transaction() as session:
        user, name = await require_user(session), await assistant_name(session, data_root(session))
    purpose = Purpose(Role.RESEARCH, space_id=at.asked.space_id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user, purpose)

    def problem(said: WatchScript) -> str | None:
        if said.can_tell and not is_only_a_watch({path: said.code, test_of(path): said.tests}):
            return (
                "The script and its tests import library.watching, pydantic, pytest in the tests and plain Python"
                " alone, and use no clock, file or network"
            )
        return None

    material = Material(at.read.found_in, "What it says now", at.read.text[:_SHOWN])
    instructions = prompt("write-reading" if at.asked.of_number else "write-watch", name)
    return await read_outside(held, model, instructions, material, WatchScript, beside=told, problem=problem)


def _told(at: _At) -> str:
    where = f"the page {at.asked.target.page}" if at.asked.target.page else f"{at.read.name}, a service they connected"
    wants = f"to follow this number: {at.asked.says}" if at.asked.of_number else f"to be told when {at.asked.says}"
    return (
        f"Write {script_path(at.name)}, whose tests import library.scripts.{at.name}.\n"
        f"The user wants {wants}.\nThe text is from {where}."
    )


def _before(at: _At) -> str:
    if at.asked.script is None:
        return ""
    old = at.library.in_use.get(script_path(at.name), b"").decode()
    return f"It was written before, and no longer works: {at.asked.why}. Mend it. It was:\n\n{old}"


def _again(why: str, said: WatchScript) -> str:
    return f"Your last try didn't work.\n\n{why}\n\nThe script was:\n\n{said.code}\n\nIts tests were:\n\n{said.tests}"
