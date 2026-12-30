"""
The run that drafts a fix for a skill that failed twice in a row (tech §4.6): one typed call of a model, with no tool.

It reads the skill, and what became of the two runs that followed it: what they gave, and what you said of it. What a
run gave after reading someone else's words is checked and marked, and so is the draft it leads to. Nothing in use
changes: the draft waits for you. When the skill changed while the model wrote, there is none: it was written on the old one.
"""

from typing import Annotated

from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import Actor, execute
from jess.commands.library.drafts import Different, DraftKind, Example, KeepDraft, Why
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.skills.recorded import content_of, settle
from jess.commands.skills.uses import WentWrong, failing, rows_named
from jess.db.chat_models import Message
from jess.db.library_models import LibraryDraft, LibraryDraftFile
from jess.db.skill_models import SkillRow, SkillUse
from jess.db.time_models import Run
from jess.settings import get_settings
from jess.skills.written import BadSkillError, Content, read_skill, text_path

_JOB = "skills.fix_run"
_SKILL = "skill"
_GAVE_MAX = 6_000


class Gave(BaseModel):
    """What a run gave. `untrusted`: it had read someone else's words."""

    text: str
    untrusted: bool


class Attempt(BaseModel):
    # What the user said is wrong. Null: the run failed
    user_said: str | None
    gave: Gave


class ToFix(BaseModel):
    skill: str
    attempts: list[Attempt]


class Fixed(BaseModel):
    # The whole SKILL.md, mended. Null: nothing in the skill is why it failed
    text: Annotated[str, StringConstraints(min_length=1)] | None
    why: Why
    different: Different
    before: Example
    after: Example


async def after_failed_run(session: AsyncSession, run_id: object) -> None:
    """A run failed: a fix is drafted for each skill it followed that failed twice in a row."""
    names = set((await session.execute(select(SkillUse.skill).where(SkillUse.run_id == run_id))).scalars())
    for row in (await rows_named(session, names)).values():
        await fix_if_failing(session, row)


async def fix_if_failing(session: AsyncSession, row: SkillRow) -> bool:
    """Whether it fails twice in a row. Its fix is queued, unless one is on its way or waits for you, or you locked it."""
    if not (wrong := await failing(session, row)):
        return False
    if row.locked:
        return True  # only you mend it
    waits = select(LibraryDraft.id).join(LibraryDraftFile, LibraryDraftFile.draft_id == LibraryDraft.id)
    waits = waits.where(LibraryDraftFile.path == text_path(row.name), LibraryDraft.release.is_(None))
    under_way = select(Run.id).where(Run.status == "running", Run.state[_SKILL].as_string() == row.name)
    for each in (waits, under_way):
        if (await session.execute(each.limit(1))).first() is not None:
            return True
    query = select(Run.id).where(Run.id.in_([each.run_id for each in wrong]), Run.tainted)
    tainted = (await session.execute(query.limit(1))).first() is not None
    new = NewRun(RunKind.MODEL, "background", state={_SKILL: row.name}, tainted=tainted)
    await queue_run(session, fix, new)
    return True


@agent_job(name=_JOB)
async def fix(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    name = str((held.state or {})[_SKILL])
    async with held.record.transaction() as session:
        row = (await settle(session)).rows.get(name)
        wrong = await failing(session, row) if row is not None and row.text is not None else []
        if row is None or row.locked or not wrong:
            return _changed_meanwhile(name)
        told = ToFix(skill=str(row.text), attempts=[await _attempt(session, each) for each in reversed(wrong)])
        read = content_of(row)
    try:
        fixed = await _ask(held, name, told, read.example)
    except ModelCallError as error:
        return Outcome(result=RunResult.FAILED, output=f"No fix for the skill {name}: {error}")
    if fixed.text is None:
        return Outcome(result=RunResult.SILENT, output=f"Nothing in the skill {name} is why it failed: {fixed.why}")
    said = fixed.model_dump(include={"why", "different", "before", "after"})
    draft = KeepDraft(kind=DraftKind.SKILL, files={text_path(name): fixed.text}, **said)
    async with held.work(frozenset({KeepDraft.command})).transaction() as session:
        # Its whole text is the model's: on another version, it would take away what you wrote meanwhile
        now = await settle(session)
        if now.in_use(name) != read or now.rows[name].locked:
            return _changed_meanwhile(name)
        await execute(session, draft, actor=Actor.JESS)
    return Outcome(result=RunResult.PROGRESS, output=f"Drafted a fix for the skill {name}")


def _changed_meanwhile(name: str) -> Outcome:
    return Outcome(result=RunResult.SILENT, output=f"The skill {name} changed meanwhile")


async def _attempt(session: AsyncSession, wrong: WentWrong) -> Attempt:
    """A chat's run gave its reply; any other, its output."""
    run = (await session.execute(select(Run.output, Run.tainted).where(Run.id == wrong.run_id))).one()
    query = select(Message.text).where(Message.run_id == wrong.run_id, Message.author != "you").order_by(Message.id)
    text = "\n\n".join((await session.execute(query)).scalars()) or run.output or ""
    return Attempt(user_said=wrong.corrected, gave=Gave(text=text[-_GAVE_MAX:], untrusted=run.tainted))


async def _ask(held: HeldRun, name: str, told: ToFix, example: str | None) -> Fixed:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415

    def problem(said: Fixed) -> str | None:
        if said.text is None:
            corrected = any(each.user_said for each in told.attempts)
            return "The user said what it gave is wrong: mend the skill" if corrected else None
        if said.text.strip() == told.skill.strip():
            return "The skill is as it was: change what led to this"
        try:
            read_skill(name, Content(said.text, example))
        except BadSkillError as error:
            return str(error)
        return None

    async with held.record.transaction() as session:
        instructions = prompt("fix-skill", await assistant_name(session, get_settings().data.root))
    shown = await Gate(held).answer(told, ())
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.CHAT, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    text = ToFix.model_validate(shown.content).model_dump_json(
        exclude={"attempts": {"__all__": {"gave": {"untrusted"}}}}
    )
    return await structured(model, instructions, text, Fixed, problem)
