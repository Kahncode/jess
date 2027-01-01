"""
The run that keeps the scripts in order (tech §4.6), a group of modules at a time, then starts the one for the skills.

Newer packages first, then what fails its checks, then what code found out of order, then what nothing uses. A model
writes the files whole, and they are used once they passed their checks. When a script no longer does all it did (`same`),
that takes a new test, and Activity says in plain words what is different. One change set, so one Undo brings it all back.
"""

from datetime import UTC, datetime

from jess.commands.layer import Actor, CommandError, record_failure
from jess.commands.library.changing import ChecksFailedError, Wanted, checked
from jess.commands.library.installing import vet
from jess.commands.library.own_changes import InWords
from jess.commands.library.published import VulnerableError
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish_in
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.upkeep.asking import NAME, REST, UpkeepLimitError
from jess.commands.upkeep.mending import all_pass, mend
from jess.commands.upkeep.newer import newer_packages, versions
from jess.commands.upkeep.scripts import unused
from jess.commands.upkeep.skills_run import keep_skills
from jess.commands.upkeep.working import (
    Tidied,
    Work,
    ask,
    files_of,
    look_now,
    new_among,
    note,
    use,
    use_what_passed,
)
from jess.library.bench import Bench
from jess.library.described import description_of
from jess.library.naming import title_of
from jess.library.plain import has_code
from jess.library.tree import LOCK, digest_of, is_script

# That go, in one week
_MOST_UNUSED = 5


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
    work = Work(held, bench, *await look_now(held, bench))
    await _packages(work)
    if await all_pass(work):
        await _groups(work)
        await _unused(work)
    done = RunResult.PROGRESS if work.changed else RunResult.SILENT
    return Outcome(result=RunResult.FAILED if work.left else done, output=str(work))


async def _packages(work: Work) -> None:
    try:
        lock = await newer_packages(work.bench, work.library)
        if lock is not None and not await _took_newest(work, lock):
            await vet(work.bench, work.library.in_use)
    except VulnerableError as error:
        work.left.append(str(error))
        async with work.held.record.transaction() as session:
            said = "A package of your scripts isn't safe, and no newer one took its place"
            await record_failure(session, actor=Actor.JESS, summary=said, failure=str(error))


async def _took_newest(work: Work, lock: bytes) -> bool:
    """Each set of versions is tried once, so one that an Undo took back isn't used again."""
    digest = {LOCK: digest_of({LOCK: versions({**work.library.in_use, LOCK: lock}).encode()})}
    if not await new_among(work, digest):
        return False
    beside: dict[str, bytes | None] = {LOCK: lock}
    try:
        await use(work, Wanted(beside, "use the newest packages"))
        took = True
    except ChecksFailedError as error:
        reason = "with the newest packages, these fail their checks"
        try:
            took = await mend(work, error.problems, reason, beside)
        except CommandError:
            # Stopped before the end, as by the limit: tried again the next time, and those in use stay until then
            await vet(work.bench, work.library.in_use)
            raise
    await note(work, digest)
    return took


async def _groups(work: Work) -> None:
    async def act(answer: Tidied) -> str | None:
        if not answer.files:
            return None
        result = await checked(work.bench, work.library, files_of(answer), tidy=True)
        if not result.passed:
            return "\n\n".join(result.problems)
        return await use_what_passed(work, answer, files_of(answer), result)

    changed = await new_among(work, work.shelf.digests)
    groups, looked = work.shelf.groups(changed), work.shelf.digests
    in_one = {path for group in groups for path in group.settles}
    await note(work, {path: looked[path] for path in changed - in_one})
    for group in groups:
        # One before may have changed them
        paths = [path for path in group.members if path in work.shelf.free]
        reasons = list(dict.fromkeys(each for path in paths for each in work.shelf.reasons[path]))
        if not reasons:
            continue
        before = work.shelf.digests
        await ask(work, paths, reasons, act)
        after = work.shelf.digests
        # As they were too: what an Undo brings back isn't changed again
        await note(work, {path: before[path] for path in group.settles if path in before})
        await note(work, {path: after[path] for path in after if path not in before or after[path] != before[path]})


async def _unused(work: Work) -> None:
    """They go, once each: one you brought back stays. No model has to say so."""
    async with work.held.record.transaction() as session:
        paths = await unused(session, work.shelf, datetime.now(UTC))
    files = {path: work.shelf.files(path) for path in paths}
    digests = {path: digest_of(each | {"unused": b""}) for path, each in files.items()}
    for path in sorted(await new_among(work, digests))[:_MOST_UNUSED]:
        does = description_of(work.shelf.tree[path])
        title = title_of(path.rpartition("/")[2].removesuffix(".py"))
        name = f"script “{title}”" if is_script(path) else f"part “{title}” that scripts share"
        said = InWords(
            source="upkeep",
            why="Nothing used it for 90 days",
            different=f"I no longer have the {name}",
            before="It was there" if not does or has_code(does) else does,
            after="Nothing",
        )
        await note(work, {path: digests[path]})
        try:
            await use(work, Wanted(dict.fromkeys(files[path]), f"remove the {name}, unused for 90 days", said=said))
        except ChecksFailedError as error:
            work.left.append(f"The {name} can't go: {'; '.join(error.problems)[:200]}")
