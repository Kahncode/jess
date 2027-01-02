"""
What happened, kept as rows (tech §3.8, §3.9): the finished tasks, and where the time of each past day went.

The last two weeks are written anew each night, so what you say, undo or move a little later still counts. A day your
calendars don't tell stays as it was kept before.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import delete, exists, insert, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.calendars.busy import covered_period
from jess.commands.items.common import Mode, Owner, Status, Took
from jess.commands.items.projects import nearest_project
from jess.commands.pace.happened import Finish, Happened, Task, Time, What, unfinished, what_happened
from jess.commands.scheduling.spans import Span, meeting, merged
from jess.commands.series.engine import OccurrenceStatus
from jess.commands.series.rules import comes_at
from jess.db.item_models import Item
from jess.db.pace_models import BlockChange, DayTime, FinishedTask
from jess.db.passed_models import PassedTime
from jess.db.planning_models import PlannedBlock
from jess.db.series_models import Occurrence, Series
from jess.db.user import require_user

_DAY = timedelta(days=1)
_AGAIN = 14
type _Row = dict[str, Any]


async def keep_what_happened(session: AsyncSession, now: datetime, zone: ZoneInfo) -> None:
    first = now.astimezone(zone).date() - _AGAIN * _DAY
    since = comes_at(first, None, zone)
    finishes = await _finishes(session, since, now)
    times = await _times(session, since, now, {each.task.id for each in finishes})
    mine: dict[UUID, list[Time]] = defaultdict(list)
    for each in times:
        mine[each.item_id].append(each)
    happened = [what_happened(each, mine[each.task.id]) for each in finishes]
    user = {"user_id": await require_user(session)}
    await session.execute(delete(FinishedTask).where(FinishedTask.done_at >= since))
    await _write(session, FinishedTask, [user | each for each in await _finished_rows(session, happened, zone)])
    days = await _meetings(session, first, now, zone)
    others = unfinished(times, happened, await _tasks(session, mine.keys() - {each.task.id for each in finishes}))
    tasks = {each.task.id: each.task for each in finishes}
    tasks |= {each.id: each for each in await _tasks(session, {each.item_id for each, _ in others} - tasks.keys())}
    rows = [*_day_rows(happened, zone), *(_time_row(tasks[each.item_id], each, what, zone) for each, what in others)]
    await session.execute(delete(DayTime).where(DayTime.day.in_(days)))
    await _write(session, DayTime, [user | each for each in rows if each["day"] in days])
    known = [{"day": day, "what": What.MEETINGS, "minutes": minutes} for day, minutes in days.items()]
    off = await _days_off(session, days, zone)
    known += [{"day": day, "what": What.OFF, "minutes": 0} for day in off]
    await _write(session, DayTime, [user | each for each in known])


async def _write(session: AsyncSession, table: type[FinishedTask | DayTime], rows: Sequence[_Row]) -> None:
    if rows:
        await session.execute(insert(table), [{"id": uuid.uuid7()} | each for each in rows])


@dataclass
class _Projects:
    session: AsyncSession
    known: dict[UUID | None, UUID | None]

    async def task(self, row: Any) -> Task:  # noqa: ANN401 - some columns of an item
        if row.parent_id not in self.known:
            self.known[row.parent_id] = await nearest_project(self.session, row.parent_id)
        mode = Mode(row.mode) if row.mode else None
        return Task(row.id, mode, self.known[row.parent_id], row.estimate_min, row.splittable)


_COLUMNS = (Item.id, Item.parent_id, Item.mode, Item.estimate_min, Item.splittable)


async def _tasks(session: AsyncSession, ids: Collection[UUID]) -> list[Task]:
    """Those still to do, and those dropped, whose times that slipped did slip."""
    projects = _Projects(session, {})
    return [await projects.task(row) for row in await session.execute(select(*_COLUMNS).where(Item.id.in_(ids)))]


async def _finishes(session: AsyncSession, since: datetime, now: datetime) -> list[Finish]:
    """What you did, alone or together. Something with tasks under it took their time, not its own."""
    child, row = aliased(Item), Occurrence
    leaf = ~exists().where(child.parent_id == Item.id, child.status != Status.DROPPED)
    yours = Item.owner.in_((Owner.YOU, Owner.TOGETHER)), leaf
    once = ~exists().where(Series.item_id == Item.id)
    done = select(*_COLUMNS, Item.done_at, Item.took).where(Item.status == Status.DONE, *yours, once)
    done = done.where(Item.done_at >= since, Item.done_at <= now).order_by(Item.done_at, Item.id)
    projects = _Projects(session, {})
    found = [
        Finish(await projects.task(each), each.done_at, took=Took(each.took) if each.took else None)
        for each in await session.execute(done)
    ]
    here = select(Series.item_id).join(row, row.series_id == Series.id).where(row.done_at >= since, row.done_at <= now)
    times = (
        select(*_COLUMNS, row.done_at)
        .join(Series, Series.item_id == Item.id)
        .join(row, row.series_id == Series.id)
        .where(Item.id.in_(here), *yours, row.status == OccurrenceStatus.DONE, row.done_at <= now)
        .order_by(row.done_at, row.id)
    )
    before: dict[UUID, datetime] = {}
    for each in await session.execute(times):
        if each.done_at >= since:
            found.append(Finish(await projects.task(each), each.done_at, before.get(each.id)))
        before[each.id] = each.done_at
    return found


async def _times(session: AsyncSession, since: datetime, now: datetime, ids: Collection[UUID]) -> list[Time]:
    """The planned times since then that are over, and every one of these tasks. One that slipped may have moved since."""
    found: dict[tuple[UUID, datetime], Time] = {}
    block, passed = PlannedBlock, PassedTime
    planned = select(block.id, block.item_id, block.starts_at, block.ends_at).where(
        block.kind == "work", or_(block.item_id.in_(ids), block.starts_at >= since), block.starts_at <= now
    )
    for each in await session.execute(planned):
        if each.ends_at <= now or each.item_id in ids:
            found[each.id, each.starts_at] = Time(*each)
    slipped = select(passed.block_id, passed.item_id, passed.starts_at, passed.ends_at, passed.event_there)
    slipped = slipped.where(or_(passed.item_id.in_(ids), passed.starts_at >= since))
    for block_id, item_id, starts_at, ends_at, event_there in await session.execute(slipped):
        what = What.EVENT if event_there else What.SLIPPED
        found[block_id, starts_at] = Time(block_id, item_id, starts_at, ends_at, what)
    return sorted(found.values(), key=lambda each: (each.starts_at, each.block_id))


async def _finished_rows(session: AsyncSession, happened: Sequence[Happened], zone: ZoneInfo) -> list[_Row]:
    change = BlockChange
    changes: dict[UUID, list[tuple[datetime, str]]] = defaultdict(list)
    ids = {each.finish.task.id for each in happened}
    for item_id, at, kind in await session.execute(
        select(change.item_id, change.at, change.kind).where(change.item_id.in_(ids))
    ):
        changes[item_id].append((at, kind))
    return [_finished_row(each, changes[each.finish.task.id], zone) for each in happened]


def _finished_row(happened: Happened, changes: Iterable[tuple[datetime, str]], zone: ZoneInfo) -> _Row:
    finish, task = happened.finish, happened.finish.task
    kinds = Counter(
        kind for at, kind in changes if at <= finish.done_at and (finish.after is None or at > finish.after)
    )
    events = sum(each.slipped is What.EVENT for each in happened.slipped)
    return {
        "item_id": task.id,
        "done_at": finish.done_at,
        "day": happened.at.astimezone(zone).date(),
        "mode": task.mode,
        "project_id": task.project_id,
        "said_min": task.said,
        "planned_min": happened.planned,
        "spent_min": happened.spent,
        "took": finish.took,
        "moved": kinds["moved"],
        "resized": kinds["longer"] + kinds["shorter"],
        "split": kinds["split"],
        "slipped": len(happened.slipped) - events,
        "event_there": events,
    }


def _day_rows(happened: Iterable[Happened], zone: ZoneInfo) -> list[_Row]:
    found = []
    for each in happened:
        task = each.finish.task
        found += [_time_row(task, time, What.DONE, zone, each.share(time)) for time in each.worked]
        found += [_time_row(task, time, time.slipped or What.SLIPPED, zone) for time in each.slipped]
        if not each.worked and task.said is not None:
            day = each.finish.done_at.astimezone(zone).date()
            found.append(_row(task, day, What.DONE, task.said, task.said))
    return found


def _time_row(task: Task, time: Time, what: What, zone: ZoneInfo, said: int | None = None) -> _Row:
    row = _row(task, time.starts_at.astimezone(zone).date(), what, time.minutes, said)
    return row | {"starts_at": time.starts_at, "ends_at": time.ends_at}


def _row(task: Task, day: date, what: What, minutes: int, said: int | None) -> _Row:
    of = {"item_id": task.id, "mode": task.mode, "project_id": task.project_id}
    return of | {"day": day, "what": what, "minutes": minutes, "said_min": said, "starts_at": None, "ends_at": None}


async def _meetings(session: AsyncSession, first: date, now: datetime, zone: ZoneInfo) -> dict[date, int]:
    """The minutes of each whole day since then that your calendars tell, two at once counted once."""
    from jess.commands.planning.result import RefusedError  # noqa: PLC0415 - planning reads what is learned here
    from jess.commands.planning.taken import for_every_space, taken_time  # noqa: PLC0415

    today, covers = now.astimezone(zone).date(), await covered_period(session)
    days = {first + index * _DAY: Span(*_whole(first + index * _DAY, zone)) for index in range((today - first).days)}
    days = {d: each for d, each in days.items() if covers and covers.starts_at <= each[0] and each[1] <= covers.ends_at}
    if not days:
        return {}
    try:
        busy = await taken_time(session, min(days.values())[0], max(days.values())[1])
    except RefusedError:
        return {}
    # Time off is no meeting, whatever kind of event says it
    busy = [each for each in for_every_space(busy) if not each.out_of_office]
    meetings = merged(Span(each.starts_at, each.ends_at) for each in busy)
    return {
        day: round(sum((end - start).total_seconds() for start, end in meeting(meetings, (whole,))) / 60)
        for day, whole in days.items()
    }


async def _days_off(session: AsyncSession, days: Collection[date], zone: ZoneInfo) -> set[date]:
    """Those a space was off in, for time off or a public holiday. Kept, as a calendar's copy forgets what is past."""
    from jess.commands.time_off.off import off_times  # noqa: PLC0415 - time off changes the plan, which reads this

    if not days:
        return set()
    wholes = {day: Span(*_whole(day, zone)) for day in days}
    off = await off_times(session, Span(wholes[min(days)].starts_at, wholes[max(days)].ends_at), zone)
    return {day for day, whole in wholes.items() if off.within(whole)}


def _whole(day: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    return comes_at(day, None, zone), comes_at(day + _DAY, None, zone)
