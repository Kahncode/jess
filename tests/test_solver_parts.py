"""The solver's blocks (tech §3.6): the parts of a task, the gaps and breaks between blocks, and limits."""

from typing import Any

import pytest
from ortools.sat.python import cp_model

from jess.solver import solve
from jess.solver.breaks_model import BreaksModel
from jess.solver.model import WeekModel
from jess.solver.neighbourhoods import Neighbourhood
from jess.solver.problem import make_problem
from jess.solver.score import score
from jess.solver.types import (
    BreakPerHour,
    Exempt,
    Gap,
    Limit,
    LongestTask,
    LongestWithoutBreak,
    Objective,
    Priority,
    Rule,
    Strength,
    Why,
    WhyNot,
)
from tests.solver_weeks import at, block, broken, busy, daily, left_out, minutes, named, placed, span, task, times, week

ALWAYS, ASK_FIRST, WHEN_POSSIBLE = Strength


def test_a_task_that_can_be_split_takes_the_time_around_meetings() -> None:
    meeting = busy(0, 10, 10.5)
    plan = solve(week(task("long", 90, splittable=True), task("whole", 90), busy=(meeting,)))

    assert times(plan, "long") == [(at(0, 9), at(0, 10)), (at(0, 10, 30), at(0, 11))]
    assert left_out(plan, "whole").why is WhyNot.BUSY


_SLOTS = tuple(span(0, hour, hour + 0.75) for hour in (9, 10, 11, 12))


@pytest.mark.parametrize(
    ("length", "given", "lengths"),
    [
        (180, {"allowed": _SLOTS}, [45, 45, 45, 45]),
        (45, {"allowed": (span(0, 9, 9.5), span(0, 10, 10.5))}, [30, 15]),
        (75, {"allowed": (span(0, 9, 9.75), span(0, 10, 10.5))}, [45, 30]),
    ],
    ids=["slots shorter than an hour", "a short rest", "slots of different lengths"],
)
def test_a_split_task_is_cut_to_the_time_there_is(length: int, given: dict[str, Any], lengths: list[int]) -> None:
    plan = solve(week(task("a", length, splittable=True, **given)))

    assert [minutes(*each) for each in times(plan, "a")] == lengths
    assert not plan.not_placed


def test_a_split_task_is_cut_to_the_time_other_work_leaves() -> None:
    """Its own time has room for parts of the usual size, so only the plan shows that they don't fit."""
    first = task("first", 60, allowed=daily([0], 9, 10), priority=Priority.URGENT)
    second = task("second", 75, allowed=daily([0], 10.75, 12), priority=Priority.URGENT)
    plan = solve(week(first, second, task("a", 90, allowed=daily([0], 9, 12.75), splittable=True)))

    assert times(plan, "a") == [(at(0, 10), at(0, 10, 45)), (at(0, 12), at(0, 12, 45))]


@pytest.mark.parametrize(
    ("allowed", "taken", "why"),
    [(_SLOTS, (), WhyNot.NOT_ALLOWED), (daily([0], 9, 13), (busy(0, 11, 12),), WhyNot.BUSY)],
)
def test_the_rest_of_a_split_task_says_why(allowed: Any, taken: Any, why: WhyNot) -> None:  # noqa: ANN401 - a week's
    out = left_out(solve(week(task("a", 240, allowed=allowed, splittable=True), busy=taken)), "a")

    assert (out.minutes, out.why) == (60, why)


@pytest.mark.parametrize(
    "rule",
    [
        LongestWithoutBreak(id=named("rule"), strength=ASK_FIRST, minutes=120, break_minutes=10),
        Gap(id=named("rule"), strength=ASK_FIRST, minutes=15, tasks=frozenset({named("a"), named("b")})),
        Gap(id=named("rule"), strength=ASK_FIRST, minutes=15, tasks=frozenset({named("a")})),
    ],
    ids=["break", "gap", "gap of the other task"],
)
def test_one_exception_is_enough_between_two_planned_tasks(rule: Rule) -> None:
    asked = week(
        task("a", 120, allowed=daily([0], 9, 12), priority=Priority.HIGH),
        task("b", allowed=daily([0], 9, 12)),
        busy=(busy(0, 12, 13),),
        rules=(rule,),
    )
    out = left_out(solve(asked), "b")
    assert out.way_out is not None
    assert (out.why, out.way_out.rule_id, out.way_out.starts_at) == (WhyNot.FULL, rule.id, at(0, 11))

    # Your yes for either of the two
    for name in ("a", "b"):
        allowed = asked.model_copy(update={"exceptions": frozenset([Exempt(rule_id=rule.id, task_id=named(name))])})
        plan = solve(allowed)
        assert placed(plan, "a", "b") == {"a", "b"}
        assert broken(allowed, plan) == []
        assert {each.rule_id for each in plan.relaxed} == {rule.id}


