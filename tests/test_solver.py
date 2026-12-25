"""The solver (tech §3.6): the order of importance, the reasons it gives, and what it never does."""

from datetime import date, datetime, time, timedelta
from itertools import pairwise
from typing import Any

import pytest

from jess.solver import Plan, Week, solve
from jess.solver.types import (
    BreakPerHour,
    Busy,
    Exempt,
    Gap,
    Limit,
    LongestTask,
    LongestWithoutBreak,
    NotPlaced,
    Objective,
    Outside,
    Priority,
    Rule,
    Span,
    Strength,
    Task,
    TaskBlock,
    Why,
    WhyNot,
    Within,
)
from tests.solver_weeks import MONDAY, at, broken, daily, local, minutes, named, span

ALWAYS, ASK_FIRST, WHEN_POSSIBLE = Strength
PERIOD = Span(starts_at=at(0, 0), ends_at=at(7, 0))


def task(name: str, length: int | None = 60, **given: Any) -> Task:  # noqa: ANN401 - a task's own fields
    """Allowed on Monday from 9:00 to 11:00 when not said."""
    return Task.model_validate({"id": named(name), "minutes": length, "allowed": daily([0], 9, 11)} | given)


def week(*tasks: Task, **given: Any) -> Week:  # noqa: ANN401 - a week's own fields
    return Week.model_validate({"period": PERIOD, "now": at(0, 8), "tasks": tasks} | given)


def busy(day: int, starts: float, ends: float, *, is_meeting: bool = True) -> Busy:
    return Busy(**dict(span(day, starts, ends)), is_meeting=is_meeting)


def block(name: str, day: int, starts: float, ends: float) -> TaskBlock:
    return TaskBlock(task_id=named(name), **dict(span(day, starts, ends)))


def times(plan: Plan, name: str) -> list[tuple[datetime, datetime]]:
    return [(each.starts_at, each.ends_at) for each in plan.blocks if each.task_id == named(name)]


def placed(plan: Plan, *names: str) -> set[str]:
    return {name for name in names if times(plan, name)}


def left_out(plan: Plan, name: str) -> NotPlaced:
    return next(each for each in plan.not_placed if each.task_id == named(name))


def test_the_same_week_gives_the_same_plan() -> None:
    crowded = week(
        *(task(f"t{index}", 25 + 10 * (index % 5), allowed=daily([0, 1], 9, 13)) for index in range(8)),
        rules=(LongestWithoutBreak(id=named("break"), strength=WHEN_POSSIBLE, minutes=90, break_minutes=10),),
    )

    assert solve(crowded) == solve(crowded)


# The order of importance


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({"due": at(2, 0)}, {"objective": Objective.CARRIED_OVER, "priority": Priority.URGENT}),
        ({"objective": Objective.CARRIED_OVER}, {"objective": Objective.THIS_WEEK, "priority": Priority.URGENT}),
        ({"objective": Objective.THIS_WEEK}, {"priority": Priority.URGENT}),
        # Due after the period: it can wait
        ({"objective": Objective.THIS_WEEK}, {"due": at(9, 0), "priority": Priority.URGENT}),
        ({"priority": Priority.URGENT}, {"priority": Priority.HIGH, "due": at(8, 0)}),
        ({"priority": Priority.LOW, "due": at(8, 0)}, {"priority": Priority.LOW, "due": at(12, 0)}),
        # Overdue comes first, when both can't be in time
        ({"due": at(-3, 0)}, {"due": at(6, 0)}),
    ],
    ids=[
        "due, carried over",
        "carried over, new",
        "objective, urgent",
        "objective, due later",
        "priority",
        "slack",
        "overdue",
    ],
)
def test_what_matters_more_has_the_time_there_is(first: dict[str, Any], second: dict[str, Any]) -> None:
    plan = solve(week(task("second", 120, **second), task("first", 120, **first)))

    assert placed(plan, "first", "second") == {"first"}
    assert left_out(plan, "second").why is WhyNot.FULL


def test_what_more_important_work_waits_for_comes_with_it() -> None:
    needs = task("report", due=at(0, 11), waits_for={named("figures")})
    plan = solve(week(task("other", priority=Priority.URGENT), task("figures", priority=Priority.LOW), needs))

    assert times(plan, "figures") == [(at(0, 9), at(0, 10))]
    assert times(plan, "report") == [(at(0, 10), at(0, 11))]


