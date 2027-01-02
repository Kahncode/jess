"""
Learning each night from what happened (tech §3.8, §3.9): first it is kept, then the ratios and the amounts are made anew.

Days that say nothing of the others are left out: those a space was off, as `keeping` noted, and those another part gives
(`leave_out`).
"""

import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable, Collection, Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.items.common import Mode, Took
from jess.commands.pace.amounts import Amount, Amounts, DaySeen, Piece, learn_amounts
from jess.commands.pace.happened import What
from jess.commands.pace.keeping import keep_what_happened
from jess.commands.pace.limits import break_share, daily_limit
from jess.commands.pace.ratios import Finished, Learned, Ratios, corrected, learn_ratios
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.scheduling.can_happen import Book, read_book
from jess.commands.scheduling.inheritance import read_hours_rules
from jess.commands.scheduling.rules import list_rules
from jess.commands.scheduling.spans import Span, meeting
from jess.commands.series import clock
from jess.commands.series.rules import comes_at
from jess.commands.zones import NoTimeZoneError, current_zone
from jess.db.pace_models import DayTime, FinishedTask, LearnedCapacity, LearnedRatio
from jess.db.user import require_user
from jess.providers.events import Period

# Before the daily check, which plans with it
AT = time(3, 30, tzinfo=UTC)
_DAY = timedelta(days=1)
# What is older counts for almost nothing
_LOOKS_BACK = 365 * _DAY

type DaysOff = Callable[[AsyncSession, date, date], Awaitable[Collection[date]]]
_LEFT_OUT: list[DaysOff] = []


def leave_out(days: DaysOff) -> DaysOff:
    """Days nothing is learned from, by their first and last: registered at import, asked each night."""
    _LEFT_OUT.append(days)
    return days


async def learn(session: AsyncSession, now: datetime) -> None:
    """Raises `NoTimeZoneError` without a time zone."""
    zone = await current_zone(session)
    await keep_what_happened(session, now, zone)
    today = now.astimezone(zone).date()
    first = today - _LOOKS_BACK
    off = select(DayTime.day).where(DayTime.what == What.OFF, DayTime.day >= first)
    left_out = set((await session.execute(off)).scalars())
    left_out |= {day for days in _LEFT_OUT for day in await days(session, first, today)}
    ratios = learn_ratios([each for each in await _finished(session, first) if each.day not in left_out], today)
    amounts = await _amounts(session, ratios, today, zone, left_out)
    user = {"user_id": await require_user(session)}
    for table, rows in ((LearnedRatio, _ratio_rows(ratios)), (LearnedCapacity, _amount_rows(amounts))):
        await session.execute(delete(table))
        if rows:
            await session.execute(insert(table), [{"id": uuid.uuid7()} | user | each for each in rows])


async def _finished(session: AsyncSession, first: date) -> list[Finished]:
    row = FinishedTask
    return [
        Finished(
            day=each.day,
            mode=Mode(each.mode) if each.mode else None,
            project_id=each.project_id,
            said=each.said_min,
            planned=each.planned_min,
            spent=each.spent_min,
            took=Took(each.took) if each.took else None,
            resized=each.resized > 0,
        )
        for each in (await session.execute(select(row).where(row.day >= first).order_by(row.id))).scalars()
    ]


async def _amounts(
    session: AsyncSession, ratios: Ratios, today: date, zone: ZoneInfo, left_out: Collection[date]
) -> Amounts | None:
    """None without a daily limit: there is nothing to start from, and you want none."""
    rules = await list_rules(session)
    if (limit := daily_limit(rules)) is None:
        return None
    row = DayTime
    query = select(row).where(row.day >= today - _LOOKS_BACK, row.day.not_in(left_out)).order_by(row.day, row.id)
    days: dict[date, list[DayTime]] = defaultdict(list)
    for each in (await session.execute(query)).scalars():
        days[each.day].append(each)
    first = min(days, default=today)
    period = Period(starts_at=comes_at(first, None, zone), ends_at=comes_at(today + _DAY, None, zone))
    book = await read_book(session, period, await read_hours_rules(session), [])
    seen = [_day_seen(day, rows, ratios, book) for day, rows in days.items()]
    return learn_amounts(seen, limit, break_share(rules), _longest(book), today)


