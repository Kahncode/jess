"""
What Jess learns from its work: one typed answer of the main model, with no tool, and one change at most (D164).

Code holds it to the review rules of tech §4.6: what it changes it was shown whole, a script passes its checks, and
nothing it writes gives a script a service to reach. After someone else's words, it is always a draft, whatever your
settings say: the run is tainted, and the commands that put a change in use refuse it then.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic_ai.models import Model

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.library.changing import KeepFiles, ReadFirstError, Wanted, checked, keep
from jess.commands.library.drafts import Different, DraftKind, Example, KeepDraft, Why
from jess.commands.library.own_changes import InWords
from jess.commands.library.recorded import Library
from jess.commands.looking_back.material import Said, Step, Used, Work, read_work
from jess.commands.models.roles import Role
from jess.commands.repairs.mending import FixedFile
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.skills.writing import WriteSkill
from jess.commands.workspaces.kept import is_tainted
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.library.described import misshapen
from jess.library.needing import BadNeedsError, all_needs
from jess.library.tree import is_test, script_path, test_of
from jess.settings import get_settings
from jess.skills.written import NAME, BadSkillError, Content, read_skill, text_path

PROMPT = "look-back"
_TO_USE, _TO_WAIT = frozenset({KeepFiles.command, WriteSkill.command}), frozenset({KeepDraft.command})


class Lesson(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Most of the time there is nothing
    change: Literal["nothing", "skill", "script"]
    # The skill's or the script's
    name: Annotated[str, StringConstraints(pattern=f"^{NAME}$")] | None = None
    # Of a skill: the whole SKILL.md
    text: Annotated[str, StringConstraints(max_length=20_000)] | None = None
    # Of a script: each file it changes, whole, its tests included
    files: Annotated[list[FixedFile], Field(max_length=4)] = []
    why: Why | None = None
    different: Different | None = None
    before: Example | None = None
    after: Example | None = None


def problem(said: Lesson, work: Work, library: Library) -> str | None:
    """Why it can't be kept, in words for the model."""
    if said.change == "nothing":
        return None
    if said.name is None or None in (said.why, said.different, said.before, said.after):
        return "A change needs its `name`, `why`, `different`, `before` and `after`"
    shown = {(each.kind, each.name) for each in work.used}
    there = any(each.startswith(f"{said.change} {said.name}:") for each in work.others)
    if there and (said.change, said.name) not in shown:
        return f"You weren't shown {said.name}, so you can't change it: change one you were, or answer nothing"
    return _wrong_skill(said) if said.change == "skill" else _wrong_script(said, library)


def _wrong_skill(said: Lesson) -> str | None:
    if not said.text:
        return "Give the whole SKILL.md in `text`"
    try:
        read_skill(said.name or "", Content(said.text.replace("\0", ""), None))
    except BadSkillError as error:
        return str(error)
    return None


def _wrong_script(said: Lesson, library: Library) -> str | None:
    files, path = _bytes(said), script_path(said.name or "")
    if not files or not files.keys() <= {path, test_of(path)}:
        return f"Give {path} and {test_of(path)} in `files`, each whole, and no other file"
    if not any(map(is_test, files)):
        return "A change to a script comes with a test that shows it"
    after = library.with_files(files)
    if wrong := misshapen(after):
        return "\n".join(wrong)
    try:
        had = all_needs(path, library.in_use).hosts if path in library.in_use else ()
        if more := set(all_needs(path, after).hosts) - set(had):
            return f"No lesson has a script reach a service: {', '.join(sorted(more))}"
    except BadNeedsError as error:
        return str(error)
    return None


def _bytes(said: Lesson) -> dict[str, bytes]:
    return {each.path: each.text.replace("\0", "").encode() for each in said.files}


