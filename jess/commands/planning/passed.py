"""
What slipped (features §12): a planned time that passed, its task not done; and how often a task was put off (D159).

A task that still has a time to come didn't slip. One that can be split did only once all its time passed: until then
the time of its past blocks counts as done (`lengths`). A block on a day alone had no time to pass.

Each is kept once in `passed_times`, with what gave the task its new time. Put off counts those since the task was last
worked on, but for the ones an event took the place of, or a trip that the task waits out.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, or_, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of, touches
from jess.commands.decisions.views import DecisionState
from jess.commands.items.common import OPEN_STATUSES, Status, subtree
from jess.commands.layer import CHANGE_SET_SETTING, Actor
from jess.commands.planning.away import read_waits, until_home
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.gathering import Horizon, task_block
from jess.commands.planning.settled import IN_THE_WAY
from jess.commands.planning.sources import as_found, read_blocks
from jess.commands.planning.tasks import Wanted, read_wanted
from jess.commands.series import clock
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow
from jess.db.item_models import Item, ItemEvent
from jess.db.models import Decision
from jess.db.passed_models import PassedTime
from jess.db.planning_models import PlannedBlock
from jess.db.series_models import Occurrence, Series
from jess.db.user import require_user
from jess.providers.events import Period, Reply

# One put off this often isn't given another date by itself
MOST_TIMES = 3
# How far back a time that passed is looked for: a week without any window has no evening to look on
_LOOKS_BACK = timedelta(days=7)


@dataclass(frozen=True)
class Passed:
    item_id: UUID
    title: str
    block_id: UUID
    day: date
    starts_at: datetime
    ends_at: datetime
    event_there: bool


@dataclass(frozen=True)
class PutOff:
    """The times since the task was last worked on that count, the first one first."""

    since: datetime | None
    times: tuple[datetime, ...]


async def find_slipped(session: AsyncSession, now: datetime) -> list[Passed]:
    """Those not kept yet, by when they were. Raises `NoTimeZoneError` without a time zone."""
    horizon = await Horizon.read(session, now)
    tasks = await read_wanted(session, horizon.first, horizon.weeks, horizon.zone)
    wanted = await until_home(session, tasks, now)
    today = now.astimezone(horizon.zone).date()
    blocks: dict[UUID, list[BlockNow]] = defaultdict(list)
    for block in await read_blocks(session, wanted, horizon.starts_at, today):
        if block.item_id in wanted and block.kind == "work":
            blocks[block.item_id].append(block)
    found = [last for each, mine in blocks.items() if (last := _slipped(wanted[each], mine, now, today)) is not None]
    kept = await _kept(session, found)
    return [
        await _passed(session, block, wanted[block.item_id].title)
        for block in sorted(found, key=lambda each: (task_block(each).starts_at, each.id))
        if (block.id, block.starts_at) not in kept
    ]


def _slipped(wanted: Wanted, blocks: Sequence[BlockNow], now: datetime, today: date) -> BlockNow | None:
    """The last of its times, when that is what slipped."""
    if wanted.has_tasks or any(_to_come(each, now, today) for each in blocks):
        return None
    timed = [each for each in blocks if each.starts_at is not None]
    if not timed:
        return None
    last, times = timed[-1], [task_block(each) for each in timed]
    # It comes later: this was the time of one that is done, or you moved the task to another week
    comes_later = wanted.from_at is not None and wanted.from_at > times[-1].starts_at
    if comes_later or times[-1].ends_at <= now - _LOOKS_BACK:
        return None
    if wanted.splittable and not wanted.repeats:
        planned = sum((each.ends_at - each.starts_at for each in times), timedelta())
        # What was learned since it was planned doesn't keep it from slipping
        if planned < timedelta(minutes=min(wanted.estimate or 0, wanted.length or 0)):
            return None
    return last


def _to_come(block: BlockNow, now: datetime, today: date) -> bool:
    return block.on_date >= today if block.on_date is not None else block.ends_at is not None and block.ends_at > now


async def _kept(session: AsyncSession, blocks: Iterable[BlockNow]) -> set[tuple[UUID, datetime]]:
    row = PassedTime
    these = tuple_(row.block_id, row.starts_at).in_([(each.id, each.starts_at) for each in blocks])
    return {(block_id, at) for block_id, at in await session.execute(select(row.block_id, row.starts_at).where(these))}


async def _passed(session: AsyncSession, block: BlockNow, title: str) -> Passed:
    at = task_block(block)
    there = await events_over(session, [Period(starts_at=at.starts_at, ends_at=at.ends_at)])
    waited = any(
        item_id == block.item_id and during.starts_at < at.ends_at and at.starts_at < during.ends_at
        for item_id, during in await read_waits(session)
    )
    day = at.starts_at.astimezone(await zone_or_utc(session)).date()
    return Passed(block.item_id, title, block.id, day, at.starts_at, at.ends_at, bool(there) or waited)


async def events_over(session: AsyncSession, times: Sequence[Period]) -> list[str]:
    """The titles of what keeps you busy at these times, by when it starts: maybe someone else's words."""
    row, zone = CalendarEventRow, await zone_or_utc(session)
    mine = or_(row.reply.is_(None), row.reply != Reply.DECLINED)
    here = or_(*(touches(each, zone) for each in times))
    query = select(row).where(here, row.busy, ~row.made_by_jess, mine).order_by(row.id)
    events = sorted((await session.execute(query)).scalars(), key=lambda each: times_of(each, zone))
    return list(dict.fromkeys(each.title for each in events))


