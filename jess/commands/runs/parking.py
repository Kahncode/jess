"""
A run that asks you something and doesn't wait (tech §1.8, D94): it keeps where it was, and ends.

Your answer can be undone for 10 seconds. Then a new run goes on from that state, once, with the same tools and what it
had read. From there the answer can't be taken back, only what the new run changed.

Work a chat handed over goes on in the same way. Its chat's row is held first, so that Stop finds every run of it.
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Uuid, cast, exists, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import Outcome, RunResult
from jess.db.chat_models import Chat, HandedWork
from jess.db.decision_models import Decision
from jess.db.models import ChangeSet
from jess.db.time_models import Run
from jess.jobs import job, job_app

UNDO_FOR = timedelta(seconds=10)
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
    """What an agent job returns in place of its outcome when it asked you something: `state` is where it was."""

    title: str
    state: dict[str, Any]

    @property
    def outcome(self) -> Outcome:
        return Outcome(result=RunResult.NEEDS_YOU, output=f"Asked: {self.title}")

    def stored(self, job_name: str) -> dict[str, Any]:
        return {**self.state, "job": job_name}


async def carry_sources(session: AsyncSession, of: UUID, to: UUID) -> None:
    """What the run before had read is in this one's context too (tech §1.5)."""
    await session.execute(_COPY_SOURCES, {"of": of, "to": to})


@job(name="runs.resume")
async def resume_run(session: AsyncSession, decision_id: str, answered_at: str) -> None:
    """Start the run that goes on from your answer, unless you took this answer back, or another did."""
    from jess.commands.runs.questions import answered, use_answer  # noqa: PLC0415 - which parks runs with this module

    await _hold_chat(session, UUID(decision_id))
    query = select(Decision).where(Decision.id == UUID(decision_id)).with_for_update()
    card = (await session.execute(query)).scalar_one_or_none()
    if card is None or card.answered_at is None or card.answered_at.isoformat() != answered_at:
        return
    if (answer := answered(card)) is None or answer.used:
        return
    asked = (await session.execute(select(Run).where(Run.id == answer.run_id).with_for_update())).scalar_one_or_none()
    if asked is None or asked.state is None:
        return
    await use_answer(session, card.id, await go_on_from(session, asked, {"answer": answer.content}))


async def _hold_chat(session: AsyncSession, decision_id: UUID) -> None:
    asked = Run.id == cast(Decision.about["run_id"].astext, Uuid)
    chat = select(Run.works_for_id).join(Decision, asked).where(Decision.id == decision_id)
    if (chat_id := (await session.execute(chat)).scalar_one_or_none()) is not None:
        await session.execute(select(Chat.id).where(Chat.id == chat_id).with_for_update())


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
        state=asked.state | given,
        tainted=asked.tainted,
    )
    run_id = await queue_run(session, job_app.tasks[asked.state["job"]], new)
    await carry_sources(session, asked.id, run_id)
    await carry_uses(session, asked.id, run_id)
    await session.execute(update(Run).where(Run.id == asked.id).values(state=None))
    work = update(HandedWork).where(HandedWork.run_id == asked.id)
    await session.execute(work.values(run_id=run_id, state="working", doing=None))
    return run_id


async def _goes_on_writing_to(session: AsyncSession, asked: Run) -> UUID | None:
    """The one Undo of a chat's work takes back all of it. None: it has none, or you undid what it did so far."""
    if asked.works_for_id is None:
        return None
    undone = await session.execute(select(exists().where(ChangeSet.undoes == asked.change_set_id)))
    return None if undone.scalar_one() else asked.change_set_id