def test_an_objective_has_blocks_of_its_own_for_the_time_beyond_its_tasks() -> None:
    goal = task("goal", 120, objective=Objective.THIS_WEEK)
    plan = solve(week(goal, task("step", 90, part_of=goal.id), task("other", 30, priority=Priority.URGENT)))

    assert sum(minutes(*each) for each in times(plan, "goal")) == 30
    assert {each.why for each in plan.blocks} == {Why.OBJECTIVE}
    assert left_out(plan, "other").why is WhyNot.FULL


def test_breaks_come_after_two_hours_and_after_long_work() -> None:
    without = LongestWithoutBreak(id=named("two hours"), strength=ALWAYS, minutes=120, break_minutes=10)
    hourly = BreakPerHour(id=named("hourly"), strength=ALWAYS, break_minutes=5)
    tasks = [task(f"t{index}", 60, allowed=daily([0], 9, 14)) for index in range(4)]
    plan = solve(week(*tasks, rules=(without, hourly)))
    starts = sorted(each.starts_at for each in plan.blocks)
    assert starts == [at(0, 9), at(0, 10), at(0, 11, 10), at(0, 12, 10)]

    # Deep work of almost two hours, with the hourly rule only
    plan = solve(
        week(
            task("deep", 110, allowed=daily([0], 9, 10.9), priority=Priority.URGENT),
            task("next", 30, allowed=daily([0], 9, 14)),
            rules=(hourly,),
        )
    )
    assert times(plan, "next") == [(at(0, 11), at(0, 11, 30))]


@pytest.mark.parametrize("strength", [ALWAYS, WHEN_POSSIBLE])
def test_parts_that_touch_are_one_block_for_the_hourly_break(strength: Strength) -> None:
    hourly = BreakPerHour(id=named("hourly"), strength=strength, break_minutes=5)
    plan = solve(week(task("a", 120, splittable=True), rules=(hourly,)))

    assert times(plan, "a") == [(at(0, 9), at(0, 11))]
    assert not plan.not_placed
    assert not plan.relaxed


def test_two_tasks_that_touch_are_two_blocks_for_the_hourly_break() -> None:
    hourly = BreakPerHour(id=named("hourly"), strength=ALWAYS, break_minutes=5)
    tasks = task("a", splittable=True), task("b", splittable=True)
    assert solve(week(*tasks, rules=(hourly,))).not_placed

    plan = solve(week(*tasks, rules=(hourly.model_copy(update={"strength": WHEN_POSSIBLE}),)))
    assert not plan.not_placed
    assert [each.rule_id for each in plan.relaxed] == [hourly.id]


@pytest.mark.parametrize(
    ("blocks", "kept"),
    [
        ([("a", 0), ("a", 12)], True),
        ([("b", 0), ("a", 12), ("a", 24)], False),
        ([("a", 0), ("a", 14), ("b", 27)], False),
        ([("a", 0), ("b", 14)], True),
    ],
    ids=["its own part before", "another task before that", "too short a break", "a break"],
)
def test_the_last_block_planned_again_is_judged_as_the_whole_plan(blocks: list[tuple[str, int]], kept: bool) -> None:  # noqa: FBT001 - what is expected
    """Blocks of an hour, by their first step from 9:00. The model plans the last one, around those that stay."""
    names = [name for name, _ in blocks]
    tasks = [task(n, 60 * names.count(n), splittable=True, allowed=daily([0], 9, 14)) for n in sorted({*names})]
    hourly = BreakPerHour(id=named("hourly"), strength=ALWAYS, break_minutes=10)
    current = tuple(block(name, 0, 9 + step / 12, 10 + step / 12) for name, step in blocks)
    problem = make_problem(week(*tasks, rules=(hourly,), current=current))
    starts = tuple(part.current for part in problem.parts)
    last = max(start for start in starts if start is not None)
    window = ((last, problem.hi),)
    again = Neighbourhood(problem, starts, window, 0)
    model = WeekModel(again.problem)
    BreaksModel(model, window)
    model.cp.add(model.placed[0] == 1)
    model.cp.add(model.starts[0] == last)

    assert len(again.indexes) == 1
    assert (cp_model.CpSolver().solve(model.cp) == cp_model.OPTIMAL) == kept
    assert (score(problem, starts).refused == 0) == kept


