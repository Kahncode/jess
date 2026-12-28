"""
What stays when a series is set again (features §3, tech §3.2), and which of its new times each kept one stands for.

An occurrence is told apart by the day and time its series gave it. The ones that came, or were done, skipped or moved
before now, stay when the series' times change. One of today or later whose time the series no longer has stands for the
first new time of its day that the series didn't have: with 09:00 changed to 18:00 at noon, today's 09:00 is not asked
for a second time at 18:00. Its row then carries that time, so every later pass knows it.
"""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from datetime import date, datetime, time
from itertools import islice
from zoneinfo import ZoneInfo

from sqlalchemy import not_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.series.engine import OccurrenceStatus, open_after, passed
from jess.commands.series.rules import Slot, slots
from jess.db.series_models import Occurrence, Series


async def stand_for(
    session: AsyncSession, series: Series, times: Sequence[time], zone: ZoneInfo, now: datetime
) -> dict[Slot, Occurrence]:
    """The kept occurrences of today and later by the slot each stands for, once the series comes at `times`."""
    query = select(Occurrence).where(
        Occurrence.series_id == series.id,
        not_(open_after(series.id, now)),
        Occurrence.scheduled_on >= now.astimezone(zone).date(),
    )
    query = query.order_by(Occurrence.scheduled_on, Occurrence.scheduled_time.nulls_first(), Occurrence.id)
    kept: dict[date, list[Occurrence]] = defaultdict(list)
    for occurrence in await session.scalars(query.execution_options(populate_existing=True)):
        kept[occurrence.scheduled_on].append(occurrence)
    had, coming = _of_a_day(series.times), _of_a_day(times)
    found: dict[Slot, Occurrence] = {}
    for day, occurrences in kept.items():
        taken = {each.scheduled_time for each in occurrences}
        free = iter([at for at in coming if at not in had and at not in taken])
        for each in occurrences:
            at = each.scheduled_time if each.scheduled_time in coming else next(free, each.scheduled_time)
            found[day, at] = each
    return found


def _of_a_day(times: Sequence[time]) -> Sequence[time | None]:
    return times or (None,)


async def keep(session: AsyncSession, series: Series, times: Sequence[time], zone: ZoneInfo, now: datetime) -> None:
    """Before the series' times change: write on each kept occurrence the time it now stands for."""
    for (_, at), occurrence in (await stand_for(session, series, times, zone, now)).items():
        if at != occurrence.scheduled_time:
            await session.execute(update(Occurrence).where(Occurrence.id == occurrence.id).values(scheduled_time=at))


def ahead(  # noqa: PLR0913, PLR0917 - a schedule, and what is known of it
    rule: str,
    starts_on: date,
    times: Sequence[time],
    kept: dict[Slot, Occurrence],
    zone: ZoneInfo,
    now: datetime,
    count: int,
) -> list[Slot]:
    """The next times a schedule comes: those it would create, and today's with no time, still open."""

    def coming() -> Iterator[Slot]:
        for slot in slots(rule, starts_on, times):
            if (occurrence := kept.get(slot)) is None:
                if not passed(slot, zone, now):
                    yield slot
            elif (
                occurrence.status == OccurrenceStatus.OPEN
                and occurrence.due_time is None
                and occurrence.due_on == occurrence.scheduled_on
            ):
                yield occurrence.due_on, None

    return list(islice(coming(), count))
