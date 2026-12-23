"""
Turning a routine on (tech §3.1): a routine exists in the database only once a test-fire of it worked.

The run of a test-fire turns it on (`jess.commands.runs.running`), with its first wake. Undoing that turns it off
again: its wake goes with it.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Self
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.runs.registry import ROUTINES, Outcome, Routine, RoutineName, RunResult, register_routine
from jess.db.time_models import Routine as RoutineRow
from jess.db.time_models import Run, Wake
from jess.db.user import require_user


class RoutineNotFoundError(NotFoundError):
    def __init__(self, name: str) -> None:
        super().__init__(f"No routine is named {name}")


class RoutineNotTestedError(CommandError):
    code = "routine_not_tested"

    def __init__(self, name: str) -> None:
        super().__init__(f"The routine {name} goes on only once a test-fire of it worked")


class RoutineAlreadyOnError(CommandError):
    code = "routine_already_on"

    def __init__(self, name: str) -> None:
        super().__init__(f"The routine {name} is on already")


class RoutineOffError(CommandError):
    code = "routine_off"

    def __init__(self, name: str) -> None:
        super().__init__(f"The routine {name} is off")


def label(name: str, *, capital: bool = True) -> str:
    """The routine's name in plain words, as its cards say it: "The invoice check", or "the invoice check"."""
    routine = ROUTINES.get(name)
    words = routine.label if routine else name
    return words[:1].upper() + words[1:] if capital else words


def registered(name: str) -> Routine:
    if (routine := ROUTINES.get(name)) is None:
        raise RoutineNotFoundError(name)
    return routine


async def is_on(session: AsyncSession, name: str) -> bool:
    return (await session.execute(select(RoutineRow.id).where(RoutineRow.name == name))).first() is not None


async def _tested_by(session: AsyncSession, name: str, run_id: UUID) -> bool:
    """Whether the run is a test-fire of the routine that ended with any result but failed."""
    statement = select(Run.id).where(
        Run.id == run_id,
        Run.routine == name,
        Run.trigger == "test_fire",
        Run.status == "finished",
        Run.result != RunResult.FAILED.value,
    )
    return (await session.execute(statement)).first() is not None


async def schedule_next(session: AsyncSession, routine: Routine, routine_id: UUID, after: datetime) -> None:
    """Write the routine's wake at its next time after `after`; with no next time, it has none."""
    due_at = routine.next_time(after)
    if due_at is None:
        return
    await session.execute(
        insert(Wake).values(
            id=uuid.uuid7(), user_id=await require_user(session), kind="routine", routine_id=routine_id, due_at=due_at
        )
    )


class TurnOnRoutine(Command[UUID]):
    """Turn a routine on after a test-fire of it worked, from its next time on. Its value: the routine's id."""

    command = "routines.turn_on"
    name: RoutineName
    # The test-fire that worked
    run_id: UUID

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        routine = registered(self.name)
        if await is_on(session, self.name):
            raise RoutineAlreadyOnError(self.name)
        if not await _tested_by(session, self.name, self.run_id):
            raise RoutineNotTestedError(self.name)
        routine_id = uuid.uuid7()
        await session.execute(
            insert(RoutineRow).values(
                id=routine_id, user_id=await require_user(session), name=self.name, tested_run_id=self.run_id
            )
        )
        await schedule_next(session, routine, routine_id, datetime.now(UTC))
        return Done(f"Turned on the routine {self.name}: its test run worked", routine_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.runs.running import record_outcome  # noqa: PLC0415 - running turns routines on
        from jess.commands.runs.starting import try_routine  # noqa: PLC0415

        register_routine(EXAMPLE)
        run_id = await try_routine(session, EXAMPLE.name)
        await record_outcome(session, run_id, Outcome(result=RunResult.SILENT))
        return cls(name=EXAMPLE.name, run_id=run_id)


class RunRoutineNow(Command[None]):
    """Run a routine that is on now, from its wake: it then goes on at its next time, or as its failures retry."""

    command = "routines.run_now"
    name: RoutineName

    async def apply(self, session: AsyncSession) -> Done[None]:
        statement = (
            update(RoutineRow)
            .where(RoutineRow.name == self.name)
            .values(run_now_at=func.now())
            .returning(RoutineRow.id)
        )
        if (routine_id := (await session.execute(statement)).scalar_one_or_none()) is None:
            raise RoutineOffError(self.name)
        wake = (await session.execute(select(Wake).where(Wake.routine_id == routine_id).with_for_update())).scalar()
        if wake is None:
            values = {"id": uuid.uuid7(), "user_id": await require_user(session), "kind": "routine"}
            await session.execute(insert(Wake).values(**values, routine_id=routine_id, due_at=func.now()))
        elif wake.run_id is None:  # otherwise it is running already
            await session.execute(update(Wake).where(Wake.id == wake.id).values(due_at=func.now()))
        return Done(f"{label(self.name)} runs now", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        if not await is_on(session, EXAMPLE.name):
            await execute(session, await TurnOnRoutine.example(session), actor=Actor.JESS)
        return cls(name=EXAMPLE.name)


async def _nothing(session: AsyncSession) -> Outcome:  # noqa: ARG001
    return Outcome(result=RunResult.SILENT, output="Nothing to do")


# The routine of the command's example, registered only when the example runs: no routine of Jess's own ships yet
EXAMPLE = Routine(
    name="examples.daily", label="the daily example", script=_nothing, next_time=lambda after: after + timedelta(days=1)
)
