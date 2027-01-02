"""A project's items, or those a filter finds, laid out over time (features §19b): only shown, never changed here."""

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from functools import cached_property
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, ItemRef, Mode, Preset, Status
from jess.commands.items.filters import ItemFilter, ViewFilter, conditions
from jess.commands.pace.ratios import Ratios, corrected
from jess.commands.pace.reading import read_ratios
from jess.commands.planning.slack import LatestEnd, Slipping, latest_ends
from jess.commands.planning.tasks import read_blockers, read_occurrences
from jess.commands.series.rules import comes_at
from jess.commands.zones import zone_or_utc
from jess.db.item_models import Item, WaitingOn
from jess.db.planning_models import PlannedBlock

_DAY = timedelta(days=1)
# What was done is shown for a week
_DONE_FOR = timedelta(days=7)
_GOALS = (Preset.GOAL, Preset.OBJECTIVE)

type _Row = Any


class Before(ItemRef):
    """An item another one comes after."""

    done: bool


class Latest(ItemRef):
    """The latest an item can end before this one, or itself, is late."""

    ends_at: datetime
    # When this one is due; None: it is held at a time you chose
    due: date | None


class TimelineItem(BaseModel):
    id: UUID
    title: str
    preset: Preset
    status: Status
    # The nearest project above it
    project_id: UUID | None
    # When it is planned, or was done; while it waits, until when to chase. Of one with no time of its own, when what
    # is left under it is. None: it has no time yet
    starts_at: datetime | None
    ends_at: datetime | None
    # Planned on that day alone, at no time: the two above are the day's
    on_date: date | None
    waiting_on: str | None
    # Of a repeating one, its current occurrence's
    due: date | None
    # What it, or something it is in, comes after
    after: list[Before]
    # None: it is done, or nothing says when it has to end
    latest: Latest | None


class Timeline(BaseModel):
    # The open ones found, and those the items are in
    projects: list[TimelineItem]
    # The open ones, and those done in the last week, in the order of their times; those without one last
    items: list[TimelineItem]


@dataclass(frozen=True)
class _Time:
    starts_at: datetime
    ends_at: datetime
    on_date: date | None = None
    # You chose it: a replan never moves it
    held: bool = False

    def with_others(self, others: Collection[_Time]) -> _Time:
        """From the first to the last of them."""
        if not others:
            return self
        every = (self, *others)
        starts_at, ends_at = min(each.starts_at for each in every), max(each.ends_at for each in every)
        return _Time(starts_at, ends_at, held=any(each.held for each in every))


@dataclass
class _Items:
    rows: dict[UUID, _Row]
    blockers: dict[UUID, set[UUID]]
    occurrences: dict[UUID, Any]
    ratios: Ratios
    zone: ZoneInfo
    # Their own
    times: dict[UUID, _Time]

    def above(self, item_id: UUID) -> Iterator[UUID]:
        parent = self.rows[item_id].parent_id
        while parent in self.rows:
            yield parent
            parent = self.rows[parent].parent_id

    def project_of(self, item_id: UUID) -> UUID | None:
        return next((each for each in self.above(item_id) if self.rows[each].preset == Preset.PROJECT), None)

    def due(self, item_id: UUID) -> tuple[date | None, datetime | None]:
        """The day, and the moment it ends."""
        row = self.rows[item_id]
        day, at = row.due, None
        if (occurrence := self.occurrences.get(item_id)) is not None:
            day, at = occurrence.due_on, occurrence.latest
        return day, at or (None if day is None else comes_at(day + _DAY, None, self.zone))

    @cached_property
    def shown_times(self) -> dict[UUID, _Time]:
        """With, for what has none of its own, that of what is left to do under it."""
        under: dict[UUID, list[_Time]] = {}
        for each, time in self.times.items():
            if self.is_done(each):
                continue
            for above in self.above(each):
                under.setdefault(above, []).append(time)
        spans = {each: replace(first.with_others(more), held=False) for each, (first, *more) in under.items()}
        return spans | self.times

    @cached_property
    def latest(self) -> dict[UUID, LatestEnd]:
        return latest_ends(self._slipping(each) for each, row in self.rows.items() if row.status in OPEN_STATUSES)

    def _slipping(self, item_id: UUID) -> Slipping:
        row = self.rows[item_id]
        # Until when to chase says nothing of how long it takes
        time = None if row.status == Status.WAITING else self.times.get(item_id)
        ratio = self.ratios.of(Mode(row.mode) if row.mode else None, self.project_of(item_id))
        return Slipping(
            id=item_id,
            parent_id=row.parent_id,
            starts_at=time.starts_at if time else None,
            ends_at=time.ends_at if time else None,
            length=timedelta(minutes=corrected(row.estimate_min, ratio) if row.estimate_min else 0),
            due_at=self.due(item_id)[1],
            held=time is not None and time.held,
            after=frozenset(self.blockers.get(item_id, ())),
        )

    def view(self, item_id: UUID) -> TimelineItem:
        row, time = self.rows[item_id], self.shown_times.get(item_id)
        line = (item_id, *self.above(item_id))
        after = sorted({each for one in line for each in self.blockers.get(one, ()) if each in self.rows} - {*line})
        latest = self.latest.get(item_id)
        return TimelineItem(
            id=item_id,
            title=row.title,
            preset=row.preset,
            status=row.status,
            project_id=self.project_of(item_id),
            starts_at=time.starts_at if time else None,
            ends_at=time.ends_at if time else None,
            on_date=time.on_date if time else None,
            waiting_on=row.who if row.status == Status.WAITING else None,
            due=self.due(item_id)[0],
            after=[Before(id=each, title=self.rows[each].title, done=self.is_done(each)) for each in after],
            latest=None if latest is None else self._latest(latest),
        )

    def is_done(self, item_id: UUID) -> bool:
        return self.rows[item_id].status == Status.DONE

    def _latest(self, latest: LatestEnd) -> Latest:
        row = self.rows[latest.because]
        due = None if latest.held else self.due(row.id)[0]
        return Latest(id=row.id, title=row.title, ends_at=latest.at, due=due)


