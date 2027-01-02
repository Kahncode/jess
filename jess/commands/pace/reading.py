"""What was learned the night before (tech §3.8, §3.9): how long things take you, and how much you get done."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode
from jess.commands.items.projects import nearest_project
from jess.commands.pace.amounts import Amount, Amounts
from jess.commands.pace.limits import daily_limit
from jess.commands.pace.ratios import Learned, Ratios, corrected
from jess.commands.scheduling.rules import list_rules
from jess.db.item_models import Item
from jess.db.pace_models import LearnedCapacity, LearnedRatio


async def read_ratios(session: AsyncSession) -> Ratios:
    row, everything = LearnedRatio, Learned()
    modes: dict[Mode, Learned] = {}
    projects: dict[tuple[UUID, Mode | None], Learned] = {}
    for each in (await session.execute(select(row).order_by(row.id))).scalars():
        learned, mode = Learned(each.ratio, each.spread, each.tasks), Mode(each.mode) if each.mode else None
        if each.project_id is not None:
            projects[each.project_id, mode] = learned
        elif mode is not None:
            modes[mode] = learned
        else:
            everything = learned
    return Ratios(everything, modes, projects)


async def planned_length(session: AsyncSession, item: Item) -> int | None:
    """How long a plan makes it. None: nothing was said."""
    if item.estimate_min is None:
        return None
    ratios = await read_ratios(session)
    project_id = await nearest_project(session, item.parent_id)
    return corrected(item.estimate_min, ratios.of(Mode(item.mode) if item.mode else None, project_id))


async def read_amounts(session: AsyncSession, limit: int) -> Amounts:
    """Never over the limit as it is now."""
    row, day = LearnedCapacity, Amount(limit)
    found: dict[str, dict[object, Amount]] = {"weekday": {}, "mode": {}, "window": {}}
    for each in (await session.execute(select(row).order_by(row.id))).scalars():
        amount = Amount(min(each.minutes, limit), each.days)
        if each.of == "day":
            day = amount
        else:
            found[each.of][each.weekday if each.of == "weekday" else each.mode or each.window_id] = amount
    return Amounts(
        day,
        {weekday: each for weekday, each in found["weekday"].items() if isinstance(weekday, int)},
        {Mode(mode): each for mode, each in found["mode"].items()},
        {window: each for window, each in found["window"].items() if isinstance(window, UUID)},
    )


class LearnedLength(BaseModel):
    """How long things take against what was said: 1.5 is half as long again. A project has one for each mode."""

    of: Literal["everything", "mode", "project"]
    mode: Mode | None = None
    project_id: UUID | None = None
    ratio: float
    # How many finished tasks it rests on
    tasks: int


class UsualAmount(BaseModel):
    """What gets done of it in a day."""

    minutes: int
    # How many days it rests on
    days: int


class UsualWeekday(UsualAmount):
    # 0 is Monday
    weekday: int


class UsualMode(UsualAmount):
    mode: Mode


class UsualWindow(UsualAmount):
    window_id: UUID


class UsualDay(UsualAmount):
    """With its meetings and breaks, as the daily limit counts them. It starts at that limit, and is never over it."""

    # What a day is planned up to: less what is left free for lengths that are off
    planned_minutes: int
    weekdays: list[UsualWeekday]
    # Tasks alone, without meetings or breaks
    modes: list[UsualMode]
    windows: list[UsualWindow]


class LearnedPace(BaseModel):
    # None: no rule limits your day, so none is learned
    usual_day: UsualDay | None
    lengths: list[LearnedLength]


async def read_pace(session: AsyncSession) -> LearnedPace:
    ratios, limit = await read_ratios(session), daily_limit(await list_rules(session))
    lengths = [_length("everything", ratios.everything)]
    lengths += [_length("mode", each, mode) for mode, each in ratios.modes.items()]
    lengths += [_length("project", each, mode, project) for (project, mode), each in ratios.projects.items()]
    if limit is None:
        return LearnedPace(usual_day=None, lengths=lengths)
    amounts = await read_amounts(session, limit)
    day = UsualDay(
        minutes=amounts.day.minutes,
        days=amounts.day.days,
        planned_minutes=less_buffer(amounts.day.minutes, ratios),
        weekdays=[UsualWeekday(weekday=key, **vars(each)) for key, each in sorted(amounts.weekdays.items())],
        modes=[UsualMode(mode=key, **vars(each)) for key, each in amounts.modes.items()],
        windows=[UsualWindow(window_id=key, **vars(each)) for key, each in amounts.windows.items()],
    )
    return LearnedPace(usual_day=day, lengths=lengths)


def less_buffer(minutes: int, ratios: Ratios) -> int:
    """To five minutes, as blocks are placed. As it is while nothing was seen that is off."""
    return minutes if not ratios.buffer else max(5, int(minutes * (1 - ratios.buffer)) // 5 * 5)


def _length(
    of: Literal["everything", "mode", "project"],
    learned: Learned,
    mode: Mode | None = None,
    project_id: UUID | None = None,
) -> LearnedLength:
    return LearnedLength(of=of, mode=mode, project_id=project_id, ratio=round(learned.ratio, 3), tasks=learned.tasks)
