"""What the solver never does (tech §3.6), on random weeks."""

from datetime import timedelta
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from jess.solver import Week, solve
from jess.solver.types import (
    BreakPerHour,
    Busy,
    Exempt,
    Gap,
    Limit,
    LongestTask,
    LongestWithoutBreak,
    Near,
    Objective,
    Outside,
    Priority,
    Rule,
    Span,
    Strength,
    Task,
    TaskBlock,
    Why,
    Within,
)
from tests.solver_weeks import PERIOD, at, block, broken, daily, minutes, named

_quarters = st.integers(0, 3 * 24 * 4 - 1)
_strengths = st.sampled_from(Strength)
_KINDS = (Within, Outside, Gap, Limit, LongestTask, LongestWithoutBreak, BreakPerHour)
_NAMES = [f"task {index}" for index in range(6)]
_ways = st.sampled_from([0, 0, 10, 35])
_scopes = st.none() | st.frozensets(st.sampled_from([named(name) for name in _NAMES]), min_size=1)


@st.composite
def _spans(draw: st.DrawFn, longest: int = 48) -> Span:
    """In the first three days, off the 5 minutes at times."""
    start = at(0, 0) + timedelta(minutes=15 * draw(_quarters) + draw(st.sampled_from([0, 0, 7])))
    return Span(starts_at=start, ends_at=start + timedelta(minutes=15 * draw(st.integers(1, longest))))


@st.composite
def _rules(draw: st.DrawFn, index: int, kinds: tuple[type[Rule], ...] = _KINDS) -> Rule:
    said: dict[str, Any] = {"id": named(f"rule {index}"), "strength": draw(_strengths), "tasks": draw(_scopes)}
    length = st.integers(1, 40).map(lambda each: each * 5)
    spans = st.lists(_spans(), min_size=1, max_size=3).map(tuple)
    kind = draw(st.sampled_from(kinds))
    if kind in {Within, Outside}:
        said |= {"spans": draw(spans)}
    elif kind is Limit:
        most = {"minutes": draw(length)} if draw(st.booleans()) else {"max_tasks": draw(st.integers(1, 3))}
        said |= {"spans": draw(spans), "counts_meetings": draw(st.booleans())} | most
    elif kind is BreakPerHour:
        said |= {"break_minutes": draw(st.sampled_from([5, 10]))}
    else:
        said |= {"minutes": draw(length)}
        said |= {"break_minutes": draw(st.sampled_from([5, 10, 30]))} if kind is LongestWithoutBreak else {}
    return kind.model_validate(said)


@st.composite
def _tasks(draw: st.DrawFn, index: int) -> Task:
    return Task(
        id=named(_NAMES[index]),
        minutes=draw(st.none() | st.integers(1, 200)),
        allowed=tuple(draw(st.lists(_spans(), max_size=3))),
        due=draw(st.none() | _quarters.map(lambda each: at(0, 0, 15 * each))),
        priority=draw(st.none() | st.sampled_from(Priority)),
        splittable=draw(st.booleans()),
        waits_for=draw(st.frozensets(st.sampled_from([named(name) for name in _NAMES]), max_size=1)),
        objective=draw(st.none() | st.sampled_from(Objective)),
        part_of=draw(st.none() | st.sampled_from([named(name) for name in _NAMES])),
        travel_there=draw(_ways),
        travel_back=draw(_ways),
    )


_exempt = st.builds(
    Exempt,
    rule_id=st.sampled_from([named(f"rule {index}") for index in range(4)]),
    task_id=st.sampled_from([named(name) for name in _NAMES]),
)


_near = st.lists(
    st.builds(
        Near,
        one=st.sampled_from([named(name) for name in _NAMES[:3]]),
        other=st.sampled_from([named(name) for name in _NAMES[3:]]),
        minutes=st.sampled_from([0, 5]),
    ),
    max_size=3,
    unique_by=lambda each: (each.one, each.other),
).map(tuple)


@st.composite
def _weeks(draw: st.DrawFn) -> Week:
    tasks = tuple(draw(_tasks(index)) for index in range(draw(st.integers(1, len(_NAMES)))))
    rules = tuple(draw(_rules(index)) for index in range(draw(st.integers(0, 4))))
    blocks = st.builds(
        lambda each, name: TaskBlock(task_id=named(name), **dict(each)), _spans(longest=8), st.sampled_from(_NAMES)
    )
    return Week(
        period=Span(starts_at=at(0, 0), ends_at=at(3, 0)),
        now=at(0, 0) + timedelta(minutes=draw(st.integers(-60, 24 * 60))),
        tasks=tasks,
        busy=tuple(
            Busy(**dict(each), is_meeting=draw(st.booleans())) for each in draw(st.lists(_spans(longest=8), max_size=5))
        ),
        pinned=tuple(draw(st.lists(blocks, max_size=2))),
        current=tuple(draw(st.lists(blocks, max_size=3))),
        rules=rules,
        exceptions=draw(st.frozensets(_exempt, max_size=2)),
        near=draw(_near),
    )


@st.composite
def _crowded_mornings(draw: st.DrawFn) -> Week:
    """More work than time around a pinned block, so that the rules between blocks matter."""
    between = (Gap, LongestTask, LongestWithoutBreak, BreakPerHour)
    lengths = st.integers(4, 18).map(lambda each: each * 5)
    tasks = [
        Task(
            id=named(name),
            minutes=draw(lengths),
            allowed=daily([0], 9, 13),
            splittable=draw(st.booleans()),
            travel_there=draw(_ways),
            travel_back=draw(_ways),
        )
        for name in _NAMES
    ]
    return Week(
        period=PERIOD,
        now=at(0, 8),
        tasks=tuple(tasks),
        pinned=(block(draw(st.sampled_from(_NAMES)), 0, 10, 10.5),),
        rules=tuple(draw(_rules(index, between)) for index in range(draw(st.integers(1, 2)))),
        exceptions=draw(st.frozensets(_exempt, max_size=2)),
        near=draw(_near),
    )


@settings(max_examples=40, deadline=None)
@given(_crowded_mornings())
def test_the_rules_between_blocks_hold_when_time_is_short(week: Week) -> None:
    assert broken(week, solve(week)) == []


@settings(max_examples=60, deadline=None)
@given(_weeks())
def test_no_plan_does_what_it_never_may(week: Week) -> None:
    """No collision, nothing in the past, no pinned block moved, no hard rule broken, no firm one without your yes."""
    plan = solve(week)

    assert broken(week, plan) == []
    whole = {each.id for each in week.tasks} - {each.task_id for each in plan.not_placed}
    for each in week.tasks:
        if each.id in whole and each.minutes and not any(other.part_of == each.id for other in week.tasks):
            mine = [block for block in plan.blocks if block.task_id == each.id]
            assert any(block.why is Why.PINNED for block in mine) or (
                each.minutes <= sum(minutes(block.starts_at, block.ends_at) for block in mine) < each.minutes + 5
            )
