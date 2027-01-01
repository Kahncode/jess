"""
The run that mends a skill that failed twice in a row (tech §4.6, D198): one typed call of a model, with no tool.

- **First,** it reads the skill, what you said of both runs in your own words, and how one failed, by a code of Jess's.
  What a run gave is there only when it had read nobody else's words. So the fix is in use at once, with its undo.
- **When that isn't enough,** and something was left out, a second run reads it too, checked and marked. Its fix is a
  draft, which waits for you.

Either way the skill's example must come out under the fix, or nothing changes. When the skill changed while the model
wrote, there is no fix: it was written on the old one. After three in a row that didn't help, a card asks (`not_mended`).
"""

import re
from typing import Annotated, Any

from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.layer import Actor, Command, CommandError, execute
from jess.commands.library.drafts import Different, DraftKind, Example, KeepDraft, Why
from jess.commands.library.own_changes import InWords
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.skills.not_mended import asks
from jess.commands.skills.recorded import content_of, settle
from jess.commands.skills.relying import SkillNotReadyError, check
from jess.commands.skills.tries import MOST, SaidNo, fixes_in_a_row, is_left_alone, last_undone, said_no_to
from jess.commands.skills.uses import WentWrong, failing, rows_named
from jess.commands.skills.writing import WriteSkill
from jess.db.chat_models import Message
from jess.db.library_models import LibraryDraft, LibraryDraftFile
from jess.db.run_models import ToolCall
from jess.db.skill_models import SkillRow, SkillUse
from jess.db.time_models import Run
from jess.settings import get_settings
from jess.skills.written import BadSkillError, Content, read_skill, text_path

_JOB = "skills.fix_run"
# In the run's state: the skill, and whether it reads what was left out the first time
_SKILL, _READS_ALL = "skill", "reads_all"
_GAVE_MAX = 6_000
_CODE = re.compile(r"[a-z][a-z0-9_]{0,59}")
_STOPPED = "it stopped before its end"


class Gave(BaseModel):
    """What a run gave. `untrusted`: it had read someone else's words."""

    text: str
    untrusted: bool


class Attempt(BaseModel):
    # What the user said is wrong. Null: the run failed
    user_said: str | None
    # How it failed: a code of ours
    failed: str | None
    # Null: left out, as it had read someone else's words
    gave: Gave | None


class ToFix(BaseModel):
    skill: str
    attempts: list[Attempt]
    # What was different in the fixes the user took back
    taken_back: list[str] = []

    @property
    def leaves_out(self) -> bool:
        return any(each.gave is None for each in self.attempts)


class Fixed(BaseModel):
    # The whole SKILL.md, mended. Null: nothing in the skill is why it failed, or what is shown isn't enough to tell
    text: Annotated[str, StringConstraints(min_length=1)] | None
    why: Why
    different: Different
    before: Example
    after: Example


async def after_failed_run(session: AsyncSession, run_id: object) -> None:
    """A run failed: each skill it followed that failed twice in a row is mended."""
    names = set((await session.execute(select(SkillUse.skill).where(SkillUse.run_id == run_id))).scalars())
    for row in (await rows_named(session, names)).values():
        await fix_if_failing(session, row)


async def fix_if_failing(session: AsyncSession, row: SkillRow) -> bool:
    """Whether a fix is on its way: it fails twice in a row, it may be written, and no fix or card waits for you."""
    if not _may_write(row) or not (wrong := await failing(session, row)) or await is_left_alone(session, row):
        return False
    undone = await last_undone(session, row.name)
    if undone is not None and any(each.run_id < undone for each in wrong):
        return False  # your no was to mending it for these
    waits = select(LibraryDraft.id).join(LibraryDraftFile, LibraryDraftFile.draft_id == LibraryDraft.id)
    waits = waits.where(LibraryDraftFile.path == text_path(row.name), LibraryDraft.of_fix)
    if (await session.execute(waits.limit(1))).first() is not None:
        return False
    under_way = select(Run.id).where(Run.status == "running", Run.state[_SKILL].as_string() == row.name)
    if (await session.execute(under_way.limit(1))).first() is None:
        await queue_run(session, fix, NewRun(RunKind.MODEL, "background", state={_SKILL: row.name}))
    return True


def _may_write(row: SkillRow) -> bool:
    """You didn't lock it, and no change of yours by hand waits in the folder, where a fix would write over it."""
    return not row.locked and row.problem is None


@agent_job(name=_JOB)
async def fix(held: HeldRun) -> Outcome:
    state = held.state or {}
    name, reads_all = str(state[_SKILL]), bool(state.get(_READS_ALL))
    async with held.record.transaction() as session:
        row = (await settle(session)).rows.get(name)
        wrong = await failing(session, row) if row is not None and row.text is not None else []
        if row is None or not _may_write(row) or not wrong or await is_left_alone(session, row):
            return _changed_meanwhile(name)
        tried = await fixes_in_a_row(session, row)
        no = await said_no_to(session, name)
        attempts = [await _attempt(session, each, reads_all=reads_all) for each in reversed(wrong)]
        told = ToFix(skill=str(row.text), attempts=attempts, taken_back=list(no.different))
        read = content_of(row)
    if tried.fixes >= MOST:
        async with held.work(frozenset({RaiseDecision.command})).transaction() as session:
            await execute(session, asks(row, tried), actor=Actor.JESS)
        return Outcome(result=RunResult.PROGRESS, output=f"{tried.fixes} fixes of {name} didn't help: asked the user")
    return await _mend(held, name, told, read, no)


