"""
The run that keeps the skills in order (tech §4.6), a few that look alike at a time.

A model says what is out of order, and code decides what becomes of it: in use once the recorded examples come out under
the new text, that of each of two made one (`skills.merging`), with what is different in plain words. A part left to a
script has that script written first, once it passed its checks. It writes to the change set of the scripts' run before it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from jess.commands.layer import Actor, Command, CommandError, execute
from jess.commands.library.changing import ChecksFailedError, KeepFiles, Wanted, keep, look_over
from jess.commands.library.drafts import Different, Example, Why, plain_text
from jess.commands.library.own_changes import InWords
from jess.commands.library.recorded import Library
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.skills.merging import MergeSkills, examples_to_pass
from jess.commands.skills.recorded import content_of, settle
from jess.commands.skills.relying import SkillNotReadyError, check
from jess.commands.skills.writing import WriteSkill
from jess.commands.upkeep.asking import NAME, REST, Asked, UpkeepLimitError, in_tries
from jess.commands.upkeep.looks import Looked, not_looked_at, note_looked_at
from jess.commands.upkeep.skills import look, told
from jess.db.skill_models import SkillRow
from jess.library.bench import Bench
from jess.library.described import misshapen
from jess.library.needing import Needs, all_needs
from jess.library.tree import script_path, test_of
from jess.skills.written import BadSkillError, Content, read_skill

_COMMANDS = frozenset({KeepFiles.command, MergeSkills.command, WriteSkill.command})
_Code = Annotated[str, StringConstraints(max_length=60_000), AfterValidator(plain_text)]


class NewScript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,59}$")]
    # The whole of the script, then of its tests
    code: _Code
    tests: _Code


class Mended(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The skill that changes, or that stays of two. Null: nothing is out of order
    name: str | None = None
    # The one that becomes part of it
    gone: str | None = None
    # Its whole SKILL.md from now on. Null: as it is
    text: Annotated[str, StringConstraints(max_length=60_000), AfterValidator(plain_text)] | None = None
    # What code can do of it, which the text then calls
    script: NewScript | None = None
    why: Why | None = None
    different: Different | None = None
    before: Example | None = None
    after: Example | None = None


@dataclass
class _Work:
    held: HeldRun
    bench: Bench
    # Of the group it is at
    rows: dict[str, SkillRow]
    library: Library
    # The one it changed or left of a merge, in the group it is at
    left_by_it: frozenset[str] = frozenset()
    merged: int = 0
    scripts: int = 0
    changed: int = 0

    def __str__(self) -> str:
        return f"Merged {self.merged} skills, wrote {self.scripts} scripts, and changed {self.changed} skills"


@agent_job(name="library.upkeep_skills_run")
async def keep_skills(held: HeldRun) -> Outcome:
    held.routine = NAME
    bench = Bench.of(held)
    try:
        work = _Work(held, bench, {}, await look_over(bench, to_run=False))
        for group in await _groups(held):
            await _one(work, group)
    except UpkeepLimitError as error:
        return Outcome(result=RunResult.PROGRESS, output=f"{error}. {REST}")
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=f"{error}. {REST}")
    done = work.merged or work.scripts or work.changed
    return Outcome(result=RunResult.PROGRESS if done else RunResult.SILENT, output=str(work))


async def _groups(held: HeldRun) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    async with held.record.transaction() as session:
        shelf = await look(session, await settle(session), datetime.now(UTC))
        changed = await not_looked_at(session, Looked.SKILL, shelf.digests)
    return [(each.members, each.settles) for each in shelf.groups(changed)]


async def _one(work: _Work, group: tuple[Sequence[str], Sequence[str]]) -> None:
    members, settles = group
    async with work.held.record.transaction() as session:
        shelf = await look(session, await settle(session), datetime.now(UTC))
        work.rows = {name: shelf.rows[name] for name in members if name in shelf.rows}
        said = await told(session, list(work.rows.values()))
    if not work.rows:
        return
    work.left_by_it = frozenset()

    async def act(answer: Mended) -> str | None:
        return None if answer.name is None else await _act(work, answer, answer.name)

    await in_tries(work.held, Asked("keep-skills", said, Mended, lambda answer: _problem(work, answer)), act)
    before = shelf.digests
    async with work.held.record.transaction() as session:
        await note_looked_at(session, Looked.SKILL, before, [*settles])
        after = (await look(session, await settle(session), datetime.now(UTC))).digests
        # What it wrote was read as it is. One that someone else changed meanwhile wasn't
        await note_looked_at(session, Looked.SKILL, after, work.left_by_it)


def _problem(work: _Work, answer: Mended) -> str | None:
    if answer.name is None:
        return None
    if answer.name not in work.rows or (answer.gone is not None and answer.gone not in work.rows):
        return f"There is no such skill here: {', '.join(work.rows)}"
    if answer.gone == answer.name or (answer.gone is None and answer.text is None):
        return "Say what changes: another skill in `gone`, or a new text"
    if None in (answer.why, answer.different, answer.before, answer.after):
        return "The user reads what changed: say it in `why`, `different`, `before` and `after`"
    return _wrong_text(work, answer, answer.name)


def _wrong_text(work: _Work, answer: Mended, name: str) -> str | None:
    try:
        header = read_skill(name, Content(_text(work, answer, name), work.rows[name].example))
    except BadSkillError as error:
        return str(error)
    if answer.script is None:
        return None
    if answer.script.name not in header.scripts:
        return f"The text names the script {answer.script.name} in `scripts`, and says when to run it"
    return _wrong_script(work, answer.script)


def _wrong_script(work: _Work, script: NewScript) -> str | None:
    path = script_path(script.name)
    if path in work.library.in_use or path in work.library.folder:
        return f"There is a script {script.name} already: use it, or give this one another name"
    tree = work.library.with_files(_files(script))
    if not (wrong := misshapen(tree)) and all_needs(path, tree) != Needs():
        wrong = ["This script declares nothing it needs: no package, tool, host or key"]
    return "\n".join(wrong) or None


def _files(script: NewScript) -> dict[str, bytes | None]:
    path = script_path(script.name)
    return {path: script.code.encode(), test_of(path): script.tests.encode()}


def _text(work: _Work, answer: Mended, name: str) -> str:
    return str(work.rows[name].text) if answer.text is None else answer.text


async def _act(work: _Work, answer: Mended, name: str) -> str | None:
    row, text = work.rows[name], _text(work, answer, name)
    gone = None if answer.gone is None else work.rows[answer.gone]
    needed = [Content(text, row.example)] if gone is None else examples_to_pass(row, gone, text)
    if (why := await _not_passing(work, name, needed)) is not None:
        return why
    if answer.script is not None:
        wanted = Wanted(_files(answer.script), f"do a part of the skill {name}", row.space_id)
        try:
            work.library, _ = await keep(work.bench, work.held.work(_COMMANDS), wanted, work.library)
        except ChecksFailedError as error:
            return "\n\n".join(error.problems)
        work.scripts += 1
    said = InWords.model_validate(
        {"source": "upkeep"} | answer.model_dump(include={"why", "different", "before", "after"})
    )
    if answer.gone is None:
        await _do(work, WriteSkill(name=name, text=text, recorded=row.example, why=said.why, said=said))
        work.changed += 1
        work.left_by_it = frozenset({name})
        return None
    await _do(work, MergeSkills(name=name, gone=answer.gone, text=text, why=said.why, said=said))
    work.merged += 1
    work.left_by_it = frozenset({name})
    return None


async def _not_passing(work: _Work, name: str, needed: Sequence[Content]) -> str | None:
    """Why the text can't be used. Nothing is said of one without an example, which no routine relies on."""
    for each in needed:
        if each.example is None:
            continue
        try:
            await check(work.held, name, each)
        except SkillNotReadyError as error:
            if isinstance(error.__cause__, CommandError):
                # Nobody knows whether it comes out: it is looked at again the next time
                raise error.__cause__ from error
            return f"With this text, this recorded example doesn't come out as it must:\n{each.example}"
    return None


async def _do(work: _Work, command: Command[Any]) -> None:
    """On the skills as the model read them: what changed meanwhile waits for the next time."""
    async with work.held.work(_COMMANDS).transaction() as session:
        now = (await settle(session)).rows
        for name, row in work.rows.items():
            if name not in now or content_of(now[name]) != content_of(row):
                raise SkillsChangedError
        await execute(session, command, actor=Actor.JESS)


class SkillsChangedError(CommandError):
    code = "skills_changed"

    def __init__(self) -> None:
        super().__init__("A skill changed while I was looking at it")
