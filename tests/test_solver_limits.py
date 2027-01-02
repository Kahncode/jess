"""A daily limit that is "when possible" gives way for urgent work only (features §7, D205)."""

from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from jess.solver import Plan, Week, solve
from jess.solver.types import BreakPerHour, Limit, Objective, Priority, Strength, Task, WhyNot
from tests.solver_weeks import WEEKDAYS, at, block, broken, busy, daily, left_out, named, placed, task, week

ALWAYS, ASK_FIRST, WHEN_POSSIBLE = Strength
DAYS = daily(WEEKDAYS, 9, 18)
FRIDAY = at(4, 18)


def six_hours(strength: Strength = WHEN_POSSIBLE, **given: Any) -> Limit:  # noqa: ANN401 - a limit's own fields
    said = {"spans": daily(WEEKDAYS, 0, 24), "minutes": 360, "counts_meetings": True} | given
    return Limit(id=named("day"), strength=strength, only_for_urgent=strength is WHEN_POSSIBLE, **said)


def over(plan: Plan) -> list[tuple[int | None, frozenset[UUID]]]:
    return [(each.minutes or each.tasks, each.task_ids) for each in plan.over_limit]


@pytest.mark.parametrize("strength", Strength)
def test_a_day_is_longer_for_what_is_due_and_only_when_the_limit_is_a_wish(strength: Strength) -> None:
    """32 h due on Friday, with 30 h within the limit until then: what isn't due has no place."""
    tasks = task("report", 32 * 60, allowed=DAYS, due=FRIDAY, splittable=True), task("sort", 60, allowed=DAYS)
    full = week(*tasks, rules=(six_hours(strength),))

    plan = solve(full)

    assert plan == solve(full)
    assert left_out(plan, "sort").minutes == 60
    if strength is WHEN_POSSIBLE:
        assert placed(plan, "report", "sort") == {"report"}
        assert sum(minutes or 0 for minutes, _ in over(plan)) == 120
        assert {ids for _, ids in over(plan)} == {frozenset({named("report")})}
    else:
        assert over(plan) == []
        assert left_out(plan, "report").minutes == 120
        assert broken(full, plan) == []


MONDAY = daily([0], 9, 18)


@pytest.mark.parametrize(
    ("first", "second", "there", "longer"),
    [
        # What can wait makes room for what is due, and a day is longer for no other reason
        ({"due": at(0, 18)}, {}, {"first"}, 0),
        ({"due": at(0, 18)}, {"objective": Objective.THIS_WEEK}, {"first"}, 0),
        ({"due": at(0, 18)}, {"due": at(0, 18)}, {"first", "second"}, 120),
        ({"due": at(0, 7)}, {"priority": Priority.URGENT}, {"first", "second"}, 120),
        # Urgent work comes after the objectives, so the day has both
        ({"priority": Priority.URGENT}, {"objective": Objective.THIS_WEEK}, {"first", "second"}, 120),
        ({"priority": Priority.URGENT}, {"priority": Priority.HIGH}, {"first"}, 0),
        # What urgent work waits for is as urgent
        ({"priority": Priority.URGENT, "waits_for": {named("second")}}, {}, {"first", "second"}, 120),
    ],
)
def test_who_a_day_is_longer_for(first: dict[str, Any], second: dict[str, Any], there: set[str], longer: int) -> None:
    """Two tasks of 4 h on a day of 6."""
    tasks = [task(name, 240, allowed=MONDAY, **given) for name, given in (("first", first), ("second", second))]
    plan = solve(week(*tasks, rules=(six_hours(),)))

    assert placed(plan, "first", "second") == there
    assert sum(minutes or 0 for minutes, _ in over(plan)) == longer


def test_a_day_over_its_limit_already_says_by_how_much_in_all() -> None:
    """7 h of meetings, and an hour that is due."""
    due = task("quote", 60, allowed=MONDAY, due=at(0, 18))
    plan = solve(week(due, busy=(busy(0, 9, 16),), rules=(six_hours(),)))
    assert over(plan) == [(120, frozenset({named("quote")}))]


def test_a_limit_in_tasks_counts_them() -> None:
    tasks = [task(name, 60, allowed=MONDAY, due=at(0, 18)) for name in ("a", "b", "c")]
    plan = solve(week(*tasks, rules=(six_hours(minutes=None, max_tasks=2, counts_meetings=False),)))
    assert over(plan) == [(1, frozenset(map(named, "abc")))]


def test_a_task_longer_than_the_limit_says_which_rule_is_against_it() -> None:
    plan = solve(week(task("long", 420, allowed=DAYS), rules=(six_hours(),)))
    assert (left_out(plan, "long").why, left_out(plan, "long").rules) == (WhyNot.RULES, (named("day"),))


@st.composite
def _full_weeks(draw: st.DrawFn) -> Week:
    """More work than two days of six hours have, none of it due or urgent."""
    tasks = [
        Task(
            id=named(f"task {index}"),
            minutes=draw(st.integers(6, 40)) * 10,
            allowed=daily(range(2), 9, 20),
            priority=draw(st.none() | st.sampled_from([Priority.HIGH, Priority.MEDIUM, Priority.LOW])),
            objective=draw(st.none() | st.sampled_from(Objective)),
            splittable=draw(st.booleans()),
        )
        for index in range(draw(st.integers(5, 7)))
    ]
    starts = draw(st.lists(st.tuples(st.integers(0, 1), st.integers(9, 18)), max_size=4))
    current = [(index, *draw(st.tuples(st.integers(0, 1), st.integers(9, 18)))) for index in range(3)]
    return week(
        *tasks,
        now=at(0, 8) + timedelta(hours=draw(st.integers(0, 8))),
        busy=tuple(busy(day, hour, hour + 1.5) for day, hour in starts),
        pinned=(block("task 4", 1, 12, 13),),
        current=tuple(block(f"task {index}", day, hour, hour + 2) for index, day, hour in current),
        rules=(
            six_hours(spans=daily(range(2), 0, 24)),
            BreakPerHour(id=named("hourly"), strength=WHEN_POSSIBLE, break_minutes=5),
        ),
    )


@settings(max_examples=20, deadline=None)
@given(_full_weeks())
def test_work_that_is_neither_due_nor_urgent_never_makes_a_day_longer(full: Week) -> None:
    plan = solve(full)

    firm = six_hours(ALWAYS, spans=daily(range(2), 0, 24))
    assert broken(full.model_copy(update={"rules": (firm, *full.rules[1:])}), plan) == []
    assert plan.over_limit == ()
