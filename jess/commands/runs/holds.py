"""
What holds a routine's times (features §9, tech §3.4): a pause of its own or of its space, a skip, and a move.

- **Paused** until a moment, or until resumed: each of its times in the pause is passed over when it comes, never
  caught up and never missed. A resume before a time lets it run.
- **Your time off** (tech §3.11): one that brings you something is passed over in the same way while what it is about is
  off (`jess.commands.routines.away`).
- **Skipped once:** `skipped_at` is passed over when it comes; the next time is the one after it.
- **Moved once:** `moved_from` runs at `moved_to` instead (the database moves the wake, `jess_routine_moved`), and the
  time after it is the one after `moved_from`, so every other time stays.

These are values of `routines` and `spaces`, written by commands, so undo brings them back. The wake moves on only as
its times come: the worker's pass (`pass_held_routines`) walks a due wake past what holds it, before claiming.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.pauses import pause_covers
from jess.commands.runs.registry import Routine, routine_named
from jess.commands.scheduling.spans import Span
from jess.commands.series import clock
from jess.db.models import Space
from jess.db.time_models import Routine as RoutineRow
from jess.db.time_models import Wake

# The most of a routine's times walked through at once: a pause of years over a routine every minute stops there
_MOST_TIMES = 10_000


@dataclass(frozen=True)
class Pause:
    paused: bool = False
    # None while paused: until resumed
    until: datetime | None = None

    def covers(self, at: datetime) -> bool:
        return self.paused and (self.until is None or at < self.until)


NOT_PAUSED = Pause()


@dataclass(frozen=True)
class Holds:
    """A routine's pause, its space's, and its one skip and one move."""

    own: Pause = NOT_PAUSED
    space: Pause = NOT_PAUSED
    skipped_at: datetime | None = None
    moved_from: datetime | None = None
    moved_to: datetime | None = None
    # While what it brings you is about what is off
    time_off: tuple[Span, ...] = ()

    def off_at(self, at: datetime) -> Pause | None:
        """Until the time off that holds this time ends."""
        found = next((each for each in self.time_off if each.starts_at <= at < each.ends_at), None)
        return None if found is None else Pause(paused=True, until=found.ends_at)

    def paused_at(self, at: datetime) -> Pause | None:
        """The pause that holds this time, its own first, then your time off; None when nothing does."""
        return next((pause for pause in (self.own, self.space) if pause.covers(at)), None) or self.off_at(at)

    def held(self, at: datetime) -> bool:
        return at == self.skipped_at or self.paused_at(at) is not None

    def natural(self, at: datetime) -> datetime:
        """The time this one is for: where it was moved from, when it is the moved one."""
        return self.moved_from if self.moved_from is not None and at == self.moved_to else at

    def place(self, at: datetime | None) -> datetime | None:
        """Where a time of the routine runs: where it was moved to, when it is the moved one."""
        return self.moved_to if at is not None and at == self.moved_from else at

    def following(self, routine: Routine, at: datetime) -> datetime | None:
        """The routine's time after this one, where it runs; None when it has none."""
        natural = self.natural(at)
        following = self.place(routine.next_time(natural))
        return None if following is None or following <= natural else following

    def walk(self, routine: Routine, at: datetime | None, until: datetime) -> datetime | None:
        """The first time from `at` on that nothing holds, or the first after `until`; None when it has none."""
        for _ in range(_MOST_TIMES):
            if at is None or at > until or not self.held(at):
                break
            at = self.following(routine, at)
        return at

    def next_shown(self, routine: Routine, due_at: datetime) -> datetime | None:
        """When it runs next, from its wake: past what holds it; None while paused until resumed."""
        if (pause := self.paused_at(due_at)) is not None and pause.until is None:
            return None
        return self.walk(routine, due_at, datetime.max.replace(tzinfo=due_at.tzinfo))


def pause_of(paused: bool | None, until: datetime | None) -> Pause:  # noqa: FBT001 - a row's two columns
    return Pause(paused=bool(paused), until=until)


def _holds_query():  # noqa: ANN202 - a select of several columns
    return select(
        RoutineRow.id,
        RoutineRow.paused,
        RoutineRow.paused_until,
        Space.paused,
        Space.paused_until,
        RoutineRow.skipped_at,
        RoutineRow.moved_from,
        RoutineRow.moved_to,
        RoutineRow.name,
    ).outerjoin(Space, Space.id == RoutineRow.space_id)


async def _time_off(session: AsyncSession) -> Mapping[str, tuple[Span, ...]]:
    from jess.commands.routines.away import held_by_time_off  # noqa: PLC0415 - the routines use the time engine

    return await held_by_time_off(session, clock.now())


def _holds(row: tuple, time_off: Mapping[str, tuple[Span, ...]]) -> Holds:
    _, paused, until, space_paused, space_until, skipped_at, moved_from, moved_to, name = row
    return Holds(
        own=pause_of(paused, until),
        space=pause_of(space_paused, space_until),
        skipped_at=skipped_at,
        moved_from=moved_from,
        moved_to=moved_to,
        time_off=time_off.get(name, ()),
    )


async def routine_holds(session: AsyncSession) -> dict[UUID, Holds]:
    """What holds each routine that is on, by its row's id."""
    time_off = await _time_off(session)
    return {row[0]: _holds(tuple(row), time_off) for row in (await session.execute(_holds_query())).all()}


async def holds_of(session: AsyncSession, routine_id: UUID) -> Holds:
    row = (await session.execute(_holds_query().where(RoutineRow.id == routine_id))).one()
    return _holds(tuple(row), await _time_off(session))


async def pass_held_routines(session: AsyncSession, now: datetime, limit: int) -> None:
    """Move each due wake that a pause, your time off or a skip holds to the routine's first time nothing holds: none runs."""
    time_off = await _time_off(session)
    statement = (
        select(Wake.id, Wake.due_at, *_holds_query().selected_columns)
        .join(RoutineRow, RoutineRow.id == Wake.routine_id)
        .outerjoin(Space, Space.id == RoutineRow.space_id)
        .where(
            Wake.run_id.is_(None),
            Wake.due_at <= now,
            # Run now runs it all the same: its wake is due at the moment you asked
            or_(RoutineRow.run_now_at.is_(None), RoutineRow.run_now_at != Wake.due_at),
            or_(
                RoutineRow.skipped_at == Wake.due_at,
                RoutineRow.name.in_(time_off),
                pause_covers(RoutineRow.paused, RoutineRow.paused_until, now),
                pause_covers(Space.paused, Space.paused_until, now),
                # A pause that ended while Jess was offline still holds the times it covered
                and_(RoutineRow.paused, RoutineRow.paused_until > Wake.due_at),
                and_(Space.paused, Space.paused_until > Wake.due_at),
            ),
        )
        .order_by(Wake.due_at)
        .limit(limit)
        .with_for_update(of=Wake, skip_locked=True)
    )
    for row in (await session.execute(statement)).all():
        wake_id, due_at, *columns = tuple(row)
        routine = await routine_named(session, columns[-1])
        holds = _holds(tuple(columns), time_off)
        if routine is None or not holds.held(due_at):
            continue  # its run says what is missing; a pause that ended lets it run
        moved_to = holds.walk(routine, due_at, now)
        if moved_to is not None:
            await session.execute(update(Wake).where(Wake.id == wake_id).values(due_at=moved_to))
        else:
            await session.execute(delete(Wake).where(Wake.id == wake_id))
