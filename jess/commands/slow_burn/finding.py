"""
What you never get to (tech §3.13): the tasks and projects of yours nothing happened to for 4 weeks, best first.

Going down from the top, what is found stands for all that is in it, so a project untouched as a whole is found once,
with its next step. What happened to anything under it happened to it too; what it is in being chosen or planned counts
for it.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.items.common import ItemRef, Owner, Preset, Priority
from jess.commands.items.next_step import Step, Tree, read_tree
from jess.commands.series import clock
from jess.commands.slow_burn.touches import Touch, Touched, added_by_work, read_touches
from jess.db.models import Space
from jess.db.series_models import Series
from jess.db.slow_burn_models import SlowBurn

QUIET_FOR = timedelta(weeks=4)
# What a week holds of such work, for when to start on something due: one sitting of two hours
_MINUTES_A_WEEK = 120
# Points, one for each 4 weeks it waited up to half a year: age comes first, and the others can make up for it
_MOST_FOR_AGE = 6
_FOR_PRIORITY = {Priority.URGENT: 3, Priority.HIGH: 2, Priority.MEDIUM: 1}
_FOR_AN_EARLY_START = 3


class NeverGotTo(BaseModel):
    item: ItemRef
    preset: Preset
    space_id: UUID
    # What it is in
    parent: ItemRef | None
    # The last thing that happened to it, or to anything in it, and when: nothing did since
    last: Touch
    since: datetime
    # Whether it ever had a time
    was_planned: bool
    priority: Priority | None
    # The first due date of it and of what is open in it, and when to start for it
    due: date | None
    start_by: date | None
    # What is left of it, in minutes, if its estimates say
    left_min: int | None
    passed_over: int
    # What to do of it: None when it has nothing under it to do
    step: Step | None


@dataclass(frozen=True)
class _Known:
    tree: Tree
    touches: dict[UUID, dict[Touch, datetime]]
    spaces: frozenset[UUID]
    repeating: frozenset[UUID]
    marks: dict[UUID, tuple[int, bool]]
    # Added by Jess as it worked on a task: nothing that happened to what they are in
    added_by_work: frozenset[UUID]
    now: datetime
    today: date

    def is_left_alone(self, item_id: UUID) -> bool:
        return self.marks.get(item_id, (0, False))[1]

    def is_yours(self, item_id: UUID) -> bool:
        """Yours to do, now, and not coming back by itself at a time it has already."""
        row = self.tree.rows[item_id]
        later = row.plan_from is not None and row.plan_from > self.today
        return row.owner in (Owner.YOU, Owner.TOGETHER) and item_id not in self.repeating and not later

    def is_out(self, item_id: UUID) -> bool:
        """Never brought up, with all that is in it."""
        return self.is_left_alone(item_id) or self.tree.rows[item_id].jess_paused or self.tree.is_held(item_id)

    def usable(self, item_id: UUID) -> bool:
        return self.is_yours(item_id) and not any(self.is_out(each) for each in self.tree.line(item_id))

    def last(self, item_id: UUID) -> Touched:
        _, *above = self.tree.line(item_id)
        under = [
            found
            for each in self.tree.everything_under(item_id)
            for found in self._of(each)
            if found.how is not Touch.ADDED or each not in self.added_by_work
        ]
        shared = [found for each in above for found in self._of(each) if found.how in (Touch.CHOSEN, Touch.PLANNED)]
        return max((*self._of(item_id), *under, *shared), key=lambda found: found.at)

    def _of(self, item_id: UUID) -> Iterator[Touched]:
        return (Touched(at, how) for how, at in self.touches.get(item_id, {}).items())


async def _read(session: AsyncSession) -> _Known:
    now, zone = clock.now(), await zone_or_utc(session)
    spaces = await session.scalars(select(Space.id).where(Space.slow_burn))
    repeating = await session.scalars(select(Series.item_id).where(Series.stopped_at.is_(None)))
    marks = await session.execute(select(SlowBurn.item_id, SlowBurn.passed_over, SlowBurn.left_alone))
    return _Known(
        tree=await read_tree(session),
        touches=await read_touches(session, zone),
        spaces=frozenset(spaces),
        repeating=frozenset(repeating),
        marks={item_id: (passed_over, left_alone) for item_id, passed_over, left_alone in marks},
        added_by_work=await added_by_work(session),
        now=now,
        today=now.astimezone(zone).date(),
    )


def _found(known: _Known, item_ids: Iterable[UUID]) -> Iterator[NeverGotTo]:
    tree = known.tree
    for each in item_ids:
        if known.is_out(each):
            continue
        row, step = tree.rows[each], tree.step(each, known.usable)
        fits = row.preset in (Preset.TASK, Preset.PROJECT) and known.is_yours(each)
        if fits and (tree.is_leaf(each) or step) and (last := known.last(each)).at <= known.now - QUIET_FOR:
            yield _never_got_to(known, each, last, step)
        else:
            yield from _found(known, tree.under[each])


def _never_got_to(known: _Known, item_id: UUID, last: Touched, step: Step | None) -> NeverGotTo:
    tree, row = known.tree, known.tree.rows[item_id]
    parent = tree.rows.get(row.parent_id)
    whole = (item_id, *tree.everything_under(item_id))
    leaves = [tree.rows[each] for each in whole if tree.is_leaf(each)]
    left = sum(leaf.estimate_min or 0 for leaf in leaves) or row.estimate_min
    due = min((each.due for each in (row, *leaves) if each.due is not None), default=None)
    weeks = max(1, -(-(left or 0) // _MINUTES_A_WEEK))
    return NeverGotTo(
        item=ItemRef(id=row.id, title=row.title),
        preset=row.preset,
        space_id=row.space_id,
        parent=None if parent is None else ItemRef(id=parent.id, title=parent.title),
        last=last.how,
        since=last.at,
        was_planned=any(Touch.PLANNED in known.touches.get(each, {}) for each in whole),
        priority=row.priority,
        due=due,
        start_by=None if due is None else due - timedelta(weeks=weeks),
        left_min=left,
        passed_over=known.marks.get(item_id, (0, False))[0],
        step=step,
    )


def _points(found: NeverGotTo, now: datetime, today: date) -> int:
    age = min((now - found.since) // QUIET_FOR, _MOST_FOR_AGE)
    priority = 0 if found.priority is None else _FOR_PRIORITY.get(found.priority, 0)
    starts_soon = found.start_by is not None and found.start_by <= today + QUIET_FOR
    return age + priority + (_FOR_AN_EARLY_START if starts_soon else 0)


async def never_got_to(session: AsyncSession) -> list[NeverGotTo]:
    """All of it, in the spaces it is on for, the best candidate first. The same number of queries for any number."""
    known = await _read(session)
    tops = [row.id for row in known.tree.rows.values() if row.parent_id not in known.tree.rows]
    found = _found(known, (each for each in tops if known.tree.rows[each].space_id in known.spaces))
    return sorted(found, key=lambda each: (-_points(each, known.now, known.today), each.since, each.item.id))


async def is_never_got_to(session: AsyncSession, item_id: UUID) -> bool:
    """Whether it is found itself, or is the next step of what is."""
    found = await never_got_to(session)
    return any(item_id == each.item.id or (each.step is not None and item_id == each.step.id) for each in found)
