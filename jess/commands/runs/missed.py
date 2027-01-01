"""
The missed card (tech §3.4; voice: Offline and late): what came due while Jess was offline, past its late limit.

- **One card for everything missed**, matter `runs.missed`: while it is open, what is missed next joins it, as a new
  version. "Missed while I was offline: the morning brief at 07:00.", or "Missed 3 things while I was offline" with
  "From 06:10 to 10:20."
- **Run them now** runs each of its routines once, now (`routines.run_missed`); **Skip them** closes it. Unanswered, it
  expires to skip when the first of them comes due again, and at most a day after it was raised: it is needed by then.
- **Beside it** in the Inbox: each thing missed with the time it was for, and the reminders that came late when Jess
  was back, which are never in it.
- **Each thing missed** is a `missed` run of its routine, in the card, with the time it was for. Its wake moved on to
  its next time already: it never runs late as well.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Self
from uuid import UUID

from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import Beside, MissedBeside, MissedThing
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now, is_due
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.runs.cards import as_markdown, when
from jess.commands.runs.routines import EXAMPLE, TurnOnRoutine, is_on, label, run_now
from jess.db.models import Decision
from jess.db.time_models import Routine as RoutineRow
from jess.db.time_models import Run, Wake
from jess.db.user import require_user

MISSED = "runs.missed"
RUN_NOW = "run_now"
SKIP = "skip"
# The longest a missed card stays open, unanswered
STAYS_OPEN = timedelta(days=1)
# A reminder card raised this close to the missed card came when Jess was back; later than LATE after its time, late
BACK_WITHIN = timedelta(minutes=10)
LATE = timedelta(minutes=5)
REMINDER_KIND = "reminders.due"


@dataclass(frozen=True)
class Missed:
    """A wake past its late limit: its routine, and the time it was for."""

    wake_id: UUID
    routine: str
    late_for: datetime


class RunMissed(Command[int]):
    """Run each routine of the missed card once, now, if it is still on. Its value: how many run."""

    command = "routines.run_missed"
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[int]:
        statement = select(Run.routine).where(Run.decision_id == self.decision_id).group_by(Run.routine)
        ran = [
            name
            for name in sorted(filter(None, (await session.execute(statement)).scalars()))
            if await run_now(session, name)
        ]
        names = [await label(session, name, capital=False) for name in ran]
        said = " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
        return Done(f"Running {said}" if ran else "Nothing missed is on any more", len(ran))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        if not await is_on(session, EXAMPLE.name):
            await execute(session, await TurnOnRoutine.example(session), actor=Actor.JESS)
        wake_id = (
            await session.execute(
                select(Wake.id)
                .join(RoutineRow, RoutineRow.id == Wake.routine_id)
                .where(RoutineRow.name == EXAMPLE.name)
            )
        ).scalar_one()
        late_for = await database_now(session) - timedelta(hours=3)
        return cls(decision_id=await record_missed(session, [Missed(wake_id, EXAMPLE.name, late_for)]))


class MissedCard(DecisionKind):
    name = MISSED
    template = Template.CHOOSE
    words = CardWords.OURS

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if isinstance(answer, ChooseAnswer) and answer.option == RUN_NOW:
            return RunMissed(decision_id=card.id)
        return None  # skip them: closing the card is all

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        if not isinstance(answer, ChooseAnswer) or answer.option != SKIP:
            return None
        statement = select(func.count(func.distinct(Run.routine))).where(Run.decision_id == card.id)
        count = (await session.execute(statement)).scalar_one()
        if count <= 1:
            return "Skipped. It runs again at its next time."
        return f"Skipped. {'Both' if count == 2 else 'They'} run again at their next time."  # noqa: PLR2004 - both

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        statement = select(Run.routine, Run.late_for).where(Run.decision_id == card.id).order_by(Run.late_for)
        things = [
            MissedThing(name=await label(session, routine), due_at=late_for)
            for routine, late_for in await session.execute(statement)
            if routine is not None and late_for is not None
        ]
        late = (
            select(Decision.decide_by)
            .where(Decision.kind == REMINDER_KIND, Decision.decide_by.is_not(None))
            .where(Decision.created_at.between(card.created_at - BACK_WITHIN, card.created_at + BACK_WITHIN))
            .where(Decision.created_at - Decision.decide_by > LATE)
            .order_by(Decision.decide_by)
        )
        reminders = [at for at in (await session.execute(late)).scalars() if at is not None]
        return MissedBeside(things=things, late_reminders=reminders) if things else None


register_kind(MissedCard())


async def _payload(session: AsyncSession, things: list[tuple[str, datetime]]) -> ChoosePayload:
    things = sorted(things, key=lambda thing: thing[1])
    if len(things) == 1:
        routine, at = things[0]
        title = (
            f"Missed while I was offline: {await label(session, routine, capital=False)} at {await when(session, at)}."
        )
        options = [Option(key=RUN_NOW, label="Run it now"), Option(key=SKIP, label="Skip it")]
        return ChoosePayload(title=title, options=options)
    first, last = await when(session, things[0][1]), await when(session, things[-1][1])
    span = f"At {first}." if first == last else f"From {first} to {last}."
    options = [Option(key=RUN_NOW, label="Run them now"), Option(key=SKIP, label="Skip them")]
    title = f"Missed {len(things)} things while I was offline"
    return ChoosePayload(title=title, line=as_markdown(span), options=options)


async def _open_card(session: AsyncSession, now: datetime) -> Decision | None:
    statement = select(Decision).where(Decision.matter_key == MISSED, Decision.state == DecisionState.OPEN)
    card = (await session.execute(statement.with_for_update())).scalar_one_or_none()
    return None if card is None or is_due(card, now) else card


async def _expiry(session: AsyncSession, routines: set[str], now: datetime) -> datetime:
    """When the first of the routines comes due again, at most `STAYS_OPEN` from now: then a run now means nothing."""
    statement = (
        select(func.min(Wake.due_at))
        .join(RoutineRow, RoutineRow.id == Wake.routine_id)
        .where(RoutineRow.name.in_(routines), Wake.run_id.is_(None), Wake.due_at > now)
    )
    first = (await session.execute(statement)).scalar_one()
    return now + STAYS_OPEN if first is None else min(first, now + STAYS_OPEN)


async def record_missed(session: AsyncSession, missed: list[Missed]) -> UUID:
    """
    Record each wake missed as a missed run, in the one missed card, raised or grown. Return the card.

    Call it once the wakes moved on to their next times.
    """
    user_id = await require_user(session)
    # Two passes take turns: each adds its own to the card the other left
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"{MISSED}:{user_id}"}
    )
    now = await database_now(session)
    card = await _open_card(session, now)
    earlier: list[tuple[UUID, str, datetime]] = []
    if card is not None:
        statement = select(Run.id, Run.routine, Run.late_for).where(Run.decision_id == card.id)
        rows = (await session.execute(statement)).all()
        earlier = [(run_id, routine, late_for) for run_id, routine, late_for in rows if routine and late_for]
    new = [(uuid.uuid7(), thing.routine, thing.late_for) for thing in missed]
    every = earlier + new
    expires_at = await _expiry(session, {routine for _, routine, _ in every}, now)
    material = hashlib.sha256("\n".join(sorted(str(run_id) for run_id, _, _ in every)).encode()).hexdigest()
    raised = RaiseDecision(
        kind=MISSED,
        matter_key=MISSED,
        material=material,
        payload=await _payload(session, [(routine, at) for _, routine, at in every]),
        decide_by=expires_at,
        expires_at=expires_at,
    )
    view = (await execute(session, raised, actor=Actor.JESS)).value
    assert view is not None  # noqa: S101 - its material is new: the missed runs are
    for (run_id, routine, late_for), thing in zip(new, missed, strict=True):
        output = f"Missed while I was offline: it was due at {await when(session, late_for)}"
        await session.execute(
            insert(Run).values(
                id=run_id,
                user_id=user_id,
                kind="script",
                trigger="wake",
                routine=routine,
                wake_id=thing.wake_id,
                status="missed",
                output=output,
                finished_at=func.now(),
                late_for=late_for,
                decision_id=view.id,
            )
        )
    return view.id
