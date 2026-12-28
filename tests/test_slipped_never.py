"""What a new time for a slipped task never does (tech §3.6, D153), on random weeks: a property test on the solver."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from hypothesis import given, settings
from hypothesis import strategies as st

from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.gathering import Gathered, Horizon, task_block
from jess.commands.planning.slipping import new_times
from jess.commands.planning.tasks import Wanted
from jess.commands.planning.trips import Places
from jess.commands.travel.between import Around as Travel
from jess.commands.travel.rules import TravelRules
from jess.solver.types import Block, Busy, Plan, Rule, Strength, Task, Week, Why
from tests.solver_weeks import MONDAY, PERIOD, at, broken, daily, minutes, named
from tests.test_solver_nevers import _rules, _spans

_SLIPPED, _OTHERS = ["task 0", "task 1", "task 2"], ["task 3", "task 4"]


@st.composite
def _weeks(draw: st.DrawFn) -> Gathered:
    """Three tasks with no time to come, beside planned ones, pinned or not, in days with little room."""
    now = at(0, 0) + timedelta(minutes=draw(st.integers(0, 48 * 60)))
    dues = {name: draw(st.none() | st.integers(0, 4 * 24).map(lambda hour: at(0, hour))) for name in _SLIPPED}
    waits = {"task 1": frozenset({named("task 0")}) if draw(st.booleans()) else frozenset()}
    tasks = tuple(
        Task(id=named(name), minutes=draw(st.integers(5, 180)), allowed=daily(range(4), 9, 14), due=dues.get(name))
        for name in [*_SLIPPED, *_OTHERS]
    )
    blocks = tuple(
        BlockNow(named(f"block {index}"), named(draw(st.sampled_from(_OTHERS))), "work", *each, None, pinned, None)
        for index, (each, pinned) in enumerate(
            ((span.starts_at, span.ends_at), draw(st.booleans()))
            for span in draw(st.lists(_spans(longest=8), max_size=5))
        )
    )
    movable = tuple(each for each in blocks if not each.pinned and each.starts_at and each.starts_at > now)
    staying = tuple(each for each in blocks if each not in movable)
    busy = tuple(Busy(**dict(each), is_meeting=True) for each in draw(st.lists(_spans(longest=8), max_size=4)))
    week = Week(
        period=PERIOD,
        now=now,
        tasks=tasks,
        busy=busy,
        pinned=tuple(task_block(each) for each in staying),
        current=tuple(task_block(each) for each in movable),
        rules=tuple(draw(_rules(index)) for index in range(draw(st.integers(0, 3)))),
    )
    wanted = {
        each.id: Wanted(
            id=each.id,
            title="",
            due=each.due.date() if each.due else None,
            due_at=each.due,
            from_at=None,
            plan_from=None,
            priority=None,
            estimate=each.minutes,
            splittable=False,
            fixed=False,
            repeats=False,
            objective=None,
            part_of=None,
            waits_for=waits.get(name, frozenset()),
        )
        for name, each in zip([*_SLIPPED, *_OTHERS], tasks, strict=True)
    }
    places = Places(Travel(None, TravelRules(), None), (), {}, {}, {}, {})
    titles = dict.fromkeys(wanted, "")
    horizon = Horizon(MONDAY, 1, ZoneInfo("UTC"))
    return Gathered(horizon, week, (), wanted, titles, movable, staying, {}, {}, places, busy)


def _strict(rule: Rule) -> Rule:
    """By itself, a "when possible" rule holds as any other."""
    return rule.model_copy(update={"strength": Strength.ASK_FIRST}) if rule.strength is Strength.WHEN_POSSIBLE else rule


@settings(max_examples=60, deadline=None)
@given(_weeks())
def test_nothing_else_moves_and_every_new_time_is_free_to_come_and_within_the_rules(gathered: Gathered) -> None:
    moves = new_times(gathered, [named(name) for name in _SLIPPED])

    week, slipped = gathered.week, {named(name) for name in _SLIPPED}
    # New blocks of the slipped tasks alone: none that is there is touched, pinned or not
    assert all(each.block_id is None and each.was is None and each.item_id in slipped for each in moves)
    planned = [
        Block(task_id=each.item_id, starts_at=each.now.starts_at, ends_at=each.now.ends_at, why=Why.PRIORITY)
        for each in moves
        if each.now is not None
    ]
    assert len({each.task_id for each in planned}) == len(planned) == len(moves)
    for each in planned:
        due, task = gathered.wanted[each.task_id].due_at, next(one for one in week.tasks if one.id == each.task_id)
        assert each.starts_at >= week.now
        assert due is None or each.ends_at <= due
        assert (task.minutes or 0) <= minutes(each.starts_at, each.ends_at) < (task.minutes or 0) + 5
        first = [one.ends_at for one in planned if one.task_id in gathered.wanted[each.task_id].waits_for]
        assert len(first) == len(gathered.wanted[each.task_id].waits_for)
        assert all(ends_at <= each.starts_at for ends_at in first)
    there = tuple(task_block(each) for each in (*gathered.movable, *gathered.staying))
    alone = tuple(each for each in week.tasks if each.id in {block.task_id for block in planned})
    # Each as it was found: beside all that was there, and those placed before it
    for index, each in enumerate(planned):
        beside = week.model_copy(
            update={
                "tasks": tuple(one for one in alone if one.id == each.task_id),
                "pinned": (*there, *planned[:index]),
                "current": (),
                "rules": tuple(_strict(rule) for rule in week.rules),
            }
        )
        pinned = tuple(
            Block(task_id=one.task_id, starts_at=one.starts_at, ends_at=one.ends_at, why=Why.PINNED)
            for one in beside.pinned
        )
        assert broken(beside, Plan(blocks=(*pinned, each), not_placed=(), relaxed=(), collisions=())) == []