def test_a_soft_rule_gives_way_before_a_task_is_left_out_and_a_firm_one_does_not() -> None:
    soft = Outside(id=named("rule"), strength=WHEN_POSSIBLE, spans=daily([0], 10, 11), tasks=frozenset({named("b")}))
    tasks = (task("a", allowed=daily([0], 9, 10)), task("b"))

    plan = solve(week(*tasks, rules=(soft,)))
    assert placed(plan, "a", "b") == {"a", "b"}
    assert [(each.rule_id, each.task_ids) for each in plan.relaxed] == [(soft.id, {named("b")})]

    firm = soft.model_copy(update={"strength": ASK_FIRST})
    plan = solve(week(*tasks, rules=(firm,)))
    out = left_out(plan, "b")
    assert out.way_out is not None
    assert (out.way_out.rule_id, out.way_out.starts_at) == (firm.id, at(0, 10))

    allowed = frozenset([Exempt(rule_id=firm.id, task_id=named("b"))])
    plan = solve(week(*tasks, rules=(firm,), exceptions=allowed))
    assert times(plan, "b") == [(at(0, 10), at(0, 11))]
    assert [each.rule_id for each in plan.relaxed] == [firm.id]


def test_blocks_stay_where_they_are_unless_what_matters_more_needs_the_time() -> None:
    current = (block("a", 0, 10, 11),)
    assert [each.kept for each in solve(week(task("a"), current=current)).blocks] == [True]

    urgent = task("urgent", priority=Priority.URGENT, allowed=daily([0], 10, 11))
    plan = solve(week(task("a"), urgent, current=current))
    assert times(plan, "urgent") == [(at(0, 10), at(0, 11))]
    assert times(plan, "a") == [(at(0, 9), at(0, 10))]


def test_flexible_work_makes_room_for_what_has_one_time() -> None:
    """The first of them takes the only place of the second when tasks are placed one by one."""
    flexible = task("flexible", priority=Priority.HIGH, allowed=daily([0, 1], 9, 10))
    plan = solve(week(flexible, task("call", priority=Priority.LOW, allowed=daily([0], 9, 10))))

    assert placed(plan, "flexible", "call") == {"flexible", "call"}


# Parts of a task, breaks and limits


def test_a_task_that_can_be_split_takes_the_time_around_meetings() -> None:
    meeting = busy(0, 10, 10.5)
    plan = solve(week(task("long", 90, splittable=True), task("whole", 90), busy=(meeting,)))

    assert times(plan, "long") == [(at(0, 9), at(0, 10)), (at(0, 10, 30), at(0, 11))]
    assert left_out(plan, "whole").why is WhyNot.BUSY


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


def test_a_full_day_counts_meetings_and_the_breaks_work_earns() -> None:
    limit = Limit(id=named("day"), strength=ALWAYS, spans=daily([0, 1], 0, 24), minutes=180, counts_meetings=True)
    hourly = BreakPerHour(id=named("hourly"), strength=WHEN_POSSIBLE, break_minutes=5)
    tasks = [task(name, 60, allowed=daily([0], 9, 18)) for name in ("a", "b")]
    given: dict[str, Any] = {"busy": (busy(0, 9, 10),)}

    assert placed(solve(week(*tasks, rules=(limit,), **given)), "a", "b") == {"a", "b"}
    assert len(placed(solve(week(*tasks, rules=(limit, hourly), **given)), "a", "b")) == 1


# What didn't fit


@pytest.mark.parametrize(
    ("given", "why"),
    [
        ({"length": None}, WhyNot.NO_LENGTH),
        ({"waits_for": {named("elsewhere")}}, WhyNot.WAITS),
        ({"length": 150}, WhyNot.NOT_ALLOWED),
        ({"allowed": daily([1], 9, 10)}, WhyNot.BUSY),
        ({"allowed": daily([2], 9, 10)}, WhyNot.RULES),
        ({"allowed": daily([3], 9, 10)}, WhyNot.FULL),
    ],
    ids=str,
)
def test_each_task_left_out_says_why(given: dict[str, Any], why: WhyNot) -> None:
    rule = Outside(id=named("rule"), strength=ALWAYS, spans=daily([2], 0, 24))
    more = task("more", priority=Priority.URGENT, allowed=daily([3], 9, 10))
    plan = solve(week(task("out", given.pop("length", 60), **given), more, busy=(busy(1, 9, 10),), rules=(rule,)))
    out = left_out(plan, "out")

    assert out.why is why
    assert out.way_out is None
    assert out.rules == ((rule.id,) if why is WhyNot.RULES else ())
    assert out.waits_for == ({named("elsewhere")} if why is WhyNot.WAITS else set())


