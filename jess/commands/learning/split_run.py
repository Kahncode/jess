"""
The run that splits a task (tech §1.3, §4.1 Structured): one typed answer of a model, with no tools, which code adds.

Started from the task's page, or by code for something you added that clearly needs several sessions.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.core import core_facts
from jess.commands.costs.ledger import Purpose
from jess.commands.injection.origins import outside_items, title_is_outside
from jess.commands.items.at_work import leave_to_agents
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.items.projects import nearest_project
from jess.commands.layer import Actor, CommandError, NotFoundError, execute
from jess.commands.learning.lengths import UsualLengths, usual_lengths
from jess.commands.learning.splitting import SplitItem, Step, in_order, to_split
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.settings import read_settings
from jess.db.models import ChangeSet, Item
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.jobs import defer, job
from jess.settings import get_settings

_FEWEST = 2
_BY_ITSELF = {"asked": False}


class _Split(BaseModel):
    """No steps: it is one piece of work."""

    model_config = ConfigDict(extra="forbid")
    steps: Annotated[list[Step], Field(max_length=20)]


@dataclass(frozen=True)
class _Asked:
    user: UUID
    item: Item
    project_id: UUID | None
    usual: UsualLengths
    # Its words, and those beside it, may be someone else's
    outside: bool
    under: dict[UUID, str]
    language: str | None
    assistant: str
    # How to work with you, for its prompt
    working: str


async def start_split(session: AsyncSession, item_id: UUID, *, asked: bool = True) -> UUID:
    """Queue the run that splits it. Refused when it can't be split."""
    item = await to_split(session, item_id)
    await leave_to_agents(session, [item.id])
    new = NewRun(
        RunKind.MODEL, "background", item_id=item.id, tainted=item.tainted, state=None if asked else _BY_ITSELF
    )
    return await queue_run(session, split, new)


async def queue_split(session: AsyncSession, item_id: UUID) -> None:
    """In the command that adds something of yours that needs several sessions: it is split once that is there."""
    await defer(session, split_by_itself, item_id=str(item_id))


async def _has_steps(session: AsyncSession, item_id: UUID) -> bool:
    return bool((await session.execute(select(exists().where(Item.parent_id == item_id)))).scalar_one())


@job(name="items.split")
async def split_by_itself(session: AsyncSession, item_id: str) -> None:
    """Nothing for one you undid, finished or gave steps meanwhile."""
    try:
        if not await _has_steps(session, UUID(item_id)):
            await start_split(session, UUID(item_id), asked=False)
    except CommandError:
        return


@agent_job(name="items.split_run")
async def split(held: HeldRun) -> Outcome:
    asked_for = held.state is None
    try:
        async with held.record.transaction() as session:
            asked = await _ask(session, held)
        steps = await _steps(held, asked, asked_for=asked_for)
        if not steps:
            return Outcome(result=RunResult.SILENT, output="It is one piece of work")
        async with held.work(frozenset({SplitItem.command})).transaction() as session:
            if not asked_for and await _has_steps(session, asked.item.id):
                return Outcome(result=RunResult.SILENT, output="It has tasks already")
            command = SplitItem(item_id=asked.item.id, steps=steps, tainted=asked.outside)
            done = await execute(session, command, actor=Actor.JESS)
        return Outcome(result=RunResult.DELIVER, output=done.summary or "")
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))


class NotReadError(CommandError):
    code = "not_read"

    def __init__(self) -> None:
        super().__init__(
            "This task's words came from outside, and I couldn't check them, or they seem to give me orders"
        )


