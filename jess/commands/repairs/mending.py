"""
The run that mends a script that broke (tech §4.6, D171): one typed answer of a model at a time, with no tool.

It gets what `trouble` tells, and never a word of the data, so its fix can't come from one: the run isn't tainted, and
the fix goes live. Code holds it to that: the fix stays within the script and what it stands on, adds a test that fails
on the script as it was, passes every check, and widens nothing. Then the work is done again, which only counts once it
went to its end. From the second try, a reader that can do nothing else looks at the data, and answers with typed fields.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic_ai.models import Model

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.layer import CommandError
from jess.commands.library.changing import Wanted, checked, keep, look_over
from jess.commands.library.installing import installed
from jess.commands.library.mending import MendFiles
from jess.commands.library.recorded import Library
from jess.commands.models.roles import Role
from jess.commands.repairs.kept import note_try
from jess.commands.repairs.trouble import Seen, Trouble, told
from jess.commands.runs.apart import run_apart
from jess.commands.runs.leases import HeldRun, finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.database import data_root
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.library.checks import Checked, run_tests
from jess.library.described import misshapen
from jess.library.mended import wrong_fix
from jess.library.tree import is_test

TRIES = 3
_COMMANDS = frozenset({MendFiles.command})
_NO_ANSWER = "The answer was cut, or didn't fit. Give the files whole, and keep to what is asked"


class FixedFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Annotated[str, StringConstraints(max_length=200)]
    # All of the file, from now on
    text: Annotated[str, StringConstraints(max_length=60_000)]


class Fix(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: Annotated[list[FixedFile], Field(min_length=1, max_length=8)]


@dataclass(frozen=True)
class Mended:
    """`works`: the work went to its end. `tries`: how many it took, or were made in vain."""

    works: bool
    tries: int
    library: Library


@dataclass(frozen=True)
class _Failed:
    why: str
    fix: Fix | None = None


# The work again, on this library. What broke it now, if it did
type Again = Callable[[Library], Awaitable[Trouble | None]]


async def mend(held: HeldRun, repair_id: UUID, library: Library, trouble: Trouble, again: Again) -> Mended:
    """
    In the run given, which is clean. Raises the `ModelCallError` or `NoSandboxError` that kept it from trying.

    A fix that passed stays, also when the work then broke on something else: the next try starts from it.
    """
    seen: Seen | None = None
    failed: _Failed | None = None
    for number in range(1, TRIES + 1):
        async with held.record.transaction() as session:
            await note_try(session, repair_id, number)
        if number > 1 and seen is None:
            seen = await _look(held, trouble)
        fixed = await _try(held, library, trouble, _asked(trouble, library, seen, failed))
        if isinstance(fixed, _Failed):
            failed, library = fixed, await look_over(Bench.of(held))
            continue
        library = fixed
        if (broke := await again(library)) is None:
            return Mended(works=True, tries=number, library=library)
        # Another part may be odd now
        trouble, seen = broke, None
        failed = _Failed("Your last fix passed its checks and is in use, then the script broke again, as said above.")
    return Mended(works=False, tries=TRIES, library=library)


def _asked(trouble: Trouble, library: Library, seen: Seen | None, failed: _Failed | None) -> str:
    said = [told(trouble, library, seen)]
    if failed is not None:
        said += ["Your last try didn't work.", failed.why]
        if failed.fix is not None:
            said += ["You had given:", *(f"{each.path}:\n\n{each.text}" for each in failed.fix.files)]
    return "\n\n".join(said)


async def _try(held: HeldRun, library: Library, trouble: Trouble, asked: str) -> Library | _Failed:
    from jess.ai.failures import AnswerCutError, InvalidOutputError  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.sandbox.running import NoSandboxError  # noqa: PLC0415 - and so does the sandbox's

    try:
        fix = await _answer(held, library, trouble, asked)
    except AnswerCutError, InvalidOutputError:
        return _Failed(_NO_ANSWER)
    files = _bytes(fix)
    bench = Bench.of(held)
    try:
        result = await checked(bench, library, files, tidy=True)
        if not result.passed:
            return _Failed("\n\n".join(result.problems), fix)
        if (why := await _shows_nothing(bench, library, result, trouble)) is not None:
            return _Failed(why, fix)
        wanted = Wanted(files, f"mend {trouble.script}, which broke")
        kept, _ = await keep(bench, held.work(_COMMANDS), wanted, library, made=result, by=MendFiles)
    except NoSandboxError:
        raise
    except CommandError as error:
        return _Failed(str(error), fix)
    return kept


async def _shows_nothing(bench: Bench, library: Library, fixed: Checked, trouble: Trouble) -> str | None:
    """
    Why the new tests don't show what broke: on the script as it was, they must fail the same way.

    They are only run: its types may well refuse what the fix has it take from now on.
    """
    tests = {
        path: content for path, content in fixed.tree.items() if is_test(path) and library.in_use.get(path) != content
    }
    packages = await installed(bench, fixed.tree)
    before = await run_tests(bench, library.with_files(tests), tests, packages)
    if before.passed:
        return "Your new test passes on the script as it was: it must fail there, in the same way"
    name = trouble.crash.name
    if name is not None and not any(name in each for each in before.problems):
        return f"On the script as it was, your new test must fail with {name}. It gave:\n\n" + "\n".join(
            before.problems
        )
    return None


async def _answer(held: HeldRun, library: Library, trouble: Trouble, asked: str) -> Fix:
    from jess.agents.structured import structured  # noqa: PLC0415 - the agents use the commands

    def problem(fix: Fix) -> str | None:
        files = _bytes(fix)
        wrong = list(wrong_fix(trouble.script, files, library.in_use)) or misshapen(library.with_files(files))
        return "\n".join(wrong) or None

    model, instructions = await _model(held, Role.RESEARCH, "mend-script")
    return await structured(model, instructions, asked, Fix, problem)


async def _look(held: HeldRun, trouble: Trouble) -> Seen | None:
    """The reader (tech §1.3): a tainted run with no tool. None: it could tell nothing, or the data seems to give orders."""
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - as above
    from jess.outside.reader import Material, read_outside  # noqa: PLC0415

    def problem(seen: Seen) -> str | None:
        there = seen.part is None or 0 <= seen.part < len(trouble.parts)
        return None if there else "`part` is the number of one of the parts, or null"

    parts = [f"{number}. {each.at}: {each.holds}" for number, each in enumerate(trouble.parts)]
    beside = "\n".join([*trouble.crash.lines, "", "The parts:", *parts])
    material = Material(FoundIn(place="tool", name="scripts_run"), "The data", trouble.data)
    async with run_apart(held, tainted=True) as reader:
        try:
            model, instructions = await _model(reader, Role.CLASSIFIER, "what-broke")
            seen = await read_outside(reader, model, instructions, material, Seen, beside=beside, problem=problem)
        except (ModelCallError, CommandError) as error:
            await finish(reader, Outcome(result=RunResult.FAILED, output=str(error)))
            return None
        await finish(reader, Outcome(result=RunResult.DELIVER, output=f"What is odd: {seen.what.value}"))
    return seen


async def _model(held: HeldRun, role: Role, name: str) -> tuple[Model, str]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - as above
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    async with held.work().transaction() as session:
        user, assistant = await require_user(session), await assistant_name(session, data_root(session))
    purpose = Purpose(role, item_id=held.item_id, routine=held.routine, run_id=held.id)
    return await ModelCalls(held.record.database, held.client).model(user, purpose), prompt(name, assistant)


def _bytes(fix: Fix) -> dict[str, bytes]:
    return {each.path: each.text.replace("\0", "").encode() for each in fix.files}