@agent_job(name="runs.look_back")
async def look_back(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.sandbox.running import NoSandboxError  # noqa: PLC0415 - and so does the sandbox's

    async with held.record.transaction() as session:
        work, library, skills = await read_work(session, [UUID(each) for each in (held.state or {})["runs"]])
    try:
        said = await _ask(held, work, library)
        if said.change == "nothing":
            return Outcome(result=RunResult.SILENT, output="Nothing to learn")
        return await _keep(held, said, library, skills)
    except (ModelCallError, NoSandboxError, CommandError) as error:
        return Outcome(result=RunResult.FAILED, output=f"Nothing was kept: {error}")


async def _keep(held: HeldRun, said: Lesson, library: Library, skills: dict[str, Content]) -> Outcome:
    name = said.name or ""
    async with held.record.transaction() as session:
        waits = await is_tainted(session, held)
    if said.change == "skill":
        files: dict[str, str | None] = {text_path(name): (said.text or "").replace("\0", "")}
        if not waits:
            await _write_skill(held, name, said, skills.get(name, Content()))
    else:
        bench = Bench.of(held)
        result = await checked(bench, library, _bytes(said), tidy=True)
        if not result.passed:
            return Outcome(result=RunResult.SILENT, output=f"What it wrote of {name} didn't pass its checks")
        files = {path: result.tree[path].decode() for path in _bytes(said)}
        if not waits:
            wanted = Wanted(_bytes(said), str(said.why), said=_in_words(said))
            await keep(bench, held.work(_TO_USE), wanted, library, made=result)
    if waits:
        await _to_wait(held, said, files)
        return Outcome(result=RunResult.PROGRESS, output=f"A change to {name} waits for the user")
    return Outcome(result=RunResult.PROGRESS, output=f"Learned something for {name}")


async def _write_skill(held: HeldRun, name: str, said: Lesson, was: Content) -> None:
    from jess.commands.skills.recorded import settle  # noqa: PLC0415 - it uses the runs

    async with held.work(_TO_USE).transaction() as session:
        now = (await settle(session)).in_use(name)
        if now != was:
            # Its whole text is the model's: it would take away what you wrote meanwhile
            raise ReadFirstError([text_path(name)])
        text, why = (said.text or "").replace("\0", ""), str(said.why)
        write = WriteSkill(name=name, text=text, recorded=now.example, why=why, said=_in_words(said))
        await execute(session, write, actor=Actor.JESS)


def _in_words(said: Lesson) -> InWords:
    return InWords.model_validate(
        {"source": "look_back"} | said.model_dump(include={"why", "different", "before", "after"})
    )


async def _to_wait(held: HeldRun, said: Lesson, files: dict[str, str | None]) -> None:
    draft = KeepDraft(
        kind=DraftKind.SKILL if said.change == "skill" else DraftKind.SCRIPT,
        files=files,
        why=str(said.why),
        different=str(said.different),
        before=str(said.before),
        after=str(said.after),
    )
    async with held.work(_TO_WAIT).transaction() as session:
        await execute(session, draft, actor=Actor.JESS)


async def learned(model: Model, assistant: str, shown: Work, library: Library) -> Lesson:
    """`shown`: as a model may read it."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    def wrong(said: Lesson) -> str | None:
        return problem(said, shown, library)

    return await structured(model, prompt(PROMPT, assistant), shown.model_dump_json(), Lesson, wrong)


async def _ask(held: HeldRun, work: Work, library: Library) -> Lesson:
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - as above
    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.outside.sources import Whose, declare  # noqa: PLC0415

    for each in (Work, Used):
        declare(each, Whose.YOURS)
    for each in (Said, Step):
        declare(each, Whose.ROW)
    async with held.record.transaction() as session:
        user, name = await require_user(session), await assistant_name(session, get_settings().data.root)
    shown = await Gate(held).answer(work, ())
    model = await ModelCalls(held.record.database, held.client).model(user, Purpose(Role.CHAT, run_id=held.id))
    return await learned(model, name, Work.model_validate(shown.content), library)
