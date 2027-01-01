"""
When each item was last planned, chosen, worked on or edited by you (tech §3.13): from what its own rows say.

An item's touches are its own: what those under it and what it is in add is for `finding`. How it was passed over or left
alone is no edit of it.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import DateTime, Select, Uuid, and_, cast, func, literal, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Status
from jess.commands.layer import Actor
from jess.commands.objectives.weeks import WEEK
from jess.db.item_models import Item, ItemEvent, WaitingOn
from jess.db.item_work_models import ItemWork
from jess.db.models import Change, ChangeSet
from jess.db.passed_models import PassedTime
from jess.db.planning_models import PlannedBlock, WeekObjective
from jess.db.series_models import Occurrence, Series
from jess.db.time_models import Run

# The rows beside an item that say what it is, by the tables that hold them
_BESIDE = ("item_labels", "item_people", "waiting_on")


class Touch(StrEnum):
    ADDED = "added"
    EDITED = "edited"
    WORKED_ON = "worked_on"
    CHOSEN = "chosen"
    PLANNED = "planned"


@dataclass(frozen=True)
class Touched:
    at: datetime
    how: Touch


def _planned(zone: ZoneInfo) -> list[Select]:
    """Its times, those to come included, and those it had that passed: a time planned again leaves no other trace."""
    block, passed = PlannedBlock, PassedTime
    day_ends = func.timezone(zone.key, cast(block.on_date + 1, DateTime))
    return [
        select(block.item_id, literal(Touch.PLANNED.value), func.coalesce(block.ends_at, day_ends)),
        select(passed.item_id, literal(Touch.PLANNED.value), passed.ends_at),
    ]


def _chosen(zone: ZoneInfo) -> Select:
    """Until the end of the week it was chosen for."""
    ends = func.timezone(zone.key, cast(WeekObjective.week + WEEK.days, DateTime))
    return select(WeekObjective.item_id, literal(Touch.CHOSEN.value), ends)


def _worked_on() -> list[Select]:
    """Done, one of its times done, started or noted by you."""
    log = ItemEvent
    yours = and_(log.actor == Actor.YOU, or_(log.kind != "status", log.to_status == Status.IN_PROGRESS))
    how = literal(Touch.WORKED_ON.value)
    return [
        select(Item.id, how, Item.done_at).where(Item.status == Status.DONE),
        select(Series.item_id, how, Occurrence.done_at)
        .join(Series, Series.id == Occurrence.series_id)
        .where(Occurrence.done_at.is_not(None)),
        select(log.item_id, how, log.created_at).where(yours),
    ]


def _edited() -> Select:
    # A change of a row keeps only the columns that changed: a wait changed in place names its item in its own row.
    # A label merged into another is no edit of the items that have it.
    beside = func.coalesce(Change.after, Change.before)["item_id"].astext
    item_id = func.coalesce(cast(beside, Uuid), WaitingOn.item_id, Change.row_id)
    return (
        select(item_id, literal(Touch.EDITED.value), ChangeSet.created_at)
        .select_from(Change)
        .join(ChangeSet, ChangeSet.id == Change.change_set_id)
        .outerjoin(WaitingOn, and_(Change.table_name == "waiting_on", WaitingOn.id == Change.row_id))
        .where(
            ChangeSet.actor == Actor.YOU,
            # Adding an item isn't editing it
            or_(and_(Change.table_name == "items", Change.before.is_not(None)), Change.table_name.in_(_BESIDE)),
        )
    )


async def read_touches(session: AsyncSession, zone: ZoneInfo) -> dict[UUID, dict[Touch, datetime]]:
    """For each item, the last time of each kind."""
    added = select(Item.id.label("item_id"), literal(Touch.ADDED.value).label("how"), Item.created_at.label("at"))
    every = union_all(added, *_planned(zone), _chosen(zone), *_worked_on(), _edited()).subquery()
    query = select(every.c.item_id, every.c.how, func.max(every.c.at)).group_by(every.c.item_id, every.c.how)
    found: dict[UUID, dict[Touch, datetime]] = {}
    for item_id, how, at in await session.execute(query):
        found.setdefault(item_id, {})[Touch(how)] = at
    return found


async def added_by_work(session: AsyncSession) -> frozenset[UUID]:
    """The items a run of Jess's added as it worked on a task by itself. A chat's turn is you."""
    worked_on = select(ItemWork.item_id)
    query = select(Change.row_id).join(Run, Run.change_set_id == Change.change_set_id)
    query = query.where(Change.table_name == "items", Change.before.is_(None))
    return frozenset(await session.scalars(query.where(Run.item_id.in_(worked_on), Run.trigger != "chat")))
