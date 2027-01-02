"""
Lists of items: filtered, sorted and paged, each with its labels, its progress, its next step and its current occurrence.

A page takes a fixed number of queries, however many items it holds: labels, progress, next steps and the occurrence of
each repeating item are read for the whole page.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Float, Select, case, cast, exists, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased

from jess.commands.items.common import OPEN_STATUSES, ItemFields, Owner, Priority, Status, subtree
from jess.commands.items.labels import LabelView
from jess.commands.items.next_step import NextStep, next_steps
from jess.commands.series.views import OccurrenceView, current_occurrences
from jess.db.models import Item, ItemEvent, ItemLabel, ItemLink, Label, WaitingOn

# What a task without a length counts for, where work is added up
UNKNOWN_MIN = 30
# Over how long the open work of a project is seen to grow, and how long it takes to set one up
_GREW_OVER, _SETTING_UP = timedelta(weeks=4), timedelta(weeks=1)
DEFAULT_STATUSES = tuple(status for status in Status if status != Status.DROPPED)


class Progress(BaseModel):
    """
    Progress against the known work under an item: its leaves, the items with nothing under them, but dropped ones.

    Finite projects show done against total, and their estimates; ongoing ones show what was done lately.
    """

    done: int
    total: int
    # Items under it, at any depth, neither done nor dropped
    open: int
    estimate_done_min: int
    estimate_total_min: int
    # The part of the work that is done, from 0 to 1, by the time it takes: a task without a length counts as UNKNOWN_MIN
    share_done: float
    done_last_7_days: int
    done_last_30_days: int
    # How much more work is open than four weeks ago, in minutes; 0 when it isn't more. Of a younger project, than at the
    # end of its first week, which is for setting it up
    grew_min: int


class OpenWait(BaseModel):
    """Who the item waits on, for what, and when to chase."""

    who: str
    what: str
    chase_on: date


class ItemSummary(ItemFields):
    labels: list[LabelView]
    # None when nothing is under it
    progress: Progress | None
    # None when it is done, or nothing is under it
    next_step: NextStep | None
    # The open wait, while the item waits
    wait: OpenWait | None
    # A repeating item's oldest open occurrence: the one ticking it finishes
    occurrence: OccurrenceView | None


class Sort(StrEnum):
    CREATED = "created"
    DUE = "due"
    PRIORITY = "priority"
    TITLE = "title"


@dataclass(frozen=True)
class ItemFilter:
    space_id: UUID | None = None
    # Everything under the project, at any depth
    project_id: UUID | None = None
    label_id: UUID | None = None
    owner: Owner | None = None
    # None: every status but dropped
    statuses: tuple[Status, ...] | None = None
    due_before: date | None = None
    due_after: date | None = None
    # What serves the goal, and everything under it
    goal_id: UUID | None = None
    # These words, in its title or its notes, whatever their case
    text: str | None = None


@dataclass(frozen=True)
class ItemPage:
    items: list[ItemSummary]
    # The offset of the next page, None on the last
    next_offset: int | None


_PRIORITY_ORDER = case({p.value: rank for rank, p in enumerate(Priority)}, value=Item.priority, else_=len(Priority))
_ORDER: dict[Sort, tuple[ColumnElement[Any] | InstrumentedAttribute[Any], ...]] = {
    Sort.CREATED: (Item.id,),
    Sort.DUE: (Item.due.asc().nulls_last(), Item.id),
    Sort.PRIORITY: (_PRIORITY_ORDER, Item.id),
    Sort.TITLE: (func.lower(Item.title), Item.id),
}


def _conditions(where: ItemFilter) -> list[ColumnElement[bool]]:
    found: list[ColumnElement[bool]] = [Item.status.in_(where.statuses or DEFAULT_STATUSES)]
    if where.space_id is not None:
        found.append(Item.space_id == where.space_id)
    if where.project_id is not None:
        found.append(Item.id.in_(subtree(where.project_id)) & (Item.id != where.project_id))
    if where.label_id is not None:
        found.append(Item.id.in_(select(ItemLabel.item_id).where(ItemLabel.label_id == where.label_id)))
    if where.owner is not None:
        found.append(Item.owner == where.owner)
    if where.due_before is not None:
        found.append(Item.due <= where.due_before)
    if where.due_after is not None:
        found.append(Item.due >= where.due_after)
    if where.text is not None:
        in_title = Item.title.icontains(where.text, autoescape=True)
        found.append(in_title | Item.body.icontains(where.text, autoescape=True))
    if where.goal_id is not None:
        serving = select(ItemLink.from_item_id).where(ItemLink.kind == "serves", ItemLink.to_item_id == where.goal_id)
        found.append(Item.id.in_(subtree(serving)))
    return found


def listed() -> Select[Item, WaitingOn]:
    """Items with their open wait, if any: an item has one exactly while it waits."""
    open_wait = (WaitingOn.item_id == Item.id) & WaitingOn.closed_at.is_(None)
    return select(Item, WaitingOn).outerjoin(WaitingOn, open_wait)


async def list_items(
    session: AsyncSession, where: ItemFilter, *, sort: Sort = Sort.CREATED, offset: int = 0, limit: int = 100
) -> ItemPage:
    query = listed().where(*_conditions(where)).order_by(*_ORDER[sort]).offset(offset).limit(limit + 1)
    rows = list(await session.execute(query))
    page, more = rows[:limit], len(rows) > limit
    return ItemPage(await summaries(session, page), offset + limit if more else None)


async def summaries(session: AsyncSession, rows: Sequence[tuple[Item, WaitingOn | None]]) -> list[ItemSummary]:
    """The items with their labels, progress, next step and current occurrence; each comes with its open wait, if any."""
    ids = [item.id for item, _ in rows]
    labels, progress = await labels_of(session, ids), await progress_of(session, ids)
    steps, occurrences = await next_steps(session, list(progress)), await current_occurrences(session, ids)
    return [
        ItemSummary.model_validate(
            ItemFields.model_validate(item, from_attributes=True).model_dump()
            | {
                "labels": labels.get(item.id, []),
                "progress": progress.get(item.id),
                "next_step": steps.get(item.id),
                "wait": None if wait is None else OpenWait.model_validate(wait, from_attributes=True),
                "occurrence": occurrences.get(item.id),
            }
        )
        for item, wait in rows
    ]


async def labels_of(session: AsyncSession, item_ids: Sequence[UUID]) -> dict[UUID, list[LabelView]]:
    query = (
        select(ItemLabel.item_id, Label)
        .join(Label, Label.id == ItemLabel.label_id)
        .where(ItemLabel.item_id.in_(item_ids))
        .order_by(func.lower(Label.name))
    )
    found: dict[UUID, list[LabelView]] = defaultdict(list)
    for item_id, label in await session.execute(query):
        found[item_id].append(LabelView.model_validate(label, from_attributes=True))
    return found


def _progress_query(item_ids: Sequence[UUID]) -> Select:
    tree = select(Item.parent_id.label("root"), Item.id).where(Item.parent_id.in_(item_ids))
    tree = tree.cte("tree", recursive=True)
    child = aliased(Item)
    tree = tree.union_all(select(tree.c.root, child.id).where(child.parent_id == tree.c.id))
    item, under = aliased(Item), aliased(Item)
    under_it = exists().where(under.parent_id == item.id)
    leaf = ~under_it & (item.status != Status.DROPPED)
    done = leaf & (item.status == Status.DONE)
    now = func.now()

    def number(condition: ColumnElement[bool]) -> ColumnElement[int]:
        return func.count().filter(condition)

    def minutes(condition: ColumnElement[bool]) -> ColumnElement[int]:
        return func.coalesce(func.sum(item.estimate_min).filter(condition), 0)

    root = aliased(Item)
    then = func.greatest(now - literal(_GREW_OVER), root.created_at + literal(_SETTING_UP))
    dropped_at = (
        select(func.max(ItemEvent.created_at))
        .where(ItemEvent.item_id == item.id, ItemEvent.to_status == Status.DROPPED)
        .correlate(item)
        .scalar_subquery()
    )
    ended_at = case((item.status == Status.DONE, item.done_at), (item.status == Status.DROPPED, dropped_at))
    # One split since was a task then, and its steps weren't there
    had_under = exists().where(under.parent_id == item.id, under.created_at <= then)
    was_open = ~had_under & (item.created_at <= then) & (ended_at.is_(None) | (ended_at > then))

    def work(condition: ColumnElement[bool]) -> ColumnElement[int]:
        return func.coalesce(func.sum(func.coalesce(item.estimate_min, UNKNOWN_MIN)).filter(condition), 0)

    open_now, open_then = work(leaf & ~done), work(was_open)

    return (
        select(
            tree.c.root,
            number(done),
            number(leaf),
            number(item.status.in_(OPEN_STATUSES)),
            minutes(done),
            minutes(leaf),
            func.coalesce(cast(work(done), Float) / func.nullif(work(leaf), 0), 0.0),
            number(done & (item.done_at > now - literal(timedelta(days=7)))),
            number(done & (item.done_at > now - literal(timedelta(days=30)))),
            func.greatest(open_now - open_then, 0),
        )
        .join(item, item.id == tree.c.id)
        .join(root, root.id == tree.c.root)
        .group_by(tree.c.root)
    )


async def progress_of(session: AsyncSession, item_ids: Sequence[UUID]) -> dict[UUID, Progress]:
    """The progress of each of these items that has items under it, in one query."""
    names = list(Progress.model_fields)
    rows = await session.execute(_progress_query(item_ids))
    return {root: Progress(**dict(zip(names, values, strict=True))) for root, *values in rows}
