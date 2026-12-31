"""
Turning a routine on (tech §3.1): a routine exists in the database only once a test-fire of it worked.

The run of a test-fire turns it on (`jess.commands.runs.running`), with its first wake. Undoing that turns it off
again: its wake goes with it.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, Executed, NotFoundError, execute, record_entry
from jess.commands.runs.registry import (
    Outcome,
    Routine,
    RoutineName,
    RunResult,
    label_of,
    register_routine,
    routine_named,
)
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


class NothingInItError(CommandError):
    code = "nothing_in_it"

    def __init__(self) -> None:
        super().__init__("Every part of it is off, so there is nothing to run")


class NotReadyError(CommandError):
    """A part of it isn't there: it can't be tried or turned on, as nobody would see what it really gives."""

    code = "part_not_ready"

    def __init__(self, parts: Sequence[str]) -> None:
        super().__init__(f"This isn't ready yet: {', '.join(parts)}")


async def label(session: AsyncSession, name: str, *, capital: bool = True) -> str:
    """The routine's name in plain words, as its cards say it: "The invoice check", or "the invoice check"."""
    words = await label_of(session, name)
    return words[:1].upper() + words[1:] if capital else words


async def registered(session: AsyncSession, name: str) -> Routine:
    if (routine := await routine_named(session, name)) is None:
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
        routine = await registered(session, self.name)
        if await is_on(session, self.name):
            raise RoutineAlreadyOnError(self.name)
        if routine.lacks:
            raise NotReadyError(routine.lacks)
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


async def run_now(session: AsyncSession, name: str) -> bool:
    """Make the routine's wake due now, unless it is running already. Return whether it is on."""
    statement = update(RoutineRow).where(RoutineRow.name == name).values(run_now_at=func.now()).returning(RoutineRow.id)
    if (routine_id := (await session.execute(statement)).scalar_one_or_none()) is None:
        return False
    wake = (await session.execute(select(Wake).where(Wake.routine_id == routine_id).with_for_update())).scalar()
    if wake is None:
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "kind": "routine"}
        await session.execute(insert(Wake).values(**values, routine_id=routine_id, due_at=func.now()))
    elif wake.run_id is None:  # otherwise it is running already
        await session.execute(update(Wake).where(Wake.id == wake.id).values(due_at=func.now()))
    return True


class RunRoutineNow(Command[None]):
    """Run a routine that is on now, from its wake: it then goes on at its next time, or as its failures retry."""

    command = "routines.run_now"
    name: RoutineName

    async def apply(self, session: AsyncSession) -> Done[None]:
        if not await run_now(session, self.name):
            raise RoutineOffError(self.name)
        return Done(f"{await label(session, self.name)} runs now", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        if not await is_on(session, EXAMPLE.name):
            await execute(session, await TurnOnRoutine.example(session), actor=Actor.JESS)
        return cls(name=EXAMPLE.name)


async def run_or_try(session: AsyncSession, name: str) -> Executed[None]:
    """
    Run a routine now: one that is on, from its wake; one never on, as its test-fire, which turns it on once it works.

    A test-fire changes nothing of yours until it worked, so it is only an entry in Activity, never undone.
    """
    if (await registered(session, name)).empty:
        raise NothingInItError
    if await is_on(session, name):
        return await execute(session, RunRoutineNow(name=name), actor=Actor.YOU)
    from jess.commands.runs.starting import try_routine  # noqa: PLC0415 - starting runs routines

    await try_routine(session, name)
    summary = f"Trying {await label(session, name, capital=False)} once. It goes on if it works"
    await record_entry(session, actor=Actor.YOU, summary=summary)
    return Executed(change_set_id=None, value=None, summary=summary)


# Up to a week after its time
LateMinutes = Annotated[int, Field(ge=0, le=7 * 24 * 60)]


class SetLateLimit(Command[None]):
    """
    Set how late a routine that is on still runs after Jess was offline (tech §3.4); past it, it is missed.

    Minutes after its time; `always`: however late; `default`: the limit its code declares.
    """

    command = "routines.set_late_limit"
    name: RoutineName
    late_limit: LateMinutes | Literal["always", "default"]

    async def apply(self, session: AsyncSession) -> Done[None]:
        if self.late_limit == "default":
            values, said = {"late_limit_set": False, "late_limit": None}, "uses its usual late limit"
        elif self.late_limit == "always":
            values, said = {"late_limit_set": True, "late_limit": None}, "runs late however late it is"
        else:
            values = {"late_limit_set": True, "late_limit": timedelta(minutes=self.late_limit)}
            said = f"runs late up to {self.late_limit} min after its time"
        statement = update(RoutineRow).where(RoutineRow.name == self.name).values(**values).returning(RoutineRow.id)
        if (await session.execute(statement)).first() is None:
            raise RoutineOffError(self.name)
        return Done(f"{await label(session, self.name)} {said}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        if not await is_on(session, EXAMPLE.name):
            await execute(session, await TurnOnRoutine.example(session), actor=Actor.JESS)
        return cls(name=EXAMPLE.name, late_limit=60)


async def _nothing(session: AsyncSession) -> Outcome:  # noqa: ARG001
    return Outcome(result=RunResult.SILENT, output="Nothing to do")


# The routine of the command's example, registered only when the example runs: no routine of Jess's own ships yet
EXAMPLE = Routine(
    name="examples.daily", label="the daily example", script=_nothing, next_time=lambda after: after + timedelta(days=1)
)
