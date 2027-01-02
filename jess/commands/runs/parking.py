"""
A run that asks you something and doesn't wait (tech §1.8, D94): it keeps where it was, and ends.

Your answer can be undone for 10 seconds. Then a new run goes on from that state, once, with the same tools and what it
had read. From there the answer can't be taken back, only what the new run changed.

Work a chat handed over goes on in the same way, and so does Jess's on a task. The chat's row, or the work's, is held first,
so that Stop finds every run of it. While something holds the task, your answer waits: the worker's pass goes on with it.

A run whose models all rest keeps where it was too, and goes on by itself once the first is back (tech §4.3).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import ColumnElement, Uuid, cast, exists, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.runs.registry import Outcome, RunResult
from jess.db.chat_models import Chat, HandedWork
from jess.db.decision_models import Decision
from jess.db.item_work_models import ItemWork
from jess.db.models import ChangeSet
from jess.db.time_models import Run
from jess.jobs import defer_at, job, job_app

if TYPE_CHECKING:
    from jess.commands.runs.leases import HeldRun

UNDO_FOR = timedelta(seconds=10)
# In the state of one that waits for its models: until when
RESTS_UNTIL = "rests_until"
_COPY_SOURCES = text("""
    INSERT INTO run_sources (id, user_id, run_id, kind, item_id, calendar_id, event_id, page, projects, people,
        connection_id, thread_id, source_id, segment_id, file_id, untrusted)
    SELECT uuidv7(), user_id, :to, kind, item_id, calendar_id, event_id, page, projects, people,
        connection_id, thread_id, source_id, segment_id, file_id, untrusted
    FROM run_sources WHERE run_id = :of
    ON CONFLICT DO NOTHING
""")


@dataclass(frozen=True)
class Parked:
    """
    What an agent job returns in place of its outcome when it asked you something: `state` is where it was.

    `until`: it waits for its models instead, and `title` says so.
    """

    title: str
    state: dict[str, Any]
    until: datetime | None = None

    @property
    def outcome(self) -> Outcome:
        if self.until is not None:
            return Outcome(result=RunResult.SILENT, output=self.title)
        return Outcome(result=RunResult.NEEDS_YOU, output=f"Asked: {self.title}")

    def stored(self, job_name: str) -> dict[str, Any]:
        rests = {} if self.until is None else {RESTS_UNTIL: self.until.isoformat()}
        return {**self.state, **rests, "job": job_name}


async def park(session: AsyncSession, held: HeldRun, parked: Parked, job_name: str) -> None:
    """End the run here, so it holds no worker. What it waits for starts another from this state."""
    from jess.commands.runs.leases import finish_in  # noqa: PLC0415 - which looks at what is parked

    await finish_in(session, held, parked.outcome, parked.stored(job_name))
    if parked.until is not None:
        await defer_at(session, parked.until, go_on_rested, run_id=str(held.id))


def rests_until(run: Run) -> datetime | None:
    """Until when it waits for its models, if it does."""
    until = (run.state or {}).get(RESTS_UNTIL)
    return None if until is None else datetime.fromisoformat(until)


def goes_on() -> ColumnElement[bool]:
    """Of a finished run, in a query: it isn't over. It asked you, or its models rest, and another run goes on from it."""
    after = aliased(Run)
    rests = Run.state[RESTS_UNTIL].as_string().is_not(None)
    return or_(Run.result == RunResult.NEEDS_YOU, rests, exists().where(after.resumes_run_id == Run.id))


async def carry_sources(session: AsyncSession, of: UUID, to: UUID) -> None:
    """What the run before had read is in this one's context too (tech §1.5)."""
    await session.execute(_COPY_SOURCES, {"of": of, "to": to})


