"""How a run on a task says it ended (features §9, tech §1.8), and what code does of it, all in one transaction."""

from dataclasses import replace
from datetime import date, timedelta
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.markers import broken_markers
from jess.chat.missing import missing
from jess.commands.brain.recorded import today
from jess.commands.costs.ledger import room_left
from jess.commands.decisions.templates import QuestionPayload
from jess.commands.item_work.holding import purpose_of
from jess.commands.item_work.keeping_up import MOST_IN_A_ROW, change, give_up, look_again
from jess.commands.item_work.together import Prepared, keep_prepared
from jess.commands.items.common import Owner, get_item
from jess.commands.items.lifecycle import Complete
from jess.commands.items.log import EntryKind, write_to_log
from jess.commands.items.waiting import SetWaiting
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.runs.leases import HeldRun, finish_in
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.commands.slow_burn.leaving import LeaveSteps, StepLeft, StepsLeft, may_leave_steps
from jess.db.fencing import RunStoppedError, fenced
from jess.db.item_work_models import ItemWork
from jess.db.models import ItemEvent
from jess.db.plain import plain
from jess.db.time_models import Run
from jess.outside.markers import unmarked

_NOTE_LENGTH = 9_000
_THREE = "I got further three times in a row without finishing it. What I found is on the task."
_NO_FURTHER = "I found nothing more than the last time. What I found is on the task."

type Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000)]
# What Jess says first, in the chat a task done together opens
SAYS_LENGTH = 2_000

type Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Wait(BaseModel):
    who: Short
    what: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    look_again: date


class Opening(BaseModel):
    """Of a task done together: how Jess's part is shown, once the task's time comes."""

    # What `result` is, in a few words: "The exercises"
    makes: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    # What it says first in the chat, `result` beside it
    says: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SAYS_LENGTH)]
    # The same in one short sentence or two, for the notification
    line: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class TaskEnd(BaseModel):
    how: Literal["done", "progress", "needs_you", "waiting", "failed"]
    # What came of it, as Markdown: kept on the task
    result: Annotated[str, Field(max_length=_NOTE_LENGTH)] = ""
    # Only with `done`, on a task the user never gets to: what only they can do
    left: StepsLeft = ()
    # Only with `needs_you`
    question: QuestionPayload | None = None
    # Only with `needs_you`: what was asked is prepared, and their choice is all that is left
    ready: bool = False
    # Only with `waiting`
    wait: Wait | None = None
    # Only with `failed`
    why: Words | None = None
    # Only with `done`, of a part prepared for a task done together
    opening: Opening | None = None

    @model_validator(mode="after")
    def _says_all_it_must(self) -> Self:
        needs = {"needs_you": self.question, "waiting": self.wait, "failed": self.why}
        if self.how in needs and needs[self.how] is None:
            names = {"needs_you": "question", "waiting": "wait", "failed": "why"}
            msg = f"`{self.how}` needs `{names[self.how]}`"
            raise ValueError(msg)
        if self.how in {"done", "progress"} and not self.result.strip():
            msg = f"`{self.how}` needs `result`: what came of it"
            raise ValueError(msg)
        if self.left and self.how != "done":
            msg = "`left` goes with `done`: what is left once the rest is prepared"
            raise ValueError(msg)
        shown = [self.result] + ([self.opening.says, self.opening.line] if self.opening else [])
        if broken := [each for said in shown for each in broken_markers(said)]:
            msg = f"These markers can't be read: {', '.join(broken)}"
            raise ValueError(msg)
        return self


def wrong_together(end: TaskEnd) -> str | None:
    """What is wrong with how a part prepared for a task done together ends, for the model."""
    if end.how not in {"done", "failed"}:
        return "End with `done` or `failed`: what you need from the user, ask in `opening.says`, once you are together"
    return "`done` needs `opening`" if end.how == "done" and end.opening is None else None


_RESULTS = {"done": RunResult.DELIVER, "progress": RunResult.SILENT, "waiting": RunResult.SILENT}


async def held_work(session: AsyncSession, held: HeldRun) -> ItemWork:
    """The work it is of, held. Raises `RunStoppedError` once it is no longer of any."""
    query = select(ItemWork).where(ItemWork.run_id == held.id, ItemWork.state == "working").with_for_update()
    work = await session.scalar(query.execution_options(populate_existing=True))
    if work is None:
        raise RunStoppedError
    return work


async def note(session: AsyncSession, held: HeldRun, work: ItemWork, text: str) -> None:
    """On the task, as this run's: what it read marks it as maybe someone else's words."""
    said = "\n\n".join(each for each in (unmarked(plain(text)).strip(), *missing(held)) if each)
    if said:
        with fenced(session, held.fence):
            await write_to_log(session, work.item_id, EntryKind.NOTE, said, actor=Actor.JESS)


