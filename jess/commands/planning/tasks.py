"""
What gets planned (features §7): every active, unfinished task, yours or together, that isn't waiting or blocked.

Nor one put off three times, until you said what is in the way (`settled.asked_about`).

A task is what has nothing under it. Something with tasks under it is planned only when it is an objective of the weeks
planned: its tasks share that, and it gets blocks of its own for the time its length has beyond theirs (tech §3.5).
"""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import DoneKind, Mode, Owner, Preset, Status
from jess.commands.objectives.weeks import WEEK, earlier_week, same_week
from jess.commands.pace.ratios import Ratios, corrected
from jess.commands.pace.reading import read_ratios
from jess.commands.planning.settled import asked_about
from jess.commands.series.engine import OccurrenceStatus
from jess.commands.series.rules import comes_at
from jess.db.item_models import Item, ItemLink
from jess.db.planning_models import WeekObjective
from jess.db.series_models import Occurrence, Series
from jess.solver.types import Objective, Priority

_TO_DO = (Status.NOT_STARTED, Status.PLANNED, Status.IN_PROGRESS)
_DAY = timedelta(days=1)

type _Item = Any


@dataclass(frozen=True)
class Wanted:
    """A task to plan, by what its item says: where it may be and what is left of it come after."""

    id: UUID
    title: str
    # As the item says it; `due_at` is that day's end, or when its occurrence must be done
    due: date | None
    due_at: datetime | None
    # Not before: its occurrence comes then, or you moved it to a later week
    from_at: datetime | None
    # The week you moved it to, by its first day
    plan_from: date | None
    priority: Priority | None
    # As it was said: what a plan gives it is its `length`
    estimate: int | None
    splittable: bool
    # Never moved once it has a block
    fixed: bool
    repeats: bool
    objective: Objective | None
    part_of: UUID | None
    waits_for: frozenset[UUID]
    # For something with tasks under it: the length of those that aren't planned here, done ones included
    elsewhere: int = 0
    has_tasks: bool = False
    mode: Mode | None = None
    # How long such things take against what is said
    ratio: float = 1.0

    @property
    def length(self) -> int | None:
        """How long it takes, as far as Jess knows (D201)."""
        return None if self.estimate is None else corrected(self.estimate, self.ratio)


@dataclass
class _Items:
    rows: dict[UUID, _Item]
    objectives: dict[UUID, Objective]
    blockers: dict[UUID, set[UUID]]
    asked_about: frozenset[UUID]
    under: dict[UUID, list[UUID]] = field(default_factory=lambda: defaultdict(list))

    def __post_init__(self) -> None:
        for row in self.rows.values():
            if row.parent_id is not None:
                self.under[row.parent_id].append(row.id)

    def above(self, item_id: UUID) -> Iterator[UUID]:
        parent = self.rows[item_id].parent_id
        while parent is not None and parent in self.rows:
            yield parent
            parent = self.rows[parent].parent_id

    def project_of(self, item_id: UUID) -> UUID | None:
        """The nearest one above it."""
        return next((each for each in self.above(item_id) if self.rows[each].preset == Preset.PROJECT), None)

    def to_do(self, item_id: UUID) -> bool:
        row = self.rows[item_id]
        mine = row.state == "active" and row.status in _TO_DO and row.owner in (Owner.YOU, Owner.TOGETHER)
        held = any(self.rows[each].status in (Status.PAUSED, Status.WAITING) for each in self.above(item_id))
        return mine and not held and item_id not in self.asked_about

    def waits_for(self, item_id: UUID) -> frozenset[UUID]:
        """
        The unfinished items it, or something it is under, comes after.

        Something in a project that waits for a task of its own doesn't wait for that task: only the project does.
        """
        found = {each for each in self.blockers.get(item_id, ()) if self._is_open(each)}
        for one in self.above(item_id):
            waited = (each for each in self.blockers.get(one, ()) if self._is_open(each))
            found |= {each for each in waited if one not in self.above(each)}
        return frozenset(found)

    def _is_open(self, item_id: UUID) -> bool:
        """Dropped ones aren't among the rows."""
        return item_id in self.rows and self.rows[item_id].status != Status.DONE

    def planned(self, repeating: dict[UUID, Any]) -> set[UUID]:
        """Without those that wait for something that isn't planned either: they are blocked."""
        found = {
            each
            for each, row in self.rows.items()
            if self.to_do(each)
            and (each in self.objectives if self.under[each] else each in repeating or row.done_kind == DoneKind.FINITE)
        }
        while blocked := {each for each in found if not self.waits_for(each) <= found}:
            found -= blocked
        return found

    def lengths_elsewhere(self, item_id: UUID, planned: set[UUID]) -> int:
        """Of the tasks under it that aren't planned with it."""
        left, total = list(self.under[item_id]), 0
        while left:
            each = left.pop()
            if each in planned:
                continue
            left += self.under[each]
            total += 0 if self.under[each] else self.rows[each].estimate_min or 0
        return total


