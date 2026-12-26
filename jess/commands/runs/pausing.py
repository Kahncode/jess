"""
Stopping a routine that is on (features §9, Stop): pause, resume, skip its next time, or move its next time alone.

A routine also says the space it works for, whose pause holds it too.

Each is a command on the routine's row, so undo brings it back; the wake follows as its times come
(`jess.commands.runs.holds`).
"""

from datetime import date, datetime, timedelta
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.pauses import (
    RESUMED,
    NotPausedError,
    day,
    day_and_time,
    is_paused,
    pause_values,
    until_words,
)
from jess.commands.runs.holds import Holds, holds_of
from jess.commands.runs.registry import RoutineName
from jess.commands.runs.routines import EXAMPLE, RoutineOffError, TurnOnRoutine, is_on, label, registered
from jess.commands.series import clock
from jess.commands.spaces import SpaceNotFoundError
from jess.db.models import Space
from jess.db.time_models import Routine as RoutineRow
from jess.db.time_models import Wake


class NoNextTimeError(CommandError):
    code = "no_next_time"

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} has no next time")


class RoutineRunningError(CommandError):
    code = "routine_running"

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} is running now: its next time is known once it ends")


class AlreadySkippedError(CommandError):
    code = "already_skipped"

    def __init__(self, label: str, when: str) -> None:
        super().__init__(f"{label} skips {when} already")


class MoveRefusedError(CommandError):
    code = "move_refused"


async def on_routine(session: AsyncSession, name: str) -> RoutineRow:
    """The routine's row, locked; refused while it is off."""
    await registered(session, name)
    query = select(RoutineRow).where(RoutineRow.name == name).with_for_update()
    row = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise RoutineOffError(name)
    return row


async def _next(session: AsyncSession, row: RoutineRow) -> tuple[datetime, Wake, Holds]:
    """The routine's next time, past what holds it, with its wake and what holds it."""
    wake = (await session.execute(select(Wake).where(Wake.routine_id == row.id))).scalar_one_or_none()
    if wake is not None and wake.run_id is not None:
        raise RoutineRunningError(await label(session, row.name))
    holds = await holds_of(session, row.id)
    upcoming = None if wake is None else holds.next_shown(await registered(session, row.name), wake.due_at)
    if wake is None or upcoming is None:
        raise NoNextTimeError(await label(session, row.name))
    return upcoming, wake, holds


async def _example_on(session: AsyncSession) -> None:
    if not await is_on(session, EXAMPLE.name):
        await execute(session, await TurnOnRoutine.example(session), actor=Actor.JESS)


class SkipNextRoutine(Command[datetime | None]):
    """Skip the routine's next time, once: the one after runs. Its value: when it runs next."""

    command = "routines.skip_next"
    name: RoutineName

    async def apply(self, session: AsyncSession) -> Done[datetime | None]:
        row = await on_routine(session, self.name)
        skipped, wake, _ = await _next(session, row)
        if row.skipped_at is not None and row.skipped_at >= wake.due_at:
            raise AlreadySkippedError(await label(session, self.name), await day(session, row.skipped_at))
        await session.execute(update(RoutineRow).where(RoutineRow.id == row.id).values(skipped_at=skipped))
        after = (await holds_of(session, row.id)).next_shown(await registered(session, self.name), wake.due_at)
        then = f"Next: {await day(session, after)}" if after else "It has no time after"
        summary = f"Skipped {await label(session, self.name, capital=False)} on {await day(session, skipped)}. {then}"
        return Done(summary, after, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await _example_on(session)
        return cls(name=EXAMPLE.name)


class MoveNextRoutine(Command[None]):
    """Move the routine's next time alone: it runs then instead, and every other time stays."""

    command = "routines.move_next"
    name: RoutineName
    to: AwareDatetime

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await on_routine(session, self.name)
        upcoming, _, holds = await _next(session, row)
        moved_from = holds.natural(upcoming)
        following = (await registered(session, self.name)).next_time(moved_from)
        if self.to <= clock.now():
            msg = "It can only move to a time to come"
            raise MoveRefusedError(msg)
        if following is not None and self.to >= following:
            msg = f"It can only move to before the one after it, {await day_and_time(session, following)}"
            raise MoveRefusedError(msg)
        if holds.paused_at(self.to) is not None:
            msg = "It is paused then"
            raise MoveRefusedError(msg)
        values = {"moved_from": moved_from, "moved_to": self.to}
        await session.execute(update(RoutineRow).where(RoutineRow.id == row.id).values(**values))
        when = await day_and_time(session, self.to)
        return Done(
            f"Moved the next {await label(session, self.name, capital=False)} to {when}. The others stay",
            None,
            row.space_id,
        )

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await _example_on(session)
        row = await on_routine(session, EXAMPLE.name)
        upcoming, _, _ = await _next(session, row)
        return cls(name=EXAMPLE.name, to=upcoming + timedelta(hours=1))


class PauseRoutine(Command[None]):
    """Pause the routine until a day, or until resumed: its times meanwhile are skipped, never caught up."""

    command = "routines.pause"
    name: RoutineName
    # None: until resumed
    until: date | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await on_routine(session, self.name)
        values = await pause_values(session, self.until)
        await session.execute(update(RoutineRow).where(RoutineRow.id == row.id).values(**values))
        words = await until_words(session, values["paused_until"])  # pyright: ignore[reportArgumentType]
        meanwhile = "meanwhile" if self.until is None else "until then"
        summary = (
            f"{await label(session, self.name)} is paused {words}. What it would have done {meanwhile} is skipped."
        )
        return Done(summary, None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await _example_on(session)
        return cls(name=EXAMPLE.name)


class ResumeRoutine(Command[None]):
    """Resume a paused routine, from its next time: what the pause skipped isn't caught up."""

    command = "routines.resume"
    name: RoutineName

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await on_routine(session, self.name)
        if not is_paused(row.paused, row.paused_until):
            raise NotPausedError(await label(session, self.name, capital=False))
        await session.execute(update(RoutineRow).where(RoutineRow.id == row.id).values(**RESUMED))
        return Done(f"Resumed {await label(session, self.name, capital=False)}", None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await PauseRoutine.example(session), actor=Actor.YOU)
        return cls(name=EXAMPLE.name)


class SetRoutineSpace(Command[None]):
    """Say which space the routine works for, or every space: pausing that space holds it."""

    command = "routines.set_space"
    name: RoutineName
    # None: every space
    space_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await on_routine(session, self.name)
        words = "every space"
        if self.space_id is not None:
            name = (await session.execute(select(Space.name).where(Space.id == self.space_id))).scalar_one_or_none()
            if name is None:
                raise SpaceNotFoundError
            words = name
        await session.execute(update(RoutineRow).where(RoutineRow.id == row.id).values(space_id=self.space_id))
        return Done(f"{await label(session, self.name)} works for {words} now", None, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.items.create import example_space  # noqa: PLC0415 - items import the time engine

        await _example_on(session)
        return cls(name=EXAMPLE.name, space_id=await example_space(session))