async def apply_end(held: HeldRun, end: TaskEnd) -> None:
    """What it found, how the task goes on and the run's own end, together or not at all."""
    async with held.record.transaction() as session:
        work = await held_work(session, held)
        repeats = await _said_before(session, work, end.result)
        if not repeats:
            await note(session, held, work, end.result)
        if work.together and end.opening is not None:
            await keep_prepared(session, work, _shown(held, end, end.opening))
        match end.how:
            case "done":
                await _done(session, work)
                await _leave(session, held, work, end.left)
            case "waiting" if end.wait is not None:
                await _wait(session, held, work, end.wait)
            case "progress":
                await _further(session, work, repeats=repeats)
            case _:
                await give_up(session, work, unmarked(end.why or _NO_FURTHER))
        result = _RESULTS.get(end.how, RunResult.NEEDS_YOU)
        # Never its words, which are on the task
        await finish_in(session, held, Outcome(result=result, output=f"Ended: {end.how}"))
        await look_again(session)


def _shown(held: HeldRun, end: TaskEnd, opening: Opening) -> Prepared:
    def clean(text: str) -> str:
        return unmarked(plain(text)).strip()

    says = "\n\n".join([clean(opening.says), *missing(held)])
    return Prepared(makes=clean(opening.makes), made=clean(end.result), says=says, line=clean(opening.line))


async def _said_before(session: AsyncSession, work: ItemWork, text: str) -> bool:
    said = unmarked(plain(text)).strip()
    mine = select(ItemEvent.text).where(ItemEvent.item_id == work.item_id, ItemEvent.actor == Actor.JESS)
    mine = mine.where(ItemEvent.kind == EntryKind.NOTE, ItemEvent.created_at >= work.created_at)
    return bool(said) and any(said == (each or "").strip() for each in (await session.scalars(mine)).all())


async def _done(session: AsyncSession, work: ItemWork) -> None:
    # Ended first: finishing the task has nothing left to let go of
    await change(session, work, state="ended", ended_at=func.now(), doing=None)
    if work.prepares or work.off_schedule or (await get_item(session, work.item_id)).owner != Owner.JESS:
        return
    try:
        finished = await execute(session, Complete(item_id=work.item_id), actor=Actor.JESS)
    except CommandError as error:
        await give_up(session, work, f"It isn't finished yet: {error}.")
        return
    await change(session, work, finished_by=finished.change_set_id)


async def _leave(session: AsyncSession, held: HeldRun, work: ItemWork, left: StepsLeft) -> None:
    """What only the user can do: the task's steps. Once they got to it, only a note, as it may have its time already."""
    titles = [(unmarked(plain(each.title)).strip(), each.minutes) for each in left]
    steps = tuple(StepLeft(title=title, minutes=minutes) for title, minutes in titles if title)
    if not steps:
        return
    if not await leaves_steps(session, work):
        await note(session, held, work, "Left for you:\n" + "\n".join(f"- {each.title}" for each in steps))
        return
    tainted = bool(await session.scalar(select(Run.tainted).where(Run.id == held.id)))
    with fenced(session, replace(held.fence, commands=frozenset({LeaveSteps.command}))):
        await execute(session, LeaveSteps(item_id=work.item_id, steps=steps, tainted=tainted), actor=Actor.JESS)


async def leaves_steps(session: AsyncSession, work: ItemWork) -> bool:
    """Whether what is left becomes steps: of work Jess offered on something of yours you never get to."""
    return work.prepares and work.offer_id is not None and await may_leave_steps(session, work.item_id)


async def _wait(session: AsyncSession, held: HeldRun, work: ItemWork, wait: Wait) -> None:
    on = max(await today(session) + timedelta(days=1), wait.look_again)
    await change(session, work, state="held", looks_on=on, in_a_row=0, doing=None)
    who, what = unmarked(plain(wait.who)), unmarked(plain(wait.what))
    # As this run's: what it read marks these words as maybe someone else's
    with fenced(session, replace(held.fence, commands=frozenset({SetWaiting.command}))):
        await execute(session, SetWaiting(item_id=work.item_id, who=who, what=what, chase_on=on), actor=Actor.JESS)


async def _further(session: AsyncSession, work: ItemWork, *, repeats: bool) -> None:
    many = work.in_a_row + 1
    if repeats or many >= MOST_IN_A_ROW:
        await give_up(session, work, _NO_FURTHER if repeats else _THREE)
    else:
        await change(session, work, state="held", in_a_row=many, doing=None)


async def end_at_limit(held: HeldRun, job_name: str) -> None:
    """A spending limit stopped it: once there is room it goes on from where it was, so nothing it did is done twice."""
    state = None if held.state is None else {**held.state, "job": job_name}
    async with held.record.transaction() as session:
        work = await held_work(session, held)
        room = await room_left(session, purpose_of(work.item_id))
        await change(session, work, state="held", doing=None, limited_at=clock.now(), limit_room=room)
        await finish_in(session, held, Outcome(result=RunResult.SILENT, output="Stopped at a spending limit"), state)


async def end_failed(held: HeldRun, why: str) -> None:
    async with held.record.transaction() as session:
        work = await held_work(session, held)
        await give_up(session, work, why)
        await finish_in(session, held, Outcome(result=RunResult.FAILED, output=f"Stopped: {why}"))
