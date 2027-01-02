"""
The one filter of every view (features §19b): what narrows the list, the week and the timeline.

The app keeps it in the address and applies it there too (`web/src/routes/views/filter.ts`): the two agree, field by
field. A route takes it as it is, with `Annotated[ViewFilter, Query()]`.
"""

from datetime import date
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, Date, Select, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.items.common import OPEN_STATUSES, Owner, Status, subtree
from jess.commands.items.next_step import your_today
from jess.commands.items.planned import PlannedTimes, read_planned
from jess.db.item_models import Item, ItemLabel, ItemLink


class DueWhen(StrEnum):
    # By the end of this month, overdue included
    THIS_MONTH = "this_month"


class PlannedWhen(StrEnum):
    # Its next planned time is today
    TODAY = "today"
    # Yours to do, and without a planned time
    NO_TIME = "no_time"


class ViewFilter(BaseModel):
    """Each field given narrows the view."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    space_id: UUID | None = None
    # Everything under the project, at any depth
    project_id: UUID | None = None
    # A life area (features §4)
    label_id: UUID | None = None
    owner: Owner | None = None
    status: Status | None = None
    # One of its planned times to come starts in this window
    window_id: UUID | None = None
    # All that is under the goal or serves it, at any depth
    goal_id: UUID | None = None
    due: DueWhen | None = None
    planned: PlannedWhen | None = None


class ItemFilter(ViewFilter):
    """The same, with what a search of items may ask besides."""

    # None: every status but dropped
    statuses: tuple[Status, ...] | None = None
    due_before: date | None = None
    due_after: date | None = None
    # These words, in its title or its notes, whatever their case
    text: str | None = None


DEFAULT_STATUSES = tuple(status for status in Status if status != Status.DROPPED)


async def conditions(session: AsyncSession, where: ItemFilter) -> list[ColumnElement[bool]]:
    statuses = where.statuses or ((where.status,) if where.status else DEFAULT_STATUSES)
    found: list[ColumnElement[bool]] = [Item.status.in_(statuses)]
    if where.space_id is not None:
        found.append(Item.space_id == where.space_id)
    if where.project_id is not None:
        found.append(Item.id.in_(subtree(where.project_id)) & (Item.id != where.project_id))
    if where.label_id is not None:
        found.append(Item.id.in_(select(ItemLabel.item_id).where(ItemLabel.label_id == where.label_id)))
    if where.owner is not None:
        found.append(Item.owner == where.owner)
    if where.goal_id is not None:
        found.append(Item.id.in_(_for_goal(where.goal_id)) & (Item.id != where.goal_id))
    if where.text is not None:
        in_title = Item.title.icontains(where.text, autoescape=True)
        found.append(in_title | Item.body.icontains(where.text, autoescape=True))
    return found + _by_due(where) + await _by_plan(session, where)


def _by_due(where: ItemFilter) -> list[ColumnElement[bool]]:
    found: list[ColumnElement[bool]] = []
    if where.due_before is not None:
        found.append(Item.due <= where.due_before)
    if where.due_after is not None:
        found.append(Item.due >= where.due_after)
    if where.due is DueWhen.THIS_MONTH:
        month = func.date_trunc("month", your_today()) + text("interval '1 month'")
        found.append(Item.due < cast(month, Date))
    return found


async def _by_plan(session: AsyncSession, where: ItemFilter) -> list[ColumnElement[bool]]:
    if where.window_id is None and where.planned is None:
        return []
    planned = await read_planned(session)
    found: list[ColumnElement[bool]] = []

    def those(chosen: dict[UUID, PlannedTimes]) -> ColumnElement[bool]:
        return Item.id.in_(list(chosen))

    if where.window_id is not None:
        found.append(those({item: each for item, each in planned.items() if where.window_id in each.window_ids}))
    if where.planned is PlannedWhen.TODAY:
        found.append(those({item: each for item, each in planned.items() if each.today}))
    if where.planned is PlannedWhen.NO_TIME:
        yours = Item.status.in_(set(OPEN_STATUSES) - {Status.WAITING, Status.PAUSED}) & (Item.owner != Owner.JESS)
        found.append(~those(planned) & yours)
    return found


def _for_goal(goal_id: UUID) -> Select[UUID]:
    """The goal with all that is under it or serves it, each once, however they are linked."""
    found = select(Item.id).where(Item.id == goal_id).cte("for_goal", recursive=True)
    below, link = aliased(Item), aliased(ItemLink)
    serves = select(link.from_item_id).where(link.kind == "serves", link.to_item_id == found.c.id)
    found = found.union(select(below.id).where((below.parent_id == found.c.id) | below.id.in_(serves)))
    return select(found.c.id)