def test_a_full_day_counts_meetings_and_the_breaks_work_earns() -> None:
    limit = Limit(id=named("day"), strength=ALWAYS, spans=daily([0, 1], 0, 24), minutes=180, counts_meetings=True)
    hourly = BreakPerHour(id=named("hourly"), strength=WHEN_POSSIBLE, break_minutes=5)
    tasks = [task(name, 60, allowed=daily([0], 9, 18)) for name in ("a", "b")]
    given: dict[str, Any] = {"busy": (busy(0, 9, 10),)}

    assert placed(solve(week(*tasks, rules=(limit,), **given)), "a", "b") == {"a", "b"}
    assert len(placed(solve(week(*tasks, rules=(limit, hourly), **given)), "a", "b")) == 1


def test_a_gap_is_kept_after_a_pinned_block_too() -> None:
    """The fuller the week is of blocks you moved, the more it matters."""
    gap = Gap(id=named("gap"), strength=ALWAYS, minutes=15, tasks=frozenset({named("a")}))
    given: dict[str, Any] = {"pinned": (block("a", 0, 9, 10),)}
    assert times(solve(week(task("a"), task("b", 45), rules=(gap,), **given)), "b") == [(at(0, 10, 15), at(0, 11))]

    soft = gap.model_copy(update={"strength": WHEN_POSSIBLE})
    plan = solve(week(task("a"), task("b"), rules=(soft,), **given))
    assert times(plan, "b") == [(at(0, 10), at(0, 11))]
    assert [each.rule_id for each in plan.relaxed] == [gap.id]

    firm = gap.model_copy(update={"strength": ASK_FIRST})
    asked = week(task("a"), task("b"), rules=(firm,), **given)
    out = left_out(solve(asked), "b")
    assert out.way_out is not None
    assert (out.why, out.rules, out.way_out.rule_id) == (WhyNot.RULES, (gap.id,), gap.id)
    # Your yes for either of the two
    for name in ("a", "b"):
        allowed = frozenset([Exempt(rule_id=gap.id, task_id=named(name))])
        plan = solve(asked.model_copy(update={"exceptions": allowed}))
        assert times(plan, "b") == [(at(0, 10), at(0, 11))]
        assert [each.rule_id for each in plan.relaxed] == [gap.id]


@pytest.mark.parametrize("strength", [ALWAYS, WHEN_POSSIBLE])
def test_a_gap_is_not_asked_inside_a_task_in_parts(strength: Strength) -> None:
    gap = Gap(id=named("gap"), strength=strength, minutes=15, tasks=frozenset({named("a")}))
    plan = solve(week(task("a", 120, splittable=True), rules=(gap,)))

    assert times(plan, "a") == [(at(0, 9), at(0, 11))]
    assert not plan.relaxed


def test_the_longest_task_gives_way_for_one_that_can_be_split() -> None:
    """An hour to fill, where parts of 20 minutes with a space between them would leave some of it out."""
    rule = LongestTask(id=named("rule"), strength=WHEN_POSSIBLE, minutes=20)
    split = task("a", splittable=True, allowed=daily([0], 9, 10))
    hour = [(at(0, 9), at(0, 10))]
    plan = solve(week(split, rules=(rule,)))
    assert times(plan, "a") == hour
    assert [(each.rule_id, each.starts_at, each.ends_at) for each in plan.relaxed] == [(rule.id, *hour[0])]
    # It is kept where there is time
    assert not solve(week(split.model_copy(update={"allowed": daily([0], 9, 11)}), rules=(rule,))).relaxed

    firm = rule.model_copy(update={"strength": ASK_FIRST})
    out = left_out(solve(week(split, rules=(firm,))), "a")
    assert out.way_out is not None
    assert (out.minutes, out.way_out.rule_id, out.way_out.starts_at) == (20, rule.id, at(0, 9))

    allowed = frozenset([Exempt(rule_id=rule.id, task_id=named("a"))])
    plan = solve(week(split, rules=(firm,), exceptions=allowed))
    assert times(plan, "a") == hour
    assert [each.rule_id for each in plan.relaxed] == [rule.id]


def test_the_rest_of_a_pinned_task_is_no_other_task() -> None:
    limit = Limit(id=named("one"), strength=ALWAYS, spans=daily([0], 0, 24), max_tasks=1)
    pinned = (block("a", 0, 9, 10),)
    plan = solve(week(task("a", 90, splittable=True), task("b", 15), pinned=pinned, rules=(limit,)))

    assert times(plan, "a") == [(at(0, 9), at(0, 10)), (at(0, 10), at(0, 10, 30))]
    assert not times(plan, "b")
