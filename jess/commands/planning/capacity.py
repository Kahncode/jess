"""
What you usually get done, as limits for the solver (tech §3.9): each day's, and those of a mode or a window under it.

Each gives way as a rule of yours "when possible" does. None comes from a rule of yours, so a plan never says that one
was broken, nor offers an exception to it. With nothing learned there is none.
"""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode
from jess.commands.pace.amounts import Amount
from jess.commands.pace.limits import daily_limit
from jess.commands.pace.ratios import Ratios
from jess.commands.pace.reading import less_buffer, read_amounts, read_ratios
from jess.commands.planning.tasks import Wanted
from jess.commands.scheduling import spans
from jess.commands.scheduling.can_happen import Book, read_book
from jess.commands.scheduling.inheritance import read_hours_rules
from jess.commands.scheduling.rules import list_rules
from jess.commands.series.rules import comes_at
from jess.providers.events import Period
from jess.solver.types import Limit, Span, Strength

_DAY = timedelta(days=1)
# The solver's limits keep their ids from one reading to the next: equal readings are how a plan is known to be right
_IDS = UUID("6f0c9a52-5a0e-4c0e-9a5b-3b1f2b7a9d11")


def _limit(name: str, where: Sequence[Span], minutes: int, tasks: frozenset[UUID] | None, *, meetings: bool) -> Limit:
    return Limit(
        id=uuid.uuid5(_IDS, name),
        strength=Strength.WHEN_POSSIBLE,
        tasks=tasks,
        spans=tuple(where),
        minutes=minutes,
        counts_meetings=meetings,
    )


async def read_capacity(
    session: AsyncSession, every: Mapping[UUID, Wanted], days: Sequence[date], zone: ZoneInfo
) -> tuple[Limit, ...]:
    """For the days planned. Only what says less than the daily limit, and than the day it is in."""
    if (limit := daily_limit(await list_rules(session))) is None:
        return ()
    ratios, amounts = await read_ratios(session), await read_amounts(session, limit)
    whole = {day: Span(starts_at=comes_at(day, None, zone), ends_at=comes_at(day + _DAY, None, zone)) for day in days}
    planned = {day: less_buffer(amounts.weekdays.get(day.weekday(), amounts.day).minutes, ratios) for day in days}
    by_minutes: dict[int, list[Span]] = defaultdict(list)
    for day, minutes in planned.items():
        if minutes < limit:
            by_minutes[minutes].append(whole[day])
    found = [_limit(f"day {m}", where, m, None, meetings=True) for m, where in by_minutes.items()]

    def holding_more(minutes: int) -> list[Span]:
        return [whole[day] for day, most in planned.items() if minutes < most]

    for mode, minutes in _less_buffer(amounts.modes, ratios).items():
        tasks = frozenset(each.id for each in every.values() if each.mode is mode)
        if tasks and (where := holding_more(minutes)):
            found.append(_limit(f"mode {mode}", where, minutes, tasks, meetings=False))
    windows = {window: m for window, m in _less_buffer(amounts.windows, ratios).items() if holding_more(m)}
    if windows:
        period = Period(starts_at=whole[days[0]].starts_at, ends_at=whole[days[-1]].ends_at)
        book = await read_book(session, period, await read_hours_rules(session), [])
        for window, minutes in windows.items():
            if where := _each_day(book, window, holding_more(minutes)):
                found.append(_limit(f"window {window}", where, minutes, None, meetings=False))
    return tuple(found)


def _less_buffer[K: (Mode, UUID)](amounts: Mapping[K, Amount], ratios: Ratios) -> dict[K, int]:
    return {key: less_buffer(each.minutes, ratios) for key, each in amounts.items()}


def _each_day(book: Book, window: UUID, days: Sequence[Span]) -> list[Span]:
    """From its first hour to its last: a day has one limit, whatever is between its hours."""
    if window not in book.windows:
        return []
    found = []
    for day in days:
        hours = spans.meeting(book.asked.windows((window,)), (spans.Span(day.starts_at, day.ends_at),))
        if hours:
            found.append(Span(starts_at=hours[0].starts_at, ends_at=hours[-1].ends_at))
    return found