async def _mend(held: HeldRun, name: str, told: ToFix, read: Content, no: SaidNo) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    try:
        fixed = await _ask(held, name, told, read.example, no)
        if fixed.text is None:
            return await _not_enough(held, name, told, f"Nothing in the skill {name} is why it failed: {fixed.why}")
        made = Content(fixed.text, read.example)
        if made.example is not None:
            await check(held, name, made)
    except SkillNotReadyError as error:
        if isinstance(error.__cause__, CommandError):
            # Nobody knows whether it comes out
            return Outcome(result=RunResult.FAILED, output=f"No fix for the skill {name}: {error}")
        return await _not_enough(held, name, told, f"The fix of {name} didn't pass its example, so nothing changed")
    except ModelCallError as error:
        return Outcome(result=RunResult.FAILED, output=f"No fix for the skill {name}: {error}")
    return await _keep(held, name, fixed, read, made)


async def _keep(held: HeldRun, name: str, fixed: Fixed, read: Content, made: Content) -> Outcome:
    """In use, or waiting when it was written from what someone else's words may have shaped."""
    waits = bool((held.state or {}).get(_READS_ALL))
    command = _command(name, fixed, made, waits=waits)
    async with held.work(frozenset({command.command})).transaction() as session:
        # Its whole text is the model's: on another version, it would take away what you wrote meanwhile
        now = await settle(session)
        if now.in_use(name) != read or not _may_write(now.rows[name]):
            return _changed_meanwhile(name)
        await execute(session, command, actor=Actor.JESS)
    done = f"A fix for the skill {name} waits for the user" if waits else f"Mended the skill {name}"
    return Outcome(result=RunResult.PROGRESS, output=done)


def _command(name: str, fixed: Fixed, made: Content, *, waits: bool) -> Command[Any]:
    said = fixed.model_dump(include={"why", "different", "before", "after"})
    if waits:
        return KeepDraft(kind=DraftKind.SKILL, files={text_path(name): made.text}, of_fix=True, **said)
    words = InWords(source="fix", **said)
    return WriteSkill(name=name, text=made.text, recorded=made.example, why=fixed.why, said=words)


async def _not_enough(held: HeldRun, name: str, told: ToFix, why: str) -> Outcome:
    """Once more with what was left out, if anything was."""
    if told.leaves_out:
        again = NewRun(RunKind.MODEL, "background", state={_SKILL: name, _READS_ALL: True}, tainted=True)
        async with held.record.transaction() as session:
            await queue_run(session, fix, again)
    return Outcome(result=RunResult.SILENT, output=why)


def _changed_meanwhile(name: str) -> Outcome:
    return Outcome(result=RunResult.SILENT, output=f"The skill {name} changed meanwhile")


async def _attempt(session: AsyncSession, wrong: WentWrong, *, reads_all: bool) -> Attempt:
    """A chat's run gave its reply; any other, its output."""
    run = (await session.execute(select(Run.output, Run.tainted, Run.result).where(Run.id == wrong.run_id))).one()
    failed = await _how_it_failed(session, wrong) if run.result == RunResult.FAILED else None
    if run.tainted and not reads_all:
        return Attempt(user_said=wrong.corrected, failed=failed, gave=None)
    query = select(Message.text).where(Message.run_id == wrong.run_id, Message.author != "you").order_by(Message.id)
    text = "\n\n".join((await session.execute(query)).scalars()) or run.output or ""
    gave = Gave(text=text[-_GAVE_MAX:], untrusted=run.tainted)
    return Attempt(user_said=wrong.corrected, failed=failed, gave=gave)


async def _how_it_failed(session: AsyncSession, wrong: WentWrong) -> str:
    """The code of what last refused or stopped it, never what it said."""
    query = select(ToolCall.refusal).where(ToolCall.run_id == wrong.run_id, ToolCall.refusal.is_not(None))
    last = (await session.execute(query.order_by(ToolCall.id.desc()).limit(1))).scalar_one_or_none()
    return last if last is not None and _CODE.fullmatch(last) else _STOPPED


async def _ask(held: HeldRun, name: str, told: ToFix, example: str | None, no: SaidNo) -> Fixed:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415

    def problem(said: Fixed) -> str | None:
        if said.text is None:
            must = not told.leaves_out and any(each.user_said for each in told.attempts)
            return "The user said what it gave is wrong: mend the skill" if must else None
        if said.text.strip() == told.skill.strip():
            return "The skill is as it was: change what led to this"
        made = Content(said.text, example)
        if no.has(made.digest, said.text):
            return "The user took back this very change: mend it in another way"
        try:
            read_skill(name, made)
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
