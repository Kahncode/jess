"""
A week's objectives and what is suggested for it, worked out when read (features §7; tech §3.5).

A week takes a fixed number of queries, however many objectives it has.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import ColumnElement, DateTime, Row, Select, and_, cast, exists, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.calendars.days import starts, zone_or_utc
from jess.commands.items.common import OPEN_STATUSES, Status
from jess.commands.items.lists import ItemSummary, listed, summaries
from jess.commands.items.read import ItemRef
from jess.commands.objectives.weeks import WEEK, earlier_week, in_formats, same_week
from jess.commands.series.engine import OccurrenceStatus
from jess.db.models import Item, PlannedBlock, WaitingOn, WeekObjective
from jess.db.series_models import Occurrence, Series

FOUND_AT_MOST = 10


class ObjectiveState(StrEnum):
    NOT_PLANNED = "not_planned"
    TO_DO = "to_do"
    DONE = "done"


class PlannedTime(BaseModel):
    """A block in the week, of the item itself or of a task under it: from when to when, or only its day."""

    item_id: UUID
    starts_at: datetime | None
    ends_at: datetime | None
    on_date: date | None


class Chosen(BaseModel):
    """An item with what a week's list shows of it: its length and its tasks' progress are the item's."""

    item: ItemSummary
    parent: ItemRef | None
    # How many weeks it was chosen for, up to its last one here
    weeks_chosen: int


class Objective(Chosen):
    state: ObjectiveState
    # What is still to do of it in this week, the first one first
    planned: list[PlannedTime]


class WeekView(BaseModel):
    # Its first day, in your formats
    week: date
    # In the order they were chosen, done ones included
    objectives: list[Objective]
    # Open items last chosen for an earlier week, the latest first
    suggestions: list[Chosen]


class FoundItem(BaseModel):
    id: UUID
    title: str
    parent: ItemRef | None
    due: date | None
    # Among the week's objectives already
    chosen: bool


type _Row = Row[Item, WaitingOn, UUID | None, str | None, int, bool]


def _done(zone: ZoneInfo) -> ColumnElement[bool]:
    """
    Whether the item is done for the week it was chosen for.

    A repeating one never is as an item: it is once one of its times was done, that week's or since that week began,
    with none due by the end of the week still open.
    """
    week = WeekObjective.week
    began = func.timezone(zone.key, cast(week, DateTime))
    times = select(Occurrence.id).join(Series, Series.id == Occurrence.series_id)
    times = times.where(Series.item_id == Item.id, Series.stopped_at.is_(None))
    one_done = times.where(
        Occurrence.status == OccurrenceStatus.DONE, or_(Occurrence.done_at >= began, Occurrence.due_on >= week)
    )
    still_open = times.where(Occurrence.status == OccurrenceStatus.OPEN, Occurrence.due_on < week + WEEK.days)
    return or_(
        Item.status == Status.DONE,
        and_(
            one_done.correlate_except(Occurrence, Series).exists(),
            ~still_open.correlate_except(Occurrence, Series).exists(),
        ),
    )


def _choices(zone: ZoneInfo) -> Select[Item, WaitingOn, UUID | None, str | None, int, bool]:
    """Choices with their item, its parent, how many weeks it was chosen for until then, and whether it is done."""
    parent, before = aliased(Item), aliased(WeekObjective)
    weeks = select(func.count()).where(before.item_id == WeekObjective.item_id, before.week <= WeekObjective.week)
    return (
        listed()
        .join(WeekObjective, WeekObjective.item_id == Item.id)
        .outerjoin(parent, parent.id == Item.parent_id)
        .add_columns(parent.id, parent.title, weeks.scalar_subquery(), _done(zone))
    )


async def _chosen(session: AsyncSession, rows: Sequence[_Row]) -> list[Chosen]:
    items = await summaries(session, [(item, wait) for item, wait, *_ in rows])
    return [
        Chosen(item=item, parent=_ref(parent_id, parent), weeks_chosen=weeks)
        for item, (_, _, parent_id, parent, weeks, _) in zip(items, rows, strict=True)
    ]


def _ref(item_id: UUID | None, title: str | None) -> ItemRef | None:
    return None if item_id is None or title is None else ItemRef(id=item_id, title=title)


