"""Goals as they are read: where each is, where it should be by now, and how it goes (features §3)."""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.goals.common import GoalNotFoundError, Method, Source, made_for
from jess.commands.goals.standing import Going, Line
from jess.commands.goals.work import GOALS, Served, read_served
from jess.commands.items.common import OPEN_STATUSES, ItemRef, ReviewRhythm, Status
from jess.commands.items.next_step import Tree, read_tree
from jess.commands.series import clock
from jess.db.goal_models import Measure, MeasureLook, MeasureReading
from jess.db.item_models import Item

_PERCENT = 100
_MOST_READINGS = 100


class MeasureView(BaseModel):
    name: str
    unit: str | None
    # Where it starts, as it was set. Null: at its first reading
    start: float | None
    method: Method
    asked_every: ReviewRhythm | None
    page: str | None
    tool_id: UUID | None
    # What that tool is asked for, to set the measure again as it is
    arguments: dict[str, Any] | None
    every_min: int | None
    # Why its script read nothing at its last look: the value is then the one before. Null while it reads
    cannot_read: str | None
    # Its words may be someone else's
    untrusted: bool


class GoalNumber(ItemRef):
    """A goal with its number. Without a measure, that is the work done for it, in % of all there is."""

    status: Status
    going: Going
    # Null: nobody said it yet, or nothing serves the goal
    value: float | None
    start: float | None
    target: float
    # Where a straight line from the start to the date has it today. Null without a date
    should_be: float | None
    starts_on: date
    ends_on: date | None
    # When the value was read or said, however long ago. Null for one counted now
    read_at: datetime | None
    # Null: the work done
    measure: MeasureView | None
    # It has no measure, and no task serves it
    nothing_serves: bool


class GoalView(GoalNumber):
    # The goals in it, each with its own number
    key_results: list[GoalNumber]


class ReadingView(BaseModel):
    value: float
    source: Source
    read_at: datetime


class GoalDetail(GoalView):
    # The latest first
    readings: list[ReadingView]


@dataclass(frozen=True)
class _Known:
    """A measure with what was read of it, the oldest first."""

    measure: Measure
    readings: Sequence[MeasureReading]
    # None too when the last look was of another page or service, as after an undo
    look: MeasureLook | None


@dataclass(frozen=True)
class Goals:
    """All of them, read at once."""

    items: Mapping[UUID, Item]
    known: Mapping[UUID, _Known]
    served: Served
    today: date
    zone: ZoneInfo

    def number(self, item_id: UUID) -> GoalNumber:
        item, known = self.items[item_id], self.known.get(item_id)
        return self._by_work(item) if known is None else self._by_measure(item, known)

    def view(self, item_id: UUID) -> GoalView:
        inside = [each for each in self.served.tree.under.get(item_id, ()) if each in self.items]
        return GoalView(**dict(self.number(item_id)), key_results=[self.number(each) for each in sorted(inside)])

    def behind(self) -> list[UUID]:
        """The open ones behind, the first to be reached first."""
        found = [self.number(each) for each, item in self.items.items() if item.status in OPEN_STATUSES]
        late = [each for each in found if each.going is Going.BEHIND]
        return [each.id for each in sorted(late, key=lambda each: (each.ends_on or date.max, each.id))]

    def _line(self, item: Item, start: Fraction, target: Fraction, first: date | None = None) -> Line:
        starts_on = first or item.time_box_start or item.created_at.astimezone(self.zone).date()
        return Line(start, target, starts_on, item.time_box_end or item.due)

    def _by_work(self, item: Item) -> GoalNumber:
        work = self.served.work_for(item.id)
        value = Fraction(_PERCENT * work.done_min, work.total_min) if work.is_any else None
        line = self._line(item, Fraction(0), Fraction(_PERCENT))
        return self._told(item, line, value, start=line.start, nothing_serves=not work.is_any)

    def _by_measure(self, item: Item, known: _Known) -> GoalNumber:
        measure, readings = known.measure, known.readings
        start, first, value, read_at = measure.start, None, None, None
        if measure.method == Method.DERIVED:
            # Each task is one step towards the target, up or down
            begins, done = Fraction(start or 0), self._tasks_done(item)
            value = begins - done if measure.target < begins else begins + done
        elif readings:
            value, read_at = Fraction(readings[-1].value), readings[-1].read_at
            if start is None:
                # Its first reading is the start, in time too
                start, first = readings[0].value, readings[0].read_at.astimezone(self.zone).date()
            if known.look is not None and known.look.read_at is not None:
                read_at = max(read_at, known.look.read_at)
        target = Fraction(measure.target)
        line = self._line(item, Fraction(target if start is None else start), target, first)
        why = None if known.look is None else known.look.why
        return self._told(
            item, line, value, start=None if start is None else line.start, read_at=read_at, measure=_view(measure, why)
        )

    def _tasks_done(self, item: Item) -> int:
        since = item.time_box_start
        done = self.served.work_for(item.id).done_at
        return sum(since is None or each.astimezone(self.zone).date() >= since for each in done)

    def _told(  # noqa: PLR0913 - what a goal says
        self,
        item: Item,
        line: Line,
        value: Fraction | None,
        *,
        start: Fraction | None,
        read_at: datetime | None = None,
        measure: MeasureView | None = None,
        nothing_serves: bool = False,
    ) -> GoalNumber:
        is_known = start is not None
        # It started at its target: there is no way to go
        at_target = is_known and line.start == line.target
        going = Going.REACHED if at_target else line.going(value, self.today) if is_known else Going.UNKNOWN
        return GoalNumber(
            id=item.id,
            title=item.title,
            status=Status(item.status),
            going=going,
            value=_rounded(value),
            start=_rounded(start),
            target=float(line.target),
            should_be=_rounded(line.should_be(self.today)) if is_known else None,
            starts_on=line.starts_on,
            ends_on=line.ends_on,
            read_at=read_at,
            measure=measure,
            nothing_serves=nothing_serves,
        )