async def keep_passed(session: AsyncSession, passed: Iterable[Passed], change_set_id: UUID | None = None) -> None:
    """Once each. `change_set_id`: what gave them their new time."""
    user_id = await require_user(session)
    for each in passed:
        values = {name: getattr(each, name) for name in ("item_id", "block_id", "day", "starts_at", "ends_at")}
        values |= {"id": uuid.uuid7(), "user_id": user_id, "event_there": each.event_there}
        new = insert(PassedTime).values(**values, change_set_id=change_set_id)
        await session.execute(new.on_conflict_do_nothing())


async def keep_moved_on(session: AsyncSession, block_id: UUID, to: datetime | None) -> None:
    """In a command of yours that moves a block, before it does: a time that passed, moved to one that comes, slipped."""
    now = clock.now()
    if to is None or to <= now:
        return
    row = PlannedBlock
    of = select(Item).join(row, row.item_id == Item.id).where(row.id == block_id, Item.status.in_(OPEN_STATUSES))
    if (item := (await session.execute(of)).scalar_one_or_none()) is None:
        return
    block = (await session.execute(select(row).where(row.id == block_id))).scalar_one()
    if block.starts_at is not None and block.ends_at is not None and block.ends_at <= now:
        await keep_passed(session, [await _passed(session, as_found(block), item.title)], await _under_way(session))


async def _under_way(session: AsyncSession) -> UUID:
    """The change set of the command that runs."""
    named = text("SELECT current_setting(:name)")
    return UUID((await session.execute(named, {"name": CHANGE_SET_SETTING})).scalar_one())


async def put_off(session: AsyncSession, item_id: UUID) -> PutOff:
    since = await _worked_on(session, item_id)
    row = PassedTime
    query = select(row.starts_at).where(row.item_id == item_id, ~row.event_there).order_by(row.starts_at)
    if since is not None:
        query = query.where(row.ends_at > since)
    return PutOff(since, tuple((await session.execute(query)).scalars()))


async def often_put_off(session: AsyncSession) -> list[UUID]:
    """The open tasks that were put off as often as a question takes, since they were last worked on."""
    row = PassedTime
    often = (
        select(row.item_id)
        .join(Item, Item.id == row.item_id)
        .where(~row.event_there, Item.status.in_(OPEN_STATUSES))
        .group_by(row.item_id)
        .having(func.count() >= MOST_TIMES)
        .order_by(row.item_id)
    )
    ids = (await session.execute(often)).scalars().all()
    return [each for each in ids if len((await put_off(session, each)).times) >= MOST_TIMES]


async def _worked_on(session: AsyncSession, item_id: UUID) -> datetime | None:
    """When you last got further with it: started it, noted something, did a step or one of its times, or said what is in the way."""
    log, step, time = ItemEvent, Item, Occurrence
    yours = and_(log.actor == Actor.YOU, or_(log.kind == "note", log.to_status == Status.IN_PROGRESS))
    asked = Decision.matter_key == f"{IN_THE_WAY}{item_id}", Decision.state == DecisionState.ANSWERED
    queries = (
        select(func.max(log.created_at)).where(log.item_id == item_id, yours),
        select(func.max(step.done_at)).where(
            step.id.in_(subtree(item_id)), step.id != item_id, step.status == Status.DONE
        ),
        select(func.max(time.done_at)).join(Series, Series.id == time.series_id).where(Series.item_id == item_id),
        select(func.max(Decision.answered_at)).where(*asked),
    )
    found = [(await session.execute(query)).scalar_one() for query in queries]
    return max((each for each in found if each is not None), default=None)
