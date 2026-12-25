"""A block's place in the plan, as the Week shows it (features §7): why it is there, and where else it fits."""

import asyncio
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.commands import BlockNotFoundError
from jess.commands.calendars.markers import changes_marker
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.planning.beside import Hold, place_block
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.gathering import Gathered, gather, in_weeks, task_block
from jess.commands.planning.offers import all_blocks
from jess.commands.planning.result import RefusedError, When
from jess.commands.planning.rules import as_spans
from jess.commands.planning.runs import read_run
from jess.commands.scheduling import spans
from jess.commands.series.engine import NoTimeZoneError
from jess.commands.series.rules import comes_at
from jess.commands.travel.between import Way
from jess.db.item_models import Item, ItemLink
from jess.db.planning_models import PlannedBlock, TravelBlock
from jess.solver.types import Busy, Why

_FITS = 3
_DAY, _MINUTE = timedelta(days=1), timedelta(minutes=1)


class NextTo(BaseModel):
    """An open task it comes before or after, with the start of that one's next block."""

    item_id: UUID
    title: str
    starts_at: datetime | None


class BlockPlace(BaseModel):
    # None: you moved it, it was placed between two replans, or it isn't known
    why: Why | None
    # It ends after the task's due date
    late: bool
    # The open tasks that wait for it, then those it waits for
    needed_by: list[NextTo]
    after: list[NextTo]
    # Other free times as long as this one, the soonest first
    fits: list[When]


async def read_place(session: AsyncSession, block_id: UUID, now: datetime) -> BlockPlace:
    """From Jess's copy of your calendars alone: nothing is asked of Google."""
    query = select(PlannedBlock, Item.status).join(Item, Item.id == PlannedBlock.item_id)
    row = (await session.execute(query.where(PlannedBlock.id == block_id))).one_or_none()
    if row is None:
        raise BlockNotFoundError
    block, status = row
    why, late = await _reason(session, block)
    to_come = status in OPEN_STATUSES and block.ends_at is not None and block.ends_at > now
    return BlockPlace(
        why=why,
        late=late,
        needed_by=await _linked(session, block.item_id, now, before=False),
        after=await _linked(session, block.item_id, now, before=True),
        fits=await _fits(session, block_id, now) if to_come else [],
    )


async def _reason(session: AsyncSession, block: PlannedBlock) -> tuple[Why | None, bool]:
    """As the run that placed it said, while it is still there."""
    run = await read_run(session, block.solver_run_id) if block.solver_run_id else None
    result = run.result if run else None
    for each in (*result.moved, *result.added) if result else ():
        there = (each.now.starts_at, each.now.ends_at) == (block.starts_at, block.ends_at)
        if each.block_id == block.id and there:
            return each.why, each.late
    return None, False


async def _linked(session: AsyncSession, item_id: UUID, now: datetime, *, before: bool) -> list[NextTo]:
    """`before`: what it waits for; else what waits for it."""
    link, block = ItemLink, PlannedBlock
    here, there = (link.to_item_id, link.from_item_id) if before else (link.from_item_id, link.to_item_id)
    starts_at = select(func.min(block.starts_at)).where(block.item_id == Item.id, block.ends_at > now)
    query = (
        select(Item.id, Item.title, starts_at.scalar_subquery())
        .join(link, there == Item.id)
        .where(here == item_id, link.kind == "blocks", Item.status.in_(OPEN_STATUSES))
        .order_by(Item.id)
    )
    return [NextTo(item_id=each, title=title, starts_at=at) for each, title, at in await session.execute(query)]


async def _fits(session: AsyncSession, block_id: UUID, now: datetime) -> list[When]:
    if await changes_marker(session) is None:
        return []
    try:
        gathered = await gather(session, now)
    except NoTimeZoneError, RefusedError:
        return []
    block = next((each for each in (*gathered.movable, *gathered.staying) if each.id == block_id), None)
    if block is None or not in_weeks(block, gathered.horizon):
        return []
    return await asyncio.to_thread(other_times, await _with_trips(session, gathered, block), block)


async def _with_trips(session: AsyncSession, gathered: Gathered, block: BlockNow) -> Gathered:
    """The trips written are taken time. The block's own go with it: they last as long wherever it is."""
    row, week = TravelBlock, gathered.week
    query = select(row).where(row.starts_at < week.period.ends_at, row.ends_at > week.period.starts_at)
    taken, own = [], {Way.THERE: 0, Way.BACK: 0}
    for each in (await session.execute(query)).scalars():
        assert each.starts_at is not None  # noqa: S101 - the query's
        assert each.ends_at is not None  # noqa: S101
        if each.block_id == block.id:
            own[Way(each.way)] = (each.ends_at - each.starts_at) // _MINUTE
        else:
            taken.append(Busy(starts_at=each.starts_at, ends_at=each.ends_at, is_meeting=False))
    ways = {"travel_there": own[Way.THERE], "travel_back": own[Way.BACK]}
    tasks = tuple(each.model_copy(update=ways) if each.id == block.item_id else each for each in week.tasks)
    return replace(gathered, week=week.model_copy(update={"tasks": tasks, "busy": (*week.busy, *taken)}))


def other_times(gathered: Gathered, block: BlockNow) -> list[When]:
    """On other days first, all within your rules; else the one that only a limit or a break is against."""
    others, zone, here = all_blocks(gathered, {block.id}), gathered.horizon.zone, task_block(block)
    current = spans.Span(here.starts_at, here.ends_at)

    def look(without: Sequence[spans.Span], holds: tuple[Hold, ...] = (Hold.ALL,)) -> spans.Span | None:
        found = place_block(_less(gathered, [current, *without]), block, others, holds)
        return found[0] if found else None

    found: list[spans.Span] = []
    for taken in (lambda: [_day_of(each, zone) for each in found], lambda: found):
        while len(found) < _FITS and (fit := look(taken())):
            found.append(fit)
    if not found and (fit := look([], (Hold.HOURS,))):
        found.append(fit)
    return [When(starts_at=each.starts_at, ends_at=each.ends_at) for each in sorted(found)]


def _day_of(span: spans.Span, zone: ZoneInfo) -> spans.Span:
    day = span.starts_at.astimezone(zone).date()
    return spans.Span(comes_at(day, None, zone), comes_at(day + _DAY, None, zone))


def _less(gathered: Gathered, without: Iterable[spans.Span]) -> Gathered:
    """Without these times where a task may be: they aren't taken, so no rule counts them."""
    left = spans.merged(without)
    tasks = tuple(
        each.model_copy(
            update={
                "allowed": as_spans(
                    spans.without(tuple(spans.Span(a.starts_at, a.ends_at) for a in each.allowed), left)
                )
            }
        )
        for each in gathered.week.tasks
    )
    return replace(gathered, week=gathered.week.model_copy(update={"tasks": tasks}))