async def _ask(session: AsyncSession, held: HeldRun) -> _Asked:
    from jess.tools.loaded import CORE_LOADED, Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    assert held.item_id is not None  # noqa: S101 - it is started for one
    item, usual = await to_split(session, held.item_id), await usual_lengths(session)
    # Someone else's words would come beside yours: those stay out
    under = select(Item.id, Item.title).where(Item.parent_id == item.id, Item.status.in_(OPEN_STATUSES))
    outside = bool(await outside_items(session, (), {item.id}))
    if not outside:
        under = under.where(~title_is_outside())
    there = {row.id: row.title for row in (await session.execute(under.order_by(Item.id))).all()}
    core, loaded = await core_facts(session), Loaded(items={item.id, *there}, whole={item.id}, untrusted=outside)
    loaded.pages |= CORE_LOADED if core else {}
    await record_sources(session, held.id, loaded)
    language, project_id = (await read_settings(session)).locale, await nearest_project(session, item.id)
    name = await assistant_name(session, get_settings().data.root)
    told = (await how_to_work(session, item.space_id), core)
    working = "\n\n".join(each for each in told if each)
    return _Asked(await require_user(session), item, project_id, usual, outside, there, language, name, working)


async def _told(held: HeldRun, asked: _Asked) -> str:
    """What the model reads, someone else's words checked and marked. Refused when those of the task are held back."""
    from jess.commands.injection.checked import Verdict  # noqa: PLC0415 - as below
    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.outside.walking import found_in  # noqa: PLC0415

    item, title, body, under = asked.item, asked.item.title, asked.item.body, asked.under
    if asked.outside:
        gate, thing = Gate(held), found_in(item.id, item.title)
        verdict = (await gate.verdicts({thing: [each for each in (title, body) if each.strip()]}))[thing]
        if verdict is not Verdict.CLEAR:
            raise NotReadError
        title, body = gate.say(title, verdict), gate.say(body, verdict) if body.strip() else ""
        under = await gate.titles(under)
    told = [
        f"The task: {title}",
        f"Its notes:\n{body}" if body else "",
        f"Due on {item.due.isoformat()}." if item.due else "",
        "Already under it:\n" + "\n".join(f"- {each}" for each in under.values()) if under else "",
        _lengths_told(asked.usual, asked.project_id),
        f"The user's language: {asked.language}." if asked.language else "",
    ]
    return "\n\n".join(each for each in told if each)


def _lengths_told(usual: UsualLengths, project_id: UUID | None) -> str:
    here = [f"- {mode}: {minutes} min" for (mode, project), minutes in usual.by_kind.items() if project == project_id]
    return "What each kind of work usually takes them here:\n" + "\n".join(here) if here else ""


async def _steps(held: HeldRun, asked: _Asked, *, asked_for: bool) -> tuple[Step, ...]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    def wrong(answer: _Split) -> str | None:
        if len(answer.steps) < _FEWEST and (asked_for or answer.steps):
            return "Give at least two steps"
        return in_order(tuple(answer.steps))

    item = asked.item
    purpose = Purpose(
        Role.PLANNING, space_id=item.space_id, project_id=asked.project_id, item_id=item.id, run_id=held.id
    )
    model = await ModelCalls(held.record.database, held.client).model(asked.user, purpose)
    parts = ("split",) if asked_for else ("split", "split-maybe")
    instructions = "\n\n".join([*(prompt(each, asked.assistant) for each in parts), *filter(None, [asked.working])])
    answer = await structured(model, instructions, await _told(held, asked), _Split, wrong)
    # What such work took before says more than the model does
    return tuple(
        step.model_copy(update={"estimate_min": asked.usual.of(step.mode, asked.project_id) or step.estimate_min})
        for step in answer.steps
    )


class SplitRunNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such split")


class SplitProgress(BaseModel):
    """A split under way, or how it ended."""

    done: bool
    # What it added, "Added 8 tasks to …", with the change set Undo takes; or why it added nothing
    said: str | None
    change_set_id: UUID | None


async def read_split(session: AsyncSession, item_id: UUID, run_id: UUID) -> SplitProgress:
    query = select(Run).where(Run.id == run_id, Run.item_id == item_id, Run.kind == RunKind.MODEL)
    if (run := (await session.execute(query)).scalar_one_or_none()) is None:
        raise SplitRunNotFoundError
    wrote = select(ChangeSet.id).where(ChangeSet.id == run.change_set_id)
    return SplitProgress(
        done=run.status != "running",
        said=run.output,
        change_set_id=(await session.execute(wrote)).scalar_one_or_none(),
    )
