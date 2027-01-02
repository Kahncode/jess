"""
The next step of anything with something under it (features §3, tech §2.2): code picks it, when it is read.

Of the open items under it that have no open item of their own under them, the first that nothing holds: neither it, nor
anything it is in, waits, is set aside or comes after something unfinished. The earliest planned first, then by
priority, then the oldest. With none left, what holds them says why.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Date, DateTime, Select, cast, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.items.common import OPEN_STATUSES, ItemRef, Priority, Status, subtree
from jess.commands.series import clock
from jess.db.item_models import Item, ItemLink, WaitingOn
from jess.db.planning_models import PlannedBlock

_READY = (Status.NOT_STARTED, Status.PLANNED, Status.IN_PROGRESS)
_PRIORITIES = {priority.value: rank for rank, priority in enumerate(Priority)}

type _Row = Any


class NextState(StrEnum):
    STEP = "step"
    # Nothing can be done now: some of what is left waits on someone, or else comes after something, or is set aside
    WAITING = "waiting"
    BLOCKED = "blocked"
    SET_ASIDE = "set_aside"
    # Nothing is left to do, and it isn't done
    NONE = "none"


class Step(ItemRef):
    """An item to do next, with its next planned time, if any: from when, or only its day."""

    starts_at: datetime | None
    on_date: date | None


class StepWait(BaseModel):
    item_id: UUID
    who: str


class NextStep(BaseModel):
    state: NextState
    step: Step | None = None
    # While all that is left waits: on whom, whoever to chase first first, each once
    waiting_on: list[StepWait] = []
    # While all that is left comes after something unfinished
    blocked_by: list[ItemRef] = []


def _anything(_: UUID) -> bool:
    return True


class Tree:
    """Items with what they are in and what is under them, as read at once."""

    def __init__(self, rows: Iterable[_Row], blockers: dict[UUID, list[ItemRef]], times: Iterable[_Row]) -> None:
        self.rows: dict[UUID, _Row] = {row.id: row for row in rows}
        self.under: dict[UUID, list[UUID]] = defaultdict(list)
        for row in self.rows.values():
            if row.parent_id is not None:
                self.under[row.parent_id].append(row.id)
        self._blockers = blockers
        # Each item's first time to come, and its place among them all
        self._times: dict[UUID, tuple[int, _Row]] = {}
        for place, block in enumerate(times):
            self._times.setdefault(block.item_id, (place, block))

    def line(self, item_id: UUID) -> Iterator[UUID]:
        """It, then everything it is in."""
        at: UUID | None = item_id
        while at is not None and at in self.rows:
            yield at
            at = self.rows[at].parent_id

    def everything_under(self, item_id: UUID) -> Iterator[UUID]:
        left = list(self.under[item_id])
        while left:
            each = left.pop()
            left += self.under[each]
            yield each

    def is_leaf(self, item_id: UUID) -> bool:
        """Whether it is open, with nothing open under it."""
        is_open = self.rows[item_id].status in OPEN_STATUSES
        return is_open and not any(self.rows[each].status in OPEN_STATUSES for each in self.under[item_id])

    def is_held(self, item_id: UUID) -> bool:
        """Whether it, or anything it is in, waits, is set aside, comes after something, or isn't confirmed yet."""
        return any(
            each in self._blockers
            or self.rows[each].state != "active"
            or self.rows[each].status in (Status.WAITING, Status.PAUSED)
            for each in self.line(item_id)
        )

    def step(self, item_id: UUID, usable: Callable[[UUID], bool] = _anything) -> Step | None:
        ready = [
            each
            for each in self.everything_under(item_id)
            if self.rows[each].status in _READY and self.is_leaf(each) and not self.is_held(each) and usable(each)
        ]
        if not ready:
            return None
        row = self.rows[min(ready, key=self._order)]
        _, block = self._times.get(row.id, (0, None))
        starts_at, on_date = (block.starts_at, block.on_date) if block else (None, None)
        return Step(id=row.id, title=row.title, starts_at=starts_at, on_date=on_date)

    def _order(self, item_id: UUID) -> tuple[int, int, UUID]:
        place, _ = self._times.get(item_id, (len(self._times) + len(self.rows), None))
        return place, _PRIORITIES.get(self.rows[item_id].priority, len(_PRIORITIES)), item_id

    def next_step(self, item_id: UUID) -> NextStep | None:
        """None: it isn't open, or nothing is under it."""
        if self.rows[item_id].status not in OPEN_STATUSES or not self.under[item_id]:
            return None
        if (step := self.step(item_id)) is not None:
            return NextStep(state=NextState.STEP, step=step)
        left = [each for each in self.everything_under(item_id) if self.is_leaf(each)]
        lines = {above: self.rows[above] for each in left for above in self.line(each)}
        waits = sorted((row for row in lines.values() if row.who is not None), key=lambda row: (row.chase_on, row.id))
        if waits:
            first: dict[str, StepWait] = {}
            for row in waits:
                first.setdefault(row.who, StepWait(item_id=row.id, who=row.who))
            return NextStep(state=NextState.WAITING, waiting_on=list(first.values()))
        if blockers := {ref.id: ref for each in lines for ref in self._blockers.get(each, ())}:
            return NextStep(state=NextState.BLOCKED, blocked_by=[blockers[each] for each in sorted(blockers)])
        paused = any(row.status == Status.PAUSED for row in lines.values())
        return NextStep(state=NextState.SET_ASIDE if paused else NextState.NONE)