async def read_timeline(session: AsyncSession, where: ViewFilter, now: datetime) -> Timeline:
    items = await _read(session, now)
    narrowed = await conditions(session, ItemFilter(**dict(where)))
    found = set((await session.execute(select(Item.id).where(*narrowed))).scalars())
    shown = [each for each in items.rows if each in found and _is_shown(items.rows[each], now)]
    tasks = [each for each in shown if items.rows[each].preset not in (Preset.PROJECT, *_GOALS)]
    projects = {each for each in shown if items.rows[each].preset == Preset.PROJECT and not items.is_done(each)}
    projects |= {each for each in map(items.project_of, tasks) if each is not None}
    if where.project_id is not None and where.project_id in items.rows:
        projects.add(where.project_id)
    return Timeline(
        projects=[items.view(each) for each in items.rows if each in projects],
        items=sorted(map(items.view, tasks), key=_order),
    )


def _is_shown(row: _Row, now: datetime) -> bool:
    return row.status in OPEN_STATUSES or (row.done_at is not None and row.done_at > now - _DONE_FOR)


def _order(item: TimelineItem) -> tuple[bool, float, date, UUID]:
    starts = item.starts_at.timestamp() if item.starts_at else 0
    return item.starts_at is None, starts, item.due or date.max, item.id


async def _read(session: AsyncSession, now: datetime) -> _Items:
    """Every item but the dropped ones: what comes after those shown may be anywhere."""
    wait = (WaitingOn.item_id == Item.id) & WaitingOn.closed_at.is_(None)
    columns = (Item.id, Item.parent_id, Item.title, Item.preset, Item.status, Item.due, Item.estimate_min, Item.mode)
    more = (Item.done_at, WaitingOn.who, WaitingOn.opened_at, WaitingOn.chase_on)
    query = select(*columns, *more).outerjoin(WaitingOn, wait).where(Item.status != Status.DROPPED).order_by(Item.id)
    rows = {row.id: row for row in await session.execute(query)}
    zone = await zone_or_utc(session)
    times = _times(rows, await _blocks(session, now, zone), now, zone)
    return _Items(
        rows, await read_blockers(session), await read_occurrences(session), await read_ratios(session), zone, times
    )


async def _blocks(session: AsyncSession, now: datetime, zone: ZoneInfo) -> Mapping[UUID, Sequence[_Time]]:
    """Each item's planned times since what is shown as done, the first one first."""
    since, block = now - _DONE_FOR - _DAY, PlannedBlock
    recent = or_(block.ends_at > since, block.on_date >= since.astimezone(zone).date())
    found: dict[UUID, list[_Time]] = {}
    for each in (await session.execute(select(block).where(recent))).scalars():
        if each.on_date is not None:
            day = comes_at(each.on_date, None, zone), comes_at(each.on_date + _DAY, None, zone)
            time = _Time(*day, on_date=each.on_date, held=True)
        elif each.starts_at is not None and each.ends_at is not None:
            time = _Time(each.starts_at, each.ends_at, held=each.pinned)
        else:
            continue
        found.setdefault(each.item_id, []).append(time)
    return {each: sorted(times, key=lambda time: time.starts_at) for each, times in found.items()}


def _times(
    rows: Mapping[UUID, _Row], blocks: Mapping[UUID, Sequence[_Time]], now: datetime, zone: ZoneInfo
) -> dict[UUID, _Time]:
    today = comes_at(now.astimezone(zone).date(), None, zone)
    found: dict[UUID, _Time] = {}
    for each, row in rows.items():
        mine = blocks.get(each, ())
        if row.status == Status.DONE:
            if row.done_at is not None and _is_shown(row, now):
                found[each] = _when_done(row.done_at, mine)
        elif row.status == Status.WAITING and row.chase_on is not None:
            # Still waiting, however long ago it was to be chased
            chased = max(comes_at(row.chase_on + _DAY, None, zone), now)
            found[each] = _Time(min(row.opened_at, now), chased)
        elif to_come := [time for time in mine if time.ends_at > today]:
            # A time of today may be over: until the day ends, it is still when the task is planned
            first, *more = to_come
            found[each] = first.with_others(more)
    return found


def _when_done(done_at: datetime, blocks: Sequence[_Time]) -> _Time:
    """From the start of its last time before that, if it had one."""
    begun = [time.starts_at for time in blocks if time.starts_at < done_at]
    return _Time(begun[-1] if begun else done_at, done_at)
