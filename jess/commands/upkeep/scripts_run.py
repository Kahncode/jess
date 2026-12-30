"""
The run that keeps the scripts in order (tech §4.6), a group of modules at a time, then starts the one for the skills.

Newer packages first, then what fails its checks, then what code found out of order, then what nothing uses. A model
writes the files whole, and code decides what becomes of them: used once they passed their checks when every script
does what it did (`same`), a draft otherwise. All it does is one change set, so one Undo brings all of it back.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.layer import Actor, CommandError, execute, record_failure
from jess.commands.library.changing import (
    ChecksFailedError,
    KeepFiles,
    Wanted,
    checked,
    checked_whole,
    differences,
    keep,
    look_over,
)
from jess.commands.library.drafts import Different, DraftKind, Example, KeepDraft, Why, plain_text
from jess.commands.library.locking import kept_as_they_are
from jess.commands.library.published import VulnerableError
from jess.commands.library.recorded import Library
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish_in
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.upkeep.asking import NAME, REST, Asked, UpkeepLimitError, in_tries
from jess.commands.upkeep.looks import Looked, not_looked_at, note_looked_at
from jess.commands.upkeep.newer import newer_packages, versions
from jess.commands.upkeep.same import not_the_same, types_of
from jess.commands.upkeep.scripts import Shelf, look, named_in, unused
from jess.commands.upkeep.skills_run import keep_skills
from jess.library.bench import Bench
from jess.library.checks import Checked
from jess.library.described import description_of, misshapen
from jess.library.tree import LOCK, SHARED, digest_of, is_module, is_script, module_of, script_name

_COMMANDS = frozenset({KeepFiles.command, KeepDraft.command})
# Offered to go, in one week
_MOST_UNUSED = 5


class FileWritten(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    # The whole of it. Null: it goes
    text: Annotated[str, StringConstraints(max_length=60_000), AfterValidator(plain_text)] | None


class Tidied(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Empty: it is better as it is
    files: Annotated[list[FileWritten], Field(max_length=20)] = []
    why: Why
    different: Different | None = None
    before: Example | None = None
    after: Example | None = None


@dataclass
class _Work:
    held: HeldRun
    bench: Bench
    library: Library
    shelf: Shelf
    changed: int = 0
    drafts: int = 0
    # What it couldn't do, in words
    left: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        said = f"Changed the scripts {self.changed} times, and kept {self.drafts} changes for you"
        return ". ".join([said, *self.left])


@agent_job(name="library.upkeep_scripts_run")
async def keep_scripts(held: HeldRun) -> None:
    # What it costs is the routine's, as is its limit
    held.routine = NAME
    try:
        outcome = await _in_order(held)
    except UpkeepLimitError as error:
        outcome = Outcome(result=RunResult.PROGRESS, output=f"{error}. {REST}")
    except CommandError as error:
        outcome = Outcome(result=RunResult.FAILED, output=f"{error}. {REST}")
    skills = NewRun(RunKind.MODEL, "background", change_set_id=held.fence.change_set_id)
    async with held.record.transaction() as session:
        await finish_in(session, held, outcome)
        await queue_run(session, keep_skills, skills)


async def _in_order(held: HeldRun) -> Outcome:
    bench = Bench.of(held)
    work = _Work(held, bench, *await _now(held, bench))
    await _packages(work)
    if await _failing(work):
        await _groups(work)
        await _unused(work)
    done = RunResult.PROGRESS if work.changed or work.drafts else RunResult.SILENT
    return Outcome(result=RunResult.FAILED if work.left else done, output=str(work))


async def _now(held: HeldRun, bench: Bench) -> tuple[Library, Shelf]:
    library = await look_over(bench, to_run=False)
    async with held.record.transaction() as session:
        return library, look(library, await kept_as_they_are(session))


async def _look_again(work: _Work) -> None:
    work.library, work.shelf = await _now(work.held, work.bench)


async def _packages(work: _Work) -> None:
    try:
        lock = await newer_packages(work.bench, work.library)
    except VulnerableError as error:
        work.left.append(str(error))
        async with work.held.record.transaction() as session:
            said = "A package of your scripts isn't safe, and no newer one can take its place"
            await record_failure(session, actor=Actor.JESS, summary=said, failure=str(error))
        return
    if lock is None:
        return
    beside: dict[str, bytes | None] = {LOCK: lock}
    try:
        await _keep(work, Wanted(beside, "use the newest packages"))
    except ChecksFailedError as error:
        # Tried once for each set of versions
        digest = {LOCK: digest_of({LOCK: versions({**work.library.in_use, LOCK: lock}).encode()})}
        if await _is_new(work, digest):
            reason = "with the newest packages, these fail their checks"
            await _mend(work, error.problems, reason, beside)
            await _note(work, digest)


async def _failing(work: _Work) -> bool:
    """Whether everything passes in the end: until then, nothing else can be changed."""
    whole = await checked_whole(work.bench, work.library)
    if whole.passed:
        return True
    names = named_in(whole.problems, work.library.in_use)
    # As failing: they passed as they are when they were last looked at
    digest = {path: digest_of(work.shelf.files(path) | {"failing": b""}) for path in names if path in work.shelf.free}
    if await _is_new(work, digest):
        mended = await _mend(work, whole.problems, "they fail their checks", {})
        await _note(work, digest)
        if mended:
            return True
    work.left.append("The scripts don't pass their checks any more")
    return False


async def _mend(work: _Work, problems: Sequence[str], reason: str, beside: Mapping[str, bytes | None]) -> bool:
    """Whether what is in use passes from now on."""
    paths = [path for path in named_in(problems, work.library.in_use) if path in work.shelf.free]
    before = work.changed
    if paths:
        await _ask(work, paths, [f"{reason}:\n" + "\n\n".join(problems)], beside)
    return work.changed > before


async def _groups(work: _Work) -> None:
    async with work.held.record.transaction() as session:
        changed = await not_looked_at(session, Looked.SCRIPT, work.shelf.digests)
    groups, looked = work.shelf.groups(changed), work.shelf.digests
    in_one = {path for group in groups for path in group.settles}
    await _note(work, {path: looked[path] for path in changed - in_one})
    for group in groups:
        # One before may have changed them
        paths = [path for path in group.members if path in work.shelf.free]
        reasons = list(dict.fromkeys(each for path in paths for each in work.shelf.reasons[path]))
        if not reasons:
            continue
        before = work.shelf.digests
        await _ask(work, paths, reasons, {})
        after = work.shelf.digests
        # As they were too: what an Undo brings back isn't changed again
        await _note(work, {path: before[path] for path in group.settles if path in before})
        await _note(work, {path: after[path] for path in after if path not in before or after[path] != before[path]})


async def _ask(work: _Work, paths: list[str], reasons: list[str], beside: Mapping[str, bytes | None]) -> None:
    async def act(answer: Tidied) -> str | None:
        return await _act(work, answer, beside) if answer.files else None

    def problem(answer: Tidied) -> str | None:
        return _problem(work, paths, answer)

    told = work.shelf.told(paths, reasons)
    if not await in_tries(work.held, Asked("keep-scripts", told, Tidied, problem), act):
        work.left.append(f"Nothing I wrote for {', '.join(paths)} passed")


def _problem(work: _Work, paths: Sequence[str], answer: Tidied) -> str | None:
    """Only what it was shown may change, and a new shared module may come."""
    tree, wrong = work.library.in_use, list[str]()
    for each in answer.files:
        module = module_of(each.path)
        if not is_module(each.path) or (module not in paths and (module in tree or not module.startswith(SHARED))):
            wrong.append(f"{each.path} isn't yours to change: only the modules above, or a new one in {SHARED}")
        elif is_script(module) and each.text is None:
            wrong.append(f"{each.path} stays: a script is never removed here")
    made = work.library.with_files(_files(answer))
    return "\n".join(wrong or misshapen(made)) or None


def _files(answer: Tidied) -> dict[str, bytes | None]:
    return {each.path: None if each.text is None else each.text.encode() for each in answer.files}


async def _act(work: _Work, answer: Tidied, beside: Mapping[str, bytes | None]) -> str | None:
    files = _files(answer) | dict(beside)
    result = await checked(work.bench, work.library, files, tidy=True)
    if not result.passed:
        return "\n\n".join(result.problems)
    async with work.held.record.transaction() as session:
        was = await types_of(session)
    if not (more := not_the_same(work.library.in_use, was, result)):
        await _keep(work, Wanted(files, answer.why), result)
        return None
    changed = "; ".join(more)
    if beside:
        return f"This has to keep what every script does, and its tests as they are, but {changed}"
    if answer.different is None or answer.before is None or answer.after is None:
        return (
            f"This changes more than how it is written: {changed}. Keep all of that as it was. If it can't be, say in"
            " `different`, `before` and `after` what the user would see"
        )
    made = {path: content for path, content in differences(work.library, result.tree).items() if is_module(path)}
    texts = {path: None if content is None else content.decode() for path, content in made.items()}
    said = {"why": answer.why, "different": answer.different, "before": answer.before, "after": answer.after}
    await _draft(work, KeepDraft.model_validate({"kind": DraftKind.SCRIPT, "files": texts, **said}))
    return None


async def _keep(work: _Work, wanted: Wanted, made: Checked | None = None) -> None:
    _, changed = await keep(work.bench, work.held.work(_COMMANDS), wanted, work.library, made=made)
    work.changed += changed
    await _look_again(work)


async def _draft(work: _Work, draft: KeepDraft) -> None:
    async with work.held.work(_COMMANDS).transaction() as session:
        await execute(session, draft, actor=Actor.JESS)
    work.drafts += 1


async def _unused(work: _Work) -> None:
    """Offered to go, once each. No model has to say so."""
    async with work.held.record.transaction() as session:
        paths = await unused(session, work.shelf, datetime.now(UTC))
    files = {path: work.shelf.files(path) for path in paths}
    digests = {path: digest_of(each | {"unused": b""}) for path, each in files.items()}
    async with work.held.record.transaction() as session:
        new = sorted(await not_looked_at(session, Looked.SCRIPT, digests))[:_MOST_UNUSED]
    for path in new:
        does = description_of(work.shelf.tree[path])
        name = f"script {script_name(path)}" if is_script(path) else f"shared module {path.removeprefix(SHARED)}"
        draft = KeepDraft(
            kind=DraftKind.SCRIPT,
            files=dict.fromkeys(files[path]),
            why="Nothing used it for 90 days",
            different=f"I'd no longer have the {name}",
            before=does,
            after="Nothing",
        )
        await _draft(work, draft)
        await _note(work, {path: digests[path]})


async def _is_new(work: _Work, digests: Mapping[str, str]) -> bool:
    async with work.held.record.transaction() as session:
        return bool(await not_looked_at(session, Looked.SCRIPT, digests))


async def _note(work: _Work, digests: Mapping[str, str]) -> None:
    async with work.held.record.transaction() as session:
        await note_looked_at(session, Looked.SCRIPT, digests)