@job(name="runs.resume")
async def resume_run(session: AsyncSession, decision_id: str, answered_at: str) -> None:
    """Start the run that goes on from your answer, unless you took this answer back, or another did."""
    asked = select(Run.id).join(Decision, Run.id == cast(Decision.about["run_id"].astext, Uuid))
    run_id = await session.scalar(asked.where(Decision.id == UUID(decision_id)))
    if run_id is not None and not await _hold_whose(session, run_id):
        return
    query = select(Decision).where(Decision.id == UUID(decision_id)).with_for_update()
    card = (await session.execute(query)).scalar_one_or_none()
    if card is not None and card.answered_at is not None and card.answered_at.isoformat() == answered_at:
        await go_on_with_answer(session, card)


async def go_on_with_answer(session: AsyncSession, card: Decision) -> None:
    """Once: the caller holds the card, and what its run is of."""
    from jess.commands.runs.questions import answered, use_answer  # noqa: PLC0415 - which parks runs with this module

    if (answer := answered(card)) is None or answer.used:
        return
    asked = (await session.execute(select(Run).where(Run.id == answer.run_id).with_for_update())).scalar_one_or_none()
    if asked is None or asked.state is None:
        return
    await use_answer(session, card.id, await go_on_from(session, asked, {"answer": answer.content}))


@job(name="runs.go_on_rested")
async def go_on_rested(session: AsyncSession, run_id: str) -> None:
    """Start the run that goes on now that a model is back, unless it was stopped, or went on already."""
    if not await _hold_whose(session, UUID(run_id)):
        return  # the worker's pass goes on with it
    run = (await session.execute(select(Run).where(Run.id == UUID(run_id)).with_for_update())).scalar_one_or_none()
    if run is not None and rests_until(run) is not None:
        await go_on_from(session, run, {})


async def _hold_whose(session: AsyncSession, run_id: UUID) -> bool:
    """Hold what the run is of. False: its task is held by something."""
    from jess.commands.item_work.holding import may_go_on  # noqa: PLC0415 - its cards are raised by runs

    run = (await session.execute(select(Run.id, Run.works_for_id).where(Run.id == run_id))).first()
    if run is None:
        return True
    if run.works_for_id is not None:
        await session.execute(select(Chat.id).where(Chat.id == run.works_for_id).with_for_update())
    work = await session.scalar(select(ItemWork).where(ItemWork.run_id == run.id).with_for_update())
    return work is None or await may_go_on(session, work)


async def go_on_from(session: AsyncSession, asked: Run, given: dict[str, Any]) -> UUID:
    """Queue the run that goes on from where this one was, which its caller holds, with what it was `given` since."""
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - which parks runs with this module
    from jess.commands.runs.leases import NewRun, RunKind  # noqa: PLC0415
    from jess.commands.skills.uses import carry_uses  # noqa: PLC0415

    assert asked.state is not None  # noqa: S101 - whoever calls looked
    new = NewRun(
        RunKind.AGENT,
        "answer",
        grants=asked.grants,
        routine=asked.routine,
        item_id=asked.item_id,
        works_for_id=asked.works_for_id,
        change_set_id=await _goes_on_writing_to(session, asked),
        resumes_run_id=asked.id,
        state={name: kept for name, kept in asked.state.items() if name != RESTS_UNTIL} | given,
        tainted=asked.tainted,
    )
    run_id = await queue_run(session, job_app.tasks[asked.state["job"]], new)
    await carry_sources(session, asked.id, run_id)
    await carry_uses(session, asked.id, run_id)
    await session.execute(update(Run).where(Run.id == asked.id).values(state=None))
    for kept in (HandedWork, ItemWork):
        work = update(kept).where(kept.run_id == asked.id)
        await session.execute(work.values(run_id=run_id, state="working", doing=None))
    return run_id


async def _goes_on_writing_to(session: AsyncSession, asked: Run) -> UUID | None:
    """The one Undo of a chat's work takes back all of it. None: it has none, or you undid what it did so far."""
    if asked.works_for_id is None:
        return None
    undone = await session.execute(select(exists().where(ChangeSet.undoes == asked.change_set_id)))
    return None if undone.scalar_one() else asked.change_set_id
