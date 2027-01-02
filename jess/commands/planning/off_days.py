"""
Three days around a time off, as the planner would make them with these rules (features §7b): before, a typical one, back.

It is the planner itself, on your tasks and calendars, as if you had said yes: what is shown is what a replan then does.
Nothing is written. Time off further on is planned as of the day before it, without what is planned until then.
"""

import asyncio
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.own_rule import EventShown
from jess.commands.decisions.time_off import Hours, OffDay
from jess.commands.planning.gathering import Gathered, Horizon, gather
from jess.commands.planning.own_answers import answered
from jess.commands.planning.taken import taken_time
from jess.commands.planning.trips import with_travel
from jess.commands.scheduling import spans
from jess.commands.secrets.client import SecretsClient
from jess.commands.series.rules import comes_at
from jess.commands.time_off.fine import fine_during
from jess.commands.time_off.rules import TimeOffRules
from jess.db.calendar_models import CalendarEventRow
from jess.db.planning_models import PlannedBlock
from jess.jobs import Work
from jess.solver import Plan, solve

_DAY = timedelta(days=1)
type _Which = Literal["before", "typical", "back"]


@dataclass(frozen=True)
class Away:
    """When, and the rules it would have, by time off: the same for each space."""

    span: spans.Span
    ids: tuple[UUID, ...]
    rules: TimeOffRules


@dataclass(frozen=True)
class _Planned:
    gathered: Gathered
    plan: Plan


async def three_days(work: Work, client: SecretsClient, away: Away, now: datetime) -> list[OffDay]:
    """Those still to come. `RefusedError` when a calendar can't be read that far, or a rule of yours doesn't answer."""
    async with work.transaction() as session:
        horizon = await Horizon.read(session, now)
    zone, found, done, plans = horizon.zone, list[OffDay](), set[UUID](), list[_Planned]()
    for which, day in _days(away, now, zone):
        here = next((each for each in plans if day in each.gathered.horizon.days), None)
        if here is None:
            # These weeks as they are; later ones from that day on
            at = now if day in horizon.days else comes_at(day, None, zone)
            here = await _plan(work, client, away, at, now, done)
            plans.append(here)
            done |= {each.task_id for each in here.plan.blocks}
        async with work.transaction() as session:
            found.append(await _shown(session, which, day, here, away))
    return found


def _days(away: Away, now: datetime, zone: ZoneInfo) -> list[tuple[_Which, date]]:
    first = away.span.starts_at.astimezone(zone).date()
    last = (away.span.ends_at - timedelta(microseconds=1)).astimezone(zone).date()
    today = now.astimezone(zone).date()
    fine = fine_during(away.rules, away.span, zone)
    opened = {each.whole.starts_at.astimezone(zone).date() for each in fine.openings}
    left = [first + index * _DAY for index in range((last - first).days + 1) if first + index * _DAY >= today]
    # A whole day, and one on which something is fine, if there is any
    left.sort(key=lambda day: (day not in opened, comes_at(day, None, zone) < max(away.span.starts_at, now), day))
    every: list[tuple[_Which, date]] = [("before", first - _DAY)]
    every += [("typical", day) for day in left[:1]]
    every.append(("back", last + _DAY))
    return [each for each in every if each[1] >= today]


async def _plan(  # noqa: PLR0913, PLR0917 - the rules, as of when, and what is shown already
    work: Work, client: SecretsClient, away: Away, at: datetime, now: datetime, done: Iterable[UUID]
) -> _Planned:
    as_if = dict.fromkeys(away.ids, away.rules)

    async def read() -> Gathered:
        async with work.transaction() as session:
            return await _without(session, await gather(session, at, as_if=as_if), done, now, at)

    gathered = await answered(work, read, for_chat=True)
    async with work.transaction() as session:
        week = await with_travel(session, client, gathered.week, gathered.places)
    return _Planned(gathered, await asyncio.to_thread(solve, week))


async def _without(
    session: AsyncSession, gathered: Gathered, done: Iterable[UUID], now: datetime, at: datetime
) -> Gathered:
    """Without what has its time before then: shown already, or planned until that day."""
    if at == now:
        return gathered
    row = PlannedBlock
    query = select(row.item_id).where(row.starts_at >= now, row.starts_at < at)
    gone = {*done, *(await session.execute(query)).scalars()}
    left = [each for each in gathered.week.tasks if each.id not in gone]
    ids = {each.id for each in left}
    tasks = tuple(
        each.model_copy(
            update={"waits_for": each.waits_for & ids, "part_of": each.part_of if each.part_of in ids else None}
        )
        for each in left
    )
    current = tuple(each for each in gathered.week.current if each.task_id in ids)
    return replace(gathered, week=gathered.week.model_copy(update={"tasks": tasks, "current": current}))


async def _shown(session: AsyncSession, which: _Which, day: date, here: _Planned, away: Away) -> OffDay:
    zone = here.gathered.horizon.zone
    whole = spans.Span(comes_at(day, None, zone), comes_at(day + _DAY, None, zone))
    busy = [each for each in await taken_time(session, *whole) if not each.time_off]
    titles = await _titles(session, {one for each in busy for one in each.event_ids})
    off = spans.meeting((away.span,), (whole,))
    fine = fine_during(away.rules, away.span, zone)
    opened = spans.meeting(spans.merged(span for each in fine.openings for span in each.spans), (whole,))
    return OffDay(
        which=which,
        day=day,
        events=[
            EventShown(
                starts_at=each.starts_at,
                ends_at=each.ends_at,
                title=next((titles[one] for one in each.event_ids if one in titles), ""),
            )
            for each in busy
        ],
        planned=[
            EventShown(starts_at=each.starts_at, ends_at=each.ends_at, title=here.gathered.titles.get(each.task_id, ""))
            for each in here.plan.blocks
            if whole.starts_at <= each.starts_at < whole.ends_at
        ],
        closed=_hours(spans.without(off, opened)),
        open=_hours(opened),
    )


async def _titles(session: AsyncSession, ids: Iterable[UUID]) -> Mapping[UUID, str]:
    row = CalendarEventRow
    return dict((await session.execute(select(row.id, row.title).where(row.id.in_(ids)))).all())


def _hours(found: Iterable[spans.Span]) -> list[Hours]:
    return [Hours(starts_at=each.starts_at, ends_at=each.ends_at) for each in found]