def _rounded(value: Fraction | None) -> float | None:
    return None if value is None else round(float(value), 6)


def _view(measure: Measure, why: str | None) -> MeasureView:
    fields = {name: getattr(measure, name) for name in MeasureView.model_fields if hasattr(measure, name)}
    return MeasureView(**fields, cannot_read=why, untrusted=measure.tainted)


async def read_all(session: AsyncSession, now: datetime | None = None, tree: Tree | None = None) -> Goals:
    """Every goal that isn't dropped, and anything else with a measure. `tree`: every item, when it was read already."""
    zone, tree = await zone_or_utc(session), tree or await read_tree(session)
    today = (now or clock.now()).astimezone(zone).date()
    known = await _known(session)
    wanted = select(Item).where(Item.status != Status.DROPPED, or_(Item.preset.in_(GOALS), Item.id.in_(known)))
    items = (await session.scalars(wanted.order_by(Item.id).execution_options(populate_existing=True))).all()
    served = await read_served(session, tree, known.keys(), today)
    return Goals({each.id: each for each in items}, known, served, today, zone)


async def _known(session: AsyncSession) -> dict[UUID, _Known]:
    readings: dict[UUID, list[MeasureReading]] = defaultdict(list)
    for each in await session.scalars(select(MeasureReading).order_by(MeasureReading.read_at, MeasureReading.id)):
        readings[each.measure_id].append(each)
    query = select(Measure, MeasureLook).outerjoin(MeasureLook, MeasureLook.measure_id == Measure.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).all()
    return {
        measure.item_id: _Known(
            measure, readings[measure.id], look if look is not None and look.made_for == made_for(measure) else None
        )
        for measure, look in rows
    }


async def list_goals(session: AsyncSession, statuses: Collection[Status] = OPEN_STATUSES) -> list[GoalView]:
    """The goals in no other goal, and what else is measured outside one, the oldest first."""
    goals = await read_all(session)
    inside = {each for goal in goals.items for each in goals.served.tree.under.get(goal, ())}
    return [goals.view(each) for each, item in goals.items.items() if item.status in statuses and each not in inside]


async def list_numbers(session: AsyncSession) -> list[GoalNumber]:
    """Every open goal, whatever it is in, and what else is measured, the oldest first."""
    goals = await read_all(session)
    return [goals.number(each) for each, item in goals.items.items() if item.status in OPEN_STATUSES]


async def read_goal(session: AsyncSession, item_id: UUID) -> GoalDetail:
    goals = await read_all(session)
    if item_id not in goals.items:
        raise GoalNotFoundError
    known = goals.known.get(item_id)
    latest = list(reversed(known.readings))[:_MOST_READINGS] if known is not None else []
    readings = [
        ReadingView(value=float(each.value), source=Source(each.source), read_at=each.read_at) for each in latest
    ]
    return GoalDetail(**dict(goals.view(item_id)), readings=readings)
