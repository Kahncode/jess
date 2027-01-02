"""
Next quarter's objectives (features §10, D208): what is suggested, by code, and what you keep.

Those of the last quarter that weren't reached come first. Then, for each goal for the year, the part of its way that this
quarter is for: of its own number, else of its key results' numbers, else each project for it that has an end. Nothing is
made until you keep it.
"""

from collections.abc import Iterator
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel

from jess.commands.goals.common import Method, plain_number
from jess.commands.goals.measuring import NewMeasure
from jess.commands.goals.standing import Going
from jess.commands.goals.views import Goals, GoalView
from jess.commands.items.common import OPEN_STATUSES, DoneKind, ItemRef, Preset, ReviewRhythm
from jess.commands.items.time_boxes import is_quarter, last_day
from jess.commands.reviews.goals.quarters import (
    HowItWent,
    Quarters,
    how_it_went,
    objectives_of,
    over,
    served_years,
    yearly,
)

# Beside those not reached, which all come back
_MOST_NEW = 10
# From this far to go on, a number is rounded to a whole one
_FAR = 10


class WhyObjective(StrEnum):
    NOT_REACHED = "not_reached"
    GOAL = "goal"


class SuggestedObjective(BaseModel):
    # What it is made from, by which it is kept or left: the objective itself, or a goal, a key result or a project
    source_id: UUID
    why: WhyObjective
    title: str
    # The goals for the year it is for. Of one not reached, none when it was for none
    serves: list[ItemRef]
    # What it is to reach by the end of the quarter. None: the work done for it, or as the objective has it
    measure: NewMeasure | None
    # The objective not reached, as it is
    goal: GoalView | None
    # Its title or its measure may be someone else's words
    untrusted: bool


class NextQuarter(BaseModel):
    # Its first day
    quarter: date
    # Those you kept, and any other you have for that quarter
    objectives: list[GoalView]
    suggestions: list[SuggestedObjective]


def next_quarter_of(goals: Goals, quarters: Quarters, said: dict[UUID, HowItWent], left: set[UUID]) -> NextQuarter:
    """Whether a title is someone else's words isn't known here: `read_next_quarter` adds it."""
    objectives = objectives_of(goals, quarters.planned)
    again = [each for each in objectives_of(goals, quarters.last) if each not in left and _is_open(goals, each)]
    views = {each: goals.view(each) for each in again}
    not_reached = [each for each in again if said.get(each, how_it_went(views[each])) is not HowItWent.REACHED]
    suggestions = [
        SuggestedObjective(
            source_id=each,
            why=WhyObjective.NOT_REACHED,
            title=views[each].title,
            serves=served_years(goals, each),
            measure=None,
            goal=views[each],
            untrusted=False,
        )
        for each in not_reached
    ]
    new = [each for each in _new(goals, quarters, objectives) if each.source_id not in left]
    return NextQuarter(
        quarter=quarters.planned,
        objectives=[goals.view(each) for each in objectives],
        suggestions=[*suggestions, *new[:_MOST_NEW]],
    )


def goals_ahead(goals: Goals, quarters: Quarters) -> list[UUID]:
    """The goals for the year that the quarter planned is a part of, those behind first."""
    ends = set(over(goals, quarters))

    def begins(item_id: UUID) -> date:
        return goals.items[item_id].time_box_start or date.min

    ahead = [each for each in yearly(goals) if each not in ends and begins(each) <= last_day(quarters.planned)]
    return sorted(ahead, key=lambda each: goals.number(each).going is not Going.BEHIND)


def _is_open(goals: Goals, item_id: UUID) -> bool:
    row = goals.served.tree.rows.get(item_id)
    return row is not None and row.status in OPEN_STATUSES and row.state == "active"


def _new(goals: Goals, quarters: Quarters, objectives: list[UUID]) -> Iterator[SuggestedObjective]:
    known: set[UUID] = set()
    for goal_id in goals_ahead(goals, quarters):
        inside = goals.served.all_for(goal_id)
        # What the objectives of that quarter for this goal go by already
        mine = [each for each in objectives if each in inside]
        taken = {goals.known[each].measure.name for each in mine if each in goals.known}
        for source_id in _sources(goals, goal_id, inside):
            row = goals.served.tree.rows[source_id]
            measure = None
            if source_id in goals.known:
                measure = _part_of_the_way(goals, source_id, goal_id, quarters)
                if measure is None or measure.name in taken:
                    continue
            elif any(source_id in goals.served.all_for(each) for each in mine):
                continue
            if source_id not in known:
                known.add(source_id)
                yield SuggestedObjective(
                    source_id=source_id,
                    why=WhyObjective.GOAL,
                    title=f"Finish {row.title}" if measure is None else _titled(measure),
                    serves=[ItemRef(id=goal_id, title=goals.items[goal_id].title)],
                    measure=measure,
                    goal=None,
                    untrusted=measure is not None and goals.known[source_id].measure.tainted,
                )


def _sources(goals: Goals, goal_id: UUID, inside: set[UUID]) -> list[UUID]:
    if goal_id in goals.known:
        return [goal_id]
    rows, ready = goals.served.tree.rows, [each for each in sorted(inside) if _is_open(goals, each)]

    def is_key_result(item_id: UUID) -> bool:
        item = goals.items.get(item_id)
        return item is not None and item_id in goals.known and not is_quarter(item.time_box_start, item.time_box_end)

    if numbers := [each for each in ready if is_key_result(each)]:
        return numbers
    projects = [each for each in ready if rows[each].preset == Preset.PROJECT]
    # One in another is a part of it
    tops = [each for each in projects if not any(up in projects for up in list(goals.served.tree.line(each))[1:])]
    return [each for each in tops if rows[each].done_kind == DoneKind.FINITE]


def _titled(measure: NewMeasure) -> str:
    unit = f" {measure.unit}" if measure.unit else ""
    return f"{measure.name}: {plain_number(measure.target)}{unit}"


def _part_of_the_way(goals: Goals, source_id: UUID, goal_id: UUID, quarters: Quarters) -> NewMeasure | None:
    """From where it is to where an even pace has it at the quarter's end. None: nobody said where it is, or reached."""
    number, measure = goals.number(source_id), goals.known[source_id].measure
    at = number.value if number.value is not None else number.start
    if at is None or number.going is Going.REACHED:
        return None
    ends_on = number.ends_on or goals.items[goal_id].time_box_end
    whole = ((ends_on or date.min) - quarters.planned).days + 1
    days = (last_day(quarters.planned) - quarters.planned).days + 1
    start, target = Decimal(str(at)), measure.target
    by_then = target if whole <= days else start + (target - start) * days / whole
    step = Decimal(1) if measure.method == Method.DERIVED or abs(target - start) >= _FAR else Decimal("0.1")
    rounded = by_then.quantize(step, ROUND_HALF_UP)
    if rounded == start or whole <= days:
        rounded = target if whole <= days else min((start + step, start - step), key=lambda each: abs(target - each))
    return NewMeasure(
        name=measure.name,
        unit=measure.unit,
        start=start,
        target=rounded,
        method=Method(measure.method),
        asked_every=None if measure.asked_every is None else ReviewRhythm(measure.asked_every),
        page=measure.page,
        tool_id=measure.tool_id,
        arguments=measure.arguments,
        every_min=measure.every_min,
    )
