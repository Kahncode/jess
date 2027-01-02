"""
The work done for a goal (D204): all that serves it or is under it, at any depth, by the time each task takes.

Its tasks are the items with nothing in them, each counted once however many ways lead to it. A repeating one counts
each time it was done, and the times due that weren't.
"""

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset, Status
from jess.commands.items.lists import UNKNOWN_MIN
from jess.commands.items.next_step import Tree
from jess.db.item_models import ItemLink
from jess.db.series_models import Occurrence, Series

GOALS = (Preset.GOAL, Preset.OBJECTIVE)


@dataclass
class Work:
    done_min: int = 0
    total_min: int = 0
    # When each task, or each time of a repeating one, was done
    done_at: list[datetime] = field(default_factory=list)

    @property
    def is_any(self) -> bool:
        return self.total_min > 0


@dataclass
class _Times:
    """Those of a repeating item, up to today."""

    done_at: list[datetime] = field(default_factory=list)
    still_due: int = 0


@dataclass(frozen=True)
class Served:
    """Every item, with what serves what."""

    tree: Tree
    # By what is served
    serving: dict[UUID, list[UUID]]
    # Those with a number of their own, which are key results and no work
    measured: frozenset[UUID]
    times: dict[UUID, _Times]

    def all_for(self, goal_id: UUID) -> set[UUID]:
        found, left = {goal_id}, [goal_id]
        while left:
            each = left.pop()
            for below in (*self.tree.under.get(each, ()), *self.serving.get(each, ())):
                if below in self.tree.rows and below not in found:
                    found.add(below)
                    left.append(below)
        return found - {goal_id}

    def work_for(self, goal_id: UUID) -> Work:
        work = Work()
        for each in self.tasks_for(goal_id):
            self._count(work, each)
        return work

    def tasks_for(self, goal_id: UUID) -> set[UUID]:
        return {each for each in self.all_for(goal_id) if self._is_task(each)}

    def branches(self, goal_id: UUID) -> list[UUID]:
        """What it goes forward by: what is in it, then what serves it or a goal in it. The oldest first in each."""
        inside = sorted(self.tree.under.get(goal_id, ()))
        found, goals = dict.fromkeys(inside), [goal_id]
        for each in goals:
            for below in (*sorted(self.tree.under.get(each, ())), *self.serving.get(each, ())):
                found.setdefault(below)
                if self.tree.rows[below].preset in GOALS and below not in goals:
                    goals.append(below)
        return list(found)

    def _is_task(self, item_id: UUID) -> bool:
        row = self.tree.rows[item_id]
        has_parts = bool(self.tree.under.get(item_id)) or bool(self.serving.get(item_id))
        return not has_parts and row.preset not in GOALS and item_id not in self.measured and row.state == "active"

    def _count(self, work: Work, item_id: UUID) -> None:
        row = self.tree.rows[item_id]
        minutes, times = row.estimate_min or UNKNOWN_MIN, self.times.get(item_id)
        is_done = row.status == Status.DONE
        if times is None:
            done_at, left = [row.done_at] if is_done else [], 0 if is_done else 1
        else:
            done_at, left = times.done_at, 0 if is_done else max(times.still_due, 1)
        work.done_at += done_at
        work.done_min += minutes * len(done_at)
        work.total_min += minutes * (len(done_at) + left)


async def read_served(session: AsyncSession, tree: Tree, measured: Collection[UUID], today: date) -> Served:
    links = select(ItemLink.to_item_id, ItemLink.from_item_id).where(ItemLink.kind == "serves").order_by(ItemLink.id)
    serving: dict[UUID, list[UUID]] = defaultdict(list)
    for served, by in await session.execute(links):
        if by in tree.rows:
            serving[served].append(by)
    return Served(tree, dict(serving), frozenset(measured), await _times(session, today))


async def _times(session: AsyncSession, today: date) -> dict[UUID, _Times]:
    query = select(Series.item_id, Series.stopped_at, Occurrence.status, Occurrence.due_on, Occurrence.done_at)
    query = query.join(Occurrence, Occurrence.series_id == Series.id).order_by(Occurrence.due_at, Occurrence.id)
    found: dict[UUID, _Times] = defaultdict(_Times)
    rows: Sequence = (await session.execute(query.where(Occurrence.status.in_(("open", "done"))))).all()
    for row in rows:
        times = found[row.item_id]
        if row.status == "done":
            times.done_at.append(row.done_at)
        elif row.stopped_at is None and row.due_on <= today:
            times.still_due += 1
    return dict(found)
