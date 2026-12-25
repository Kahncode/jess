"""Regression weeks for the solver, rebuilt from the Hermes analysis with invented tasks, and a week of 60 tasks."""

from datetime import datetime, time
from time import perf_counter
from uuid import UUID

from jess.solver import Week, solve
from jess.solver.types import (
    BreakPerHour,
    Busy,
    Gap,
    Limit,
    LongestWithoutBreak,
    Objective,
    Outside,
    Priority,
    Rule,
    Span,
    Strength,
    Task,
    Why,
    Within,
)
from tests.solver_weeks import EVERY_DAY, MONDAY, WEEKDAYS, at, broken, daily, local, named, span

ALWAYS, ASK_FIRST, WHEN_POSSIBLE = Strength
_ZONE = "Europe/Madrid"


def _on(days: range | list[int], starts: str, ends: str) -> tuple[Span, ...]:
    return local(_ZONE, MONDAY, days, time.fromisoformat(starts), time.fromisoformat(ends))


def _taken(days: range | list[int], starts: str, ends: str, *, is_meeting: bool = False) -> list[Busy]:
    return [Busy(**dict(each), is_meeting=is_meeting) for each in _on(days, starts, ends)]


_WORK = _on(WEEKDAYS, "09:00", "18:00")
_PERSONAL = (*_on(WEEKDAYS, "18:00", "20:00"), *_on(WEEKDAYS, "20:30", "23:00"), *_on([5, 6], "09:00", "20:00"))
_DAYS = tuple(_on([day], "00:00", "00:00")[0] for day in EVERY_DAY)
_FRIDAY = _on([4], "09:00", "18:00")[0].ends_at


def _task(
    name: str, length: int, allowed: tuple[Span, ...] = _WORK, due: datetime | None = None, **given: object
) -> Task:
    return Task.model_validate({"id": named(name), "minutes": length, "allowed": allowed, "due": due, **given})


_CALLS = [
    _task("call the clinic", 15, due=_FRIDAY, priority=Priority.HIGH),
    _task("call the insurer", 30, priority=Priority.MEDIUM),
    _task("chase the plumber", 15, _on(WEEKDAYS, "09:00", "13:00"), priority=Priority.LOW),
]
_TASKS = [
    *_CALLS,
    _task("renew the permit", 45, due=at(-4, 12), priority=Priority.HIGH),
    _task("quote before it expires", 60, due=_on([1], "09:00", "18:00")[0].ends_at, priority=Priority.URGENT),
    _task("application one", 90, objective=Objective.CARRIED_OVER),
    _task("application two", 90, objective=Objective.THIS_WEEK),
    _task("application three", 90, objective=Objective.THIS_WEEK),
    _task("write the proposal", 240, splittable=True, due=_FRIDAY, priority=Priority.HIGH),
    _task("send the proposal", 15, waits_for={named("write the proposal")}, due=_FRIDAY, priority=Priority.HIGH),
    _task("side project", 180, splittable=True, priority=Priority.LOW),
    _task("compare suppliers", 60, priority=Priority.MEDIUM),
    _task("clear the backlog", 120, splittable=True, priority=Priority.MEDIUM),
    _task("tidy the storeroom", 90, _PERSONAL, priority=Priority.LOW),
    _task("plan the holiday", 60, _PERSONAL, priority=Priority.MEDIUM),
    _task("mend the bike", 60, _PERSONAL, priority=Priority.LOW),
    _task("photo album", 120, _PERSONAL, priority=Priority.LOW),
]


def _user_c_rules() -> tuple[Rule, ...]:
    """The rules of the analysis, §3.1 and §3.2, as strict as its scheduler had them."""
    every_task = frozenset(task.id for task in _TASKS)
    calls = frozenset(task.id for task in _CALLS)
    evenings = _on(EVERY_DAY, "20:30", "23:00")
    return (
        Outside(id=named("call blackout"), strength=ALWAYS, tasks=calls, spans=_on(WEEKDAYS, "12:00", "14:30")),
        Gap(id=named("after meetings"), strength=ALWAYS, minutes=10),
        Gap(id=named("between tasks"), strength=ALWAYS, tasks=every_task, minutes=15),
        Limit(id=named("evening"), strength=ALWAYS, spans=evenings, minutes=120),
        Limit(id=named("full day"), strength=ALWAYS, spans=_DAYS, minutes=480, counts_meetings=True),
        Limit(id=named("usual day"), strength=WHEN_POSSIBLE, spans=_DAYS, minutes=360, counts_meetings=True),
        LongestWithoutBreak(id=named("break"), strength=ALWAYS, minutes=120, break_minutes=10),
        BreakPerHour(id=named("hourly"), strength=WHEN_POSSIBLE, break_minutes=5),
    )