def _around(item_ids: Sequence[UUID]) -> Select[UUID]:
    """These items, everything under them, and everything they are in."""
    above = select(Item.id, Item.parent_id).where(Item.id.in_(item_ids)).cte("above", recursive=True)
    parent = aliased(Item)
    above = above.union(select(parent.id, parent.parent_id).where(parent.id == above.c.parent_id))
    return select(Item.id).where(or_(Item.id.in_(subtree(*item_ids)), Item.id.in_(select(above.c.id))))


async def open_blockers(session: AsyncSession, ids: Sequence[UUID]) -> dict[UUID, list[ItemRef]]:
    """
    What each comes after that isn't finished.

    But for what is in it: a project that waits for a task of its own holds nothing else in it.
    """
    blocker, parent = aliased(Item), aliased(Item)
    above = select(ItemLink.id.label("link_id"), blocker.parent_id.label("at"))
    above = above.join(blocker, blocker.id == ItemLink.from_item_id)
    above = above.where(ItemLink.kind == "blocks", ItemLink.to_item_id.in_(ids)).cte("blockers_above", recursive=True)
    above = above.union(select(above.c.link_id, parent.parent_id).where(parent.id == above.c.at))
    is_in_it = exists().where(above.c.link_id == ItemLink.id, above.c.at == ItemLink.to_item_id)
    query = (
        select(ItemLink.to_item_id, Item.id, Item.title)
        .join(Item, Item.id == ItemLink.from_item_id)
        .where(ItemLink.kind == "blocks", ItemLink.to_item_id.in_(ids), Item.status.in_(OPEN_STATUSES))
        .where(~is_in_it)
        .order_by(Item.id)
    )
    found: dict[UUID, list[ItemRef]] = defaultdict(list)
    for blocked, blocker_id, title in await session.execute(query):
        found[blocked].append(ItemRef(id=blocker_id, title=title))
    return dict(found)


def _now() -> ColumnElement[datetime]:
    return cast(clock.now(), DateTime(timezone=True))


def your_today() -> ColumnElement[date]:
    """The day it is where you are."""
    return func.jess_your_day(_now(), type_=Date)


async def coming_times(session: AsyncSession, ids: Sequence[UUID] | None = None) -> Sequence[_Row]:
    """The blocks under way or to come, of these items or of all, the earliest first; one with only its day comes last in it."""
    block = PlannedBlock
    day = func.coalesce(block.on_date, func.jess_your_day(block.starts_at, type_=Date))
    query = (
        select(block.item_id, block.starts_at, block.on_date, (day == your_today()).label("today"))
        .where(or_(block.ends_at > _now(), block.on_date >= your_today()))
        .order_by(day, block.starts_at.asc().nulls_last(), block.id)
    )
    if ids is not None:
        query = query.where(block.item_id.in_(ids))
    return (await session.execute(query)).all()


async def read_tree(session: AsyncSession, item_ids: Sequence[UUID] | None = None) -> Tree:
    """These items with all they are in and all that is under them, or every item; never what is dropped."""
    wait = (WaitingOn.item_id == Item.id) & WaitingOn.closed_at.is_(None)
    columns = (Item.id, Item.parent_id, Item.space_id, Item.title, Item.preset, Item.state, Item.status, Item.owner)
    more = (Item.priority, Item.due, Item.estimate_min, Item.plan_from, Item.jess_paused, Item.created_at)
    more += (Item.done_kind,)
    query = select(*columns, *more, Item.done_at, WaitingOn.who, WaitingOn.chase_on).outerjoin(WaitingOn, wait)
    query = query.where(Item.status != Status.DROPPED).order_by(Item.id)
    if item_ids is not None:
        query = query.where(Item.id.in_(_around(item_ids)))
    rows = (await session.execute(query)).all()
    ids = [row.id for row in rows if row.status in OPEN_STATUSES]
    return Tree(rows, await open_blockers(session, ids), await coming_times(session, ids))


async def next_steps(session: AsyncSession, item_ids: Sequence[UUID]) -> dict[UUID, NextStep]:
    """The next step of each of these that has something under it, in as many queries for one as for thousands."""
    if not item_ids:
        return {}
    tree = await read_tree(session, item_ids)
    found = {each: tree.next_step(each) for each in item_ids if each in tree.rows}
    return {each: step for each, step in found.items() if step is not None}