def _day_seen(day: date, rows: Collection[DayTime], ratios: Ratios, book: Book) -> DaySeen:
    meetings = sum(each.minutes for each in rows if each.what == What.MEETINGS)
    return DaySeen(
        day, meetings, tuple(_piece(each, ratios, book) for each in rows if each.what in (What.DONE, What.SLIPPED))
    )


def _piece(row: DayTime, ratios: Ratios, book: Book) -> Piece:
    mode = Mode(row.mode) if row.mode else None
    minutes = row.minutes if row.said_min is None else corrected(row.said_min, ratios.of(mode, row.project_id))
    windows: frozenset[UUID] = frozenset()
    if row.starts_at is not None and row.ends_at is not None:
        when = (Span(row.starts_at, row.ends_at),)
        windows = frozenset(each for each in book.windows if meeting(book.asked.windows((each,)), when))
    return Piece(minutes, row.what == What.DONE, mode, windows)


def _longest(book: Book) -> dict[UUID, int]:
    """The most minutes of each window in a day of its usual week."""
    found = {}
    for window in book.windows.values():
        days: dict[int, int] = defaultdict(int)
        for each in window.hours.weekly:
            ends = each.ends.hour * 60 + each.ends.minute or 24 * 60
            days[each.day] += ends - each.starts.hour * 60 - each.starts.minute
        found[window.id] = max(days.values(), default=0)
    return found


def _ratio_rows(ratios: Ratios) -> list[dict[str, Any]]:
    def row(of: str, learned: Learned, mode: Mode | None = None, project_id: UUID | None = None) -> dict[str, Any]:
        said = {"ratio": learned.ratio, "spread": learned.spread, "tasks": learned.tasks}
        return {"of": of, "mode": mode, "project_id": project_id} | said

    if not ratios.everything.tasks:
        return []
    return [
        row("everything", ratios.everything),
        *(row("mode", each, mode) for mode, each in ratios.modes.items()),
        *(row("project", each, mode, project) for (project, mode), each in ratios.projects.items()),
    ]


def _amount_rows(amounts: Amounts | None) -> list[dict[str, Any]]:
    def row(of: str, amount: Amount, **which: Any) -> dict[str, Any]:  # noqa: ANN401 - the key of each kind
        keys = {"weekday": None, "mode": None, "window_id": None}
        return {"of": of, "minutes": amount.minutes, "days": amount.days} | keys | which

    def each_of(of: str, key: str, found: Mapping[Any, Amount]) -> list[dict[str, Any]]:
        return [row(of, amount, **{key: which}) for which, amount in found.items()]

    if amounts is None or not amounts.day.days:
        return []
    return [
        row("day", amounts.day),
        *each_of("weekday", "weekday", amounts.weekdays),
        *each_of("mode", "mode", amounts.modes),
        *each_of("window", "window_id", amounts.windows),
    ]


def next_night(after: datetime) -> datetime:
    today = datetime.combine(after.astimezone(UTC).date(), AT)
    return today if today > after else today + _DAY


async def _script(session: AsyncSession) -> Outcome:
    try:
        await learn(session, clock.now())
    except NoTimeZoneError:
        return Outcome(result=RunResult.SILENT, output="No time zone is set yet, so the days can't be told apart")
    return Outcome(result=RunResult.SILENT, output="Learned from what was planned and what was done")


ROUTINE = register_routine(
    Routine(name="plan.learn", label="learning how long things take you", script=_script, next_time=next_night)
)


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """From your first replan on, as the daily check. Turned off afterwards, it stays off."""
    from jess.commands.planning.arriving import is_planning  # noqa: PLC0415 - planning reads what is learned here

    if await is_planning(session):
        await try_first(session, ROUTINE, now)