@pytest.mark.parametrize(
    "rule",
    [
        Within(id=named("rule"), strength=ASK_FIRST, spans=daily([1], 9, 10)),
        Gap(id=named("rule"), strength=ASK_FIRST, minutes=15),
        Limit(id=named("rule"), strength=ASK_FIRST, spans=daily([0], 0, 24), minutes=45),
        Limit(id=named("rule"), strength=ASK_FIRST, spans=daily([0], 0, 24), max_tasks=1),
        LongestTask(id=named("rule"), strength=ASK_FIRST, minutes=45),
        LongestWithoutBreak(id=named("rule"), strength=ASK_FIRST, minutes=90, break_minutes=10),
    ],
    ids=lambda rule: rule.kind,
)
def test_the_exception_that_would_make_a_task_fit(rule: Rule) -> None:
    """An hour between a meeting and a pinned block fits, but for one firm rule."""
    given: dict[str, Any] = {"busy": (busy(0, 8, 9),), "pinned": (block("pinned", 0, 10, 10.5),)}
    asked = week(task("a", allowed=daily([0], 9, 10)), rules=(rule,), **given)
    out = left_out(solve(asked), "a")
    assert out.way_out is not None
    assert (out.why, out.way_out.rule_id, out.way_out.starts_at) == (WhyNot.RULES, rule.id, at(0, 9))

    allowed = frozenset([Exempt(rule_id=rule.id, task_id=named("a"))])
    plan = solve(asked.model_copy(update={"exceptions": allowed}))
    assert times(plan, "a") == [(at(0, 9), at(0, 10))]
    assert rule.id in {each.rule_id for each in plan.relaxed}


def test_an_exception_for_one_task_leaves_the_others_as_they_are() -> None:
    """The rule keeps the other in parts of 20 minutes: those in the plan are still in the way."""
    rule = LongestTask(id=named("rule"), strength=ASK_FIRST, minutes=20)
    other = task("other", 60, allowed=daily([0], 9, 10.25), splittable=True, priority=Priority.URGENT)
    whole = task("whole", 30, allowed=(*daily([0], 9, 10.25), *daily([1], 9, 10)))
    plan = solve(week(other, whole, rules=(rule,)))
    out = left_out(plan, "whole")

    assert len(times(plan, "other")) == 3
    assert out.way_out is not None
    assert out.way_out.starts_at == at(1, 9)


def test_a_pinned_block_on_an_appointment_is_reported_and_stays() -> None:
    pinned, meeting = block("a", 0, 9, 10), busy(0, 9.5, 10)
    plan = solve(week(task("a"), pinned=(pinned,), busy=(meeting,)))

    assert [(each.why, each.starts_at) for each in plan.blocks] == [(Why.PINNED, at(0, 9))]
    assert [(each.pinned, each.other) for each in plan.collisions] == [(pinned, meeting)]


# Clock changes


@pytest.mark.parametrize("sunday", [MONDAY.replace(month=3, day=29), MONDAY.replace(month=10, day=25)], ids=str)
def test_hours_stay_local_when_the_clocks_change(sunday: date) -> None:
    """Madrid changes at 03:00 on that Sunday: its night has an hour less, or one more."""
    zone, days = "Europe/Madrid", (sunday - timedelta(days=1), sunday)
    night = local(zone, sunday, [0], time(1), time(4))
    mornings = local(zone, days[0], range(3), time(9), time(10))
    hours = 2 if sunday.month == 3 else 4
    tasks = [
        *(task(f"night {index}", 60, allowed=night) for index in range(4)),
        *(task(f"morning {index}", 60, allowed=mornings) for index in range(3)),
    ]
    period = Span(starts_at=mornings[0].starts_at - timedelta(hours=9), ends_at=mornings[-1].ends_at)
    asked = Week(period=period, now=period.starts_at, tasks=tuple(tasks))
    plan = solve(asked)

    assert broken(asked, plan) == []
    assert len(placed(plan, *(f"night {index}" for index in range(4)))) == hours
    starts = sorted(each.starts_at for each in plan.blocks if each.starts_at in {m.starts_at for m in mornings})
    assert [minutes(*pair) / 60 for pair in pairwise(starts)] == ([23, 24] if hours == 2 else [25, 24])
