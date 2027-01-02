"""
The daily check (features §7): what is planned on something else, planned after its due date, or due with no time left.

It only asks: every move it finds is a card's. The routine queues the job, which waits for calendars and for the solver;
one that can't read a calendar tries again later the same day (`keeping`).
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.planning.arriving import is_planning
from jess.commands.planning.beside import Conflict
from jess.commands.planning.gathering import Gathered
from jess.commands.planning.in_time_off import or_in_time_off
from jess.commands.planning.late import for_late
from jess.commands.planning.offers import NoPlace, Offer, due_soon, for_conflicts, for_task
from jess.commands.planning.result import When
from jess.commands.planning.slipping import for_slipped
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.jobs import defer

# Early in the morning in Europe, before the day starts
AT = time(4, 30, tzinfo=UTC)


@dataclass(frozen=True)
class Asked:
    """What to look at: these conflicts, and these tasks, or every task due in the weeks planned (None)."""

    conflicts: tuple[Conflict, ...]
    tasks: frozenset[UUID] | None
    # Those that have a card already
    also: frozenset[UUID] = frozenset()
    # Of those, the ones that slipped, and when they were
    slipped: Mapping[UUID, When | None] = field(default_factory=dict)


def look_over(gathered: Gathered, asked: Asked) -> list[Offer | NoPlace]:
    """Pure, and slow: one search of the solver, or a few, for each thing that doesn't fit."""
    return list(_found(gathered, asked))


def _found(gathered: Gathered, asked: Asked) -> Iterator[Offer | NoPlace]:
    if (offer := for_conflicts(gathered, asked.conflicts)) is not None:
        yield offer
    tasks = asked.tasks
    if tasks is None:
        due = {each.id for each in gathered.week.tasks if due_soon(gathered, each.id)}
        tasks = (due | asked.also) & {each.id for each in gathered.week.tasks}
    for item_id in sorted(tasks):
        if item_id in asked.slipped:
            found = for_slipped(gathered, item_id, asked.slipped[item_id])
        else:
            found = for_late(gathered, item_id) or for_task(gathered, item_id)
        if (found := or_in_time_off(gathered, item_id, found)) is not None:
            yield found


def next_check(after: datetime) -> datetime:
    today = datetime.combine(after.astimezone(UTC).date(), AT)
    return today if today > after else today + timedelta(days=1)


async def _script(session: AsyncSession) -> Outcome:
    from jess.commands.planning.keeping import keep_up  # noqa: PLC0415 - it uses `look_over`

    await defer(session, keep_up, daily=True)
    return Outcome(result=RunResult.SILENT, output="Checking the plan for conflicts and due dates")


ROUTINE = register_routine(
    Routine(name="plan.check", label="the daily check of your plan", script=_script, next_time=next_check)
)


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """From your first replan on, with nobody asking for it. Turned off afterwards, it stays off."""
    if await is_planning(session):
        await try_first(session, ROUTINE, now)