def _user_c_week() -> Week:
    """Monday 08:10: standing slots, meals and meetings on several calendars, two of them at once."""
    standing = [
        *_taken(WEEKDAYS, "08:00", "09:00"),
        *_taken(WEEKDAYS, "10:00", "11:00"),
        *_taken(WEEKDAYS, "13:00", "14:00"),
        *_taken(EVERY_DAY, "19:30", "20:30"),
        *_taken([0, 2, 4], "09:00", "10:00"),
    ]
    meetings = [
        *_taken([0], "11:30", "12:00", is_meeting=True),
        *_taken([1], "15:00", "16:30", is_meeting=True),
        *_taken([1], "16:00", "17:00", is_meeting=True),
        *_taken([2], "17:15", "18:15", is_meeting=True),
        *_taken([3], "09:30", "10:00", is_meeting=True),
    ]
    return Week(
        period=Span(starts_at=_DAYS[0].starts_at, ends_at=_DAYS[-1].ends_at),
        now=_on([0], "08:10", "09:00")[0].starts_at,
        tasks=tuple(_TASKS),
        busy=(*standing, *meetings),
        rules=_user_c_rules(),
    )


def test_user_cs_week_keeps_every_rule_and_every_due_date() -> None:
    week = _user_c_week()
    plan = solve(week)

    assert broken(week, plan) == []
    assert not plan.not_placed
    # The overdue one is planned, late as it is, and nothing else is
    assert {each.task_id for each in plan.blocks if each.late} == {named("renew the permit")}
    assert {each.why for each in plan.blocks if each.task_id == named("renew the permit")} == {Why.OVERDUE}


def test_a_week_planned_again_midway_moves_only_what_the_new_meeting_took() -> None:
    # A soft rule would be reason enough to move one more
    hard = tuple(rule for rule in _user_c_rules() if rule.strength is ALWAYS)
    week = _user_c_week().model_copy(update={"rules": hard})
    before = solve(week)
    now = _on([2], "08:00", "09:00")[0].starts_at
    left = [each for each in before.blocks if each.starts_at >= now]
    # A new appointment on one of the blocks left at work
    taken = next(each for each in left if each.task_id == named("side project"))
    new = Busy(starts_at=taken.starts_at, ends_at=taken.ends_at)
    minutes: dict[UUID, int] = {}
    for each in left:
        minutes[each.task_id] = minutes.get(each.task_id, 0) + int(
            (each.ends_at - each.starts_at).total_seconds() // 60
        )
    tasks = [
        each.model_copy(update={"minutes": minutes[each.id], "waits_for": each.waits_for & minutes.keys()})
        for each in week.tasks
        if each.id in minutes
    ]
    again = week.model_copy(
        update={"now": now, "tasks": tuple(tasks), "busy": (*week.busy, new), "current": tuple(left)}
    )
    plan = solve(again)

    assert broken(again, plan) == []
    # The hour to place again may make one of its task's other blocks longer: that one still has its time
    for old in left:
        stays = [e for e in plan.blocks if e.task_id == old.task_id and e.starts_at <= old.starts_at < e.ends_at]
        assert [each.ends_at >= old.ends_at for each in stays] == ([] if old == taken else [True])


def _sixty_tasks() -> Week:
    """More than the week holds, with due dates, objectives, waits and split tasks among them."""
    priorities = [*Priority, None]
    objectives = [None, Objective.THIS_WEEK, None, Objective.CARRIED_OVER, None]
    tasks = [
        Task(
            id=named(f"task {index}"),
            minutes=(15, 30, 45, 60, 90, 120, 180)[index % 7],
            allowed=daily(EVERY_DAY, 7, 23),
            due=at(index % 14, 17) if index % 3 == 0 else None,
            priority=priorities[index % 5],
            splittable=index % 4 == 0,
            objective=objectives[index * 3 % 5],
            waits_for=frozenset({named(f"task {index - 1}")}) if index % 10 == 9 else frozenset(),
        )
        for index in range(60)
    ]
    meetings = [Busy(**dict(span(day, hour, hour + 0.5))) for day in WEEKDAYS for hour in (10, 14.5, 16)]
    whole_days = daily(EVERY_DAY, 0, 24)
    return Week(
        period=Span(starts_at=at(0, 0), ends_at=at(7, 0)),
        now=at(0, 8, 2),
        tasks=tuple(tasks),
        busy=tuple(meetings),
        rules=(
            Within(id=named("work"), strength=ASK_FIRST, spans=daily(WEEKDAYS, 9, 18)),
            Gap(id=named("after meetings"), strength=WHEN_POSSIBLE, minutes=10),
            Limit(id=named("day"), strength=ASK_FIRST, spans=whole_days, minutes=360, counts_meetings=True),
            LongestWithoutBreak(id=named("break"), strength=WHEN_POSSIBLE, minutes=120, break_minutes=10),
            BreakPerHour(id=named("hourly"), strength=WHEN_POSSIBLE, break_minutes=5),
        ),
    )


def test_a_week_of_sixty_tasks_is_planned_in_time() -> None:
    week = _sixty_tasks()
    started = perf_counter()
    plan = solve(week)

    # The search stops at 5 seconds; the rest is for the reasons, on a machine busy with other tests
    assert perf_counter() - started < 10
    assert broken(week, plan) == []
    assert len(plan.blocks) > 15
    assert {each.task_id for each in plan.blocks} | {each.task_id for each in plan.not_placed} == {
        t.id for t in week.tasks
    }