async def read_wanted(session: AsyncSession, first: date, weeks: int, zone: ZoneInfo) -> list[Wanted]:
    """The tasks to plan in so many weeks from their first day, the oldest first."""
    columns = (Item.id, Item.parent_id, Item.title, Item.state, Item.status, Item.owner, Item.done_kind, Item.due)
    more = (Item.priority, Item.estimate_min, Item.splittable, Item.fixed, Item.plan_from, Item.mode, Item.preset)
    # The dropped ones count for nothing; the finished ones took some of the time of what they are under
    query = select(*columns, *more).where(Item.status != Status.DROPPED).order_by(Item.id)
    rows = {row.id: row for row in await session.execute(query)}
    items = _Items(
        rows, await _objectives(session, first, weeks), await read_blockers(session), await asked_about(session)
    )
    repeating = await read_occurrences(session)
    planned, ratios = items.planned(repeating), await read_ratios(session)
    return [
        _wanted(items, rows[each], repeating.get(each), planned, zone, ratios)
        for each in rows
        # One that repeats, with nothing open, has nothing to do yet
        if each in planned and (each not in repeating or repeating[each] is not None)
    ]


def _wanted(  # noqa: PLR0913, PLR0917 - the item, and all that says how it is planned
    items: _Items,
    row: _Item,
    occurrence: Any,  # noqa: ANN401
    planned: set[UUID],
    zone: ZoneInfo,
    ratios: Ratios,
) -> Wanted:
    due, due_at, from_at = row.due, None, None
    if occurrence is not None:
        due = occurrence.due_on
        due_at = occurrence.latest
        from_at = occurrence.earliest or occurrence.due_at
    if due is not None and due_at is None:
        due_at = comes_at(due + _DAY, None, zone)
    if row.plan_from is not None:
        later = comes_at(row.plan_from, None, zone)
        from_at = max(from_at, later) if from_at else later
    has_tasks, mode = bool(items.under[row.id]), Mode(row.mode) if row.mode else None
    return Wanted(
        id=row.id,
        title=row.title,
        due=due,
        due_at=due_at,
        from_at=from_at,
        plan_from=row.plan_from,
        priority=Priority(row.priority) if row.priority else None,
        estimate=row.estimate_min,
        splittable=row.splittable,
        fixed=row.fixed,
        repeats=occurrence is not None,
        objective=items.objectives.get(row.id),
        part_of=next((each for each in items.above(row.id) if each in planned), None),
        waits_for=items.waits_for(row.id),
        elsewhere=items.lengths_elsewhere(row.id, planned) if has_tasks else 0,
        has_tasks=has_tasks,
        mode=mode,
        ratio=ratios.of(mode, items.project_of(row.id)),
    )


async def _objectives(session: AsyncSession, first: date, weeks: int) -> dict[UUID, Objective]:
    chosen = or_(*(same_week(first + index * WEEK) for index in range(weeks)))
    here = set((await session.execute(select(WeekObjective.item_id).where(chosen))).scalars())
    query = select(WeekObjective.item_id).where(WeekObjective.item_id.in_(here), earlier_week(first))
    before = set((await session.execute(query)).scalars())
    return {each: Objective.CARRIED_OVER if each in before else Objective.THIS_WEEK for each in here}


async def read_blockers(session: AsyncSession) -> dict[UUID, set[UUID]]:
    """What each item comes after, by its own links, finished or not."""
    found: dict[UUID, set[UUID]] = defaultdict(set)
    query = select(ItemLink.from_item_id, ItemLink.to_item_id).where(ItemLink.kind == "blocks")
    for blocker, blocked in await session.execute(query):
        found[blocked].add(blocker)
    return found


async def read_occurrences(session: AsyncSession) -> dict[UUID, Any]:
    """Each repeating item's current occurrence, its oldest open one, or None."""
    repeating = select(Series.item_id).where(Series.stopped_at.is_(None))
    found: dict[UUID, Any] = dict.fromkeys((await session.execute(repeating)).scalars())
    row = Occurrence
    query = (
        select(Series.item_id, row.due_on, row.due_at, row.earliest, row.latest)
        .join(Series, Series.id == row.series_id)
        .where(Series.stopped_at.is_(None), row.status == OccurrenceStatus.OPEN)
        .order_by(Series.item_id, row.due_at, row.id)
        .ext(distinct_on(Series.item_id))
    )
    return found | {each.item_id: each for each in await session.execute(query)}