async def _planned(
    session: AsyncSession, item_ids: Sequence[UUID], week: date, zone: ZoneInfo
) -> dict[UUID, list[PlannedTime]]:
    """The week's blocks of each item and of everything under it, but of what is done or dropped. Travel isn't work."""
    tree = select(Item.id.label("root"), Item.id).where(Item.id.in_(item_ids)).cte("tree", recursive=True)
    child, block = aliased(Item), PlannedBlock
    tree = tree.union_all(select(tree.c.root, child.id).where(child.parent_id == tree.c.id))
    first, after = starts(week, zone), starts(week + WEEK, zone)
    in_week = or_(
        and_(block.starts_at >= first, block.starts_at < after),
        and_(block.on_date >= week, block.on_date < week + WEEK),
    )
    day = func.coalesce(block.on_date, func.date(func.timezone(zone.key, block.starts_at)))
    query = (
        select(tree.c.root, block.item_id, block.starts_at, block.ends_at, block.on_date)
        .join(tree, tree.c.id == block.item_id)
        .join(Item, Item.id == block.item_id)
        .where(in_week, block.kind != "travel", Item.status.in_(OPEN_STATUSES))
        .order_by(day, block.starts_at.asc().nulls_last(), block.id)
    )
    found: dict[UUID, list[PlannedTime]] = defaultdict(list)
    for root, item_id, starts_at, ends_at, on_date in await session.execute(query):
        found[root].append(PlannedTime(item_id=item_id, starts_at=starts_at, ends_at=ends_at, on_date=on_date))
    return found


async def _objectives(session: AsyncSession, week: date, zone: ZoneInfo) -> list[Objective]:
    query = _choices(zone).where(same_week(week), Item.status != Status.DROPPED).order_by(WeekObjective.id)
    rows = (await session.execute(query)).all()
    planned = await _planned(session, [item.id for item, *_ in rows], week, zone)
    objectives = []
    for chosen, (*_, done) in zip(await _chosen(session, rows), rows, strict=True):
        times = [] if done else planned.get(chosen.item.id, [])
        state = ObjectiveState.DONE if done else ObjectiveState.TO_DO if times else ObjectiveState.NOT_PLANNED
        objectives.append(Objective(**dict(chosen), state=state, planned=times))
    return objectives


async def _suggestions(session: AsyncSession, week: date, zone: ZoneInfo) -> list[Chosen]:
    """What was last chosen for an earlier week and is still open, unless dismissed since."""
    last = (
        select(WeekObjective.id)
        .order_by(WeekObjective.item_id, WeekObjective.week.desc())
        .ext(distinct_on(WeekObjective.item_id))
    )
    query = _choices(zone).where(
        WeekObjective.id.in_(last),
        earlier_week(week),
        ~WeekObjective.dismissed,
        Item.status.in_(OPEN_STATUSES),
        ~_done(zone),
    )
    rows = (await session.execute(query.order_by(WeekObjective.week.desc(), WeekObjective.id))).all()
    return await _chosen(session, rows)


async def read_week(session: AsyncSession, week: date) -> WeekView:
    week, zone = await in_formats(session, week), await zone_or_utc(session)
    return WeekView(
        week=week,
        objectives=await _objectives(session, week, zone),
        suggestions=await _suggestions(session, week, zone),
    )


async def find_open_items(session: AsyncSession, typed: str, week: date) -> list[FoundItem]:
    """
    The open items with every word typed in their title or their parent's, those with all in their own title first.

    One already chosen for the week is found too, marked, so it isn't written a second time.
    """
    words = typed.split()
    if not words:
        return []
    parent = aliased(Item)
    in_title = and_(*(Item.title.icontains(word, autoescape=True) for word in words))
    fits = and_(
        *(
            or_(Item.title.icontains(word, autoescape=True), parent.title.icontains(word, autoescape=True))
            for word in words
        )
    )
    chosen = exists().where(WeekObjective.item_id == Item.id, same_week(week))
    query = (
        select(Item.id, Item.title, parent.id, parent.title, Item.due, chosen)
        .outerjoin(parent, parent.id == Item.parent_id)
        .where(fits, Item.status.in_(OPEN_STATUSES))
        .order_by(in_title.desc(), Item.id.desc())
        .limit(FOUND_AT_MOST)
    )
    return [
        FoundItem(id=item_id, title=title, parent=_ref(parent_id, parent_title), due=due, chosen=is_chosen)
        for item_id, title, parent_id, parent_title, due, is_chosen in await session.execute(query)
    ]
