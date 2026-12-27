"""Weeks for the solver's tests, built by hand, and the plan's rules checked apart from the solver's own code."""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from fractions import Fraction
from itertools import pairwise
from typing import Any
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from jess.commands.scheduling import spans
from jess.solver import Plan, Week
from jess.solver.types import (
    Block,
    BreakPerHour,
    Busy,
    Exempt,
    Gap,
    Limit,
    LongestTask,
    LongestWithoutBreak,
    NotPlaced,
    Outside,
    Rule,
    Span,
    Strength,
    Task,
    TaskBlock,
    Within,
)

_IDS = UUID("00000000-0000-7000-8000-000000000000")
MONDAY = date(2026, 6, 15)
WEEKDAYS, EVERY_DAY = range(5), range(7)
type Moments = list[tuple[datetime, datetime]]


def named(name: str) -> UUID:
    """The same id for the same name."""
    return uuid5(_IDS, name)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment of the week of `MONDAY`, in UTC."""
    return datetime.combine(MONDAY, time(), UTC) + timedelta(days=day, hours=hour, minutes=minute)


def span(day: int, starts: float, ends: float) -> Span:
    """Hours of one day of that week."""
    midnight = at(day, 0)
    return Span(starts_at=midnight + timedelta(hours=starts), ends_at=midnight + timedelta(hours=ends))


def daily(days: Iterable[int], starts: float, ends: float) -> tuple[Span, ...]:
    return tuple(span(day, starts, ends) for day in days)


def local(zone: str, first: date, days: Iterable[int], starts: time, ends: time) -> tuple[Span, ...]:
    """The same local hours on days of the week from `first`, as moments: what a caller of the solver does."""
    on = {first + timedelta(days=day) for day in days}
    within = spans.Span(
        spans.comes_at(first, None, ZoneInfo(zone)), spans.comes_at(first + timedelta(days=7), None, ZoneInfo(zone))
    )
    found = spans.spans_of(lambda day: (spans.LocalRange(starts, ends),) if day in on else (), ZoneInfo(zone), within)
    return tuple(Span(starts_at=each.starts_at, ends_at=each.ends_at) for each in found)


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


def minutes(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 60


def _shared(block: Span, each: Span) -> float:
    return max(0.0, minutes(max(block.starts_at, each.starts_at), min(block.ends_at, each.ends_at)))


def _overlapping(one: Span, other: Span) -> bool:
    return one.starts_at < other.ends_at and other.starts_at < one.ends_at


def _too_long_without_break(week: Week, mine: list[Block], rule: LongestWithoutBreak | BreakPerHour) -> bool:
    """A stretch of work, with gaps shorter than the break, longer than the rule allows, and planned here."""
    longest, least, hourly = 0, 0, 0
    if isinstance(rule, LongestWithoutBreak):
        longest, least = rule.minutes, rule.break_minutes
    else:
        # The break is due when the longest work without one is over, or after an hour
        without = [each for each in week.rules if isinstance(each, LongestWithoutBreak)]
        longest = min((each.minutes for each in without), default=60)
        least, hourly = max((each.break_minutes for each in without), default=0), rule.break_minutes
    ids = {id(each) for each in mine}
    works = sorted([*(b for b in week.busy if b.is_meeting), *week.pinned, *mine], key=lambda each: each.starts_at)
    stretch: list[Span] = []
    for work in [*works, None]:
        end = max((each.ends_at for each in stretch), default=None)
        earned = max(least, sum(minutes(*each) for each in _joined(stretch)) * hourly / 60)
        if stretch and end and (work is None or minutes(end, work.starts_at) >= earned):
            here = [each for each in stretch if isinstance(each, TaskBlock) and id(each) in ids]
            # One exception is enough for the stretch it is in
            planned = any(rule.tasks is None or each.task_id in rule.tasks for each in here) and not any(
                _exempt(week, rule, each.task_id) for each in here
            )
            whole = hourly and len(stretch) == 1
            if planned and not whole and minutes(stretch[0].starts_at, end) > longest:
                return True
            stretch = []
        if work is not None:
            stretch.append(work)
    return False


def _exempt(week: Week, rule: Rule, task_id: UUID) -> bool:
    return rule.strength is Strength.ASK_FIRST and Exempt(rule_id=rule.id, task_id=task_id) in week.exceptions


def _keeps_gap(week: Week, planned: list[Block], rule: Gap) -> bool:
    """One exception is enough, for the block before the gap or for the planned one in it."""
    held = [*planned, *week.pinned]
    before = [b for b in held if rule.tasks and b.task_id in rule.tasks and not _exempt(week, rule, b.task_id)]
    after = [each for each in planned if not _exempt(week, rule, each.task_id)]
    there = [*week.busy, *week.pinned]
    return not any(
        0 <= minutes(one.ends_at, other.starts_at) < rule.minutes
        for one in before
        for other in ([*there, *after] if one in planned else after)
    )


def _keeps(week: Week, planned: list[Block], rule: Rule) -> bool:  # noqa: PLR0911 - one line for each kind
    """Whether the planned blocks keep a rule. What was there already never breaks one by itself."""
    mine = [each for each in planned if rule.tasks is None or each.task_id in rule.tasks]
    match rule:
        case Within():
            hours = _joined(rule.spans)
            return all(any(start <= b.starts_at and b.ends_at <= end for start, end in hours) for b in mine)
        case Outside():
            return not any(_overlapping(block, each) for block in mine for each in rule.spans)
        case LongestTask():
            return all(minutes(block.starts_at, block.ends_at) <= rule.minutes for block in mine)
        case Gap(tasks=None):
            ends = [each.ends_at for each in week.busy if each.is_meeting]
            return not any(0 <= minutes(end, block.starts_at) < rule.minutes for end in ends for block in mine)
        case Gap():
            return _keeps_gap(week, planned, rule)
        case Limit():
            return all(_within_limit(week, mine, rule, each) for each in rule.spans)
        case LongestWithoutBreak() | BreakPerHour():
            return not _too_long_without_break(week, planned, rule)


def _within_limit(week: Week, mine: list[Block], rule: Limit, each: Span) -> bool:
    here = [block for block in mine if _shared(block, each)]
    pinned = [p for p in week.pinned if _shared(p, each) and (rule.tasks is None or p.task_id in rule.tasks)]
    if not here:
        return True
    if rule.max_tasks is not None:
        there = {each.task_id for each in pinned}
        more = {block.task_id for block in here} - there
        return not more or len(there | more) <= rule.max_tasks
    meetings = [busy for busy in week.busy if busy.is_meeting] if rule.counts_meetings else []
    # Two meetings at once are counted once
    joined = [Span(starts_at=start, ends_at=end) for start, end in _joined([*here, *pinned, *meetings])]
    used = Fraction(sum(_shared(block, each) for block in joined))
    return used * (1 + (_earned(week) if rule.counts_meetings else 0)) <= (rule.minutes or 0)


def _earned(week: Week) -> Fraction:
    """The break each minute of work earns, by the strictest rule on everything: a limit with meetings counts it too."""
    everything = [rule for rule in week.rules if rule.tasks is None]
    shares = [
        Fraction(each.break_minutes, each.minutes) for each in everything if isinstance(each, LongestWithoutBreak)
    ]
    shares += [Fraction(each.break_minutes, 60) for each in everything if isinstance(each, BreakPerHour)]
    return max(shares, default=Fraction(0))


def broken(week: Week, plan: Plan) -> list[str]:
    """What the plan does that it never may, by what the week says alone."""
    planned = [each for each in plan.blocks if each.why != "pinned"]
    pinned = {(each.task_id, each.starts_at, each.ends_at) for each in plan.blocks if each.why == "pinned"}
    tasks = {task.id: task for task in week.tasks}
    found = []
    if any(_overlapping(one, two) for one, two in pairwise(planned)):
        found.append("two blocks collide")
    if any(_overlapping(block, each) for block in planned for each in (*week.busy, *week.pinned)):
        found.append("a block on taken time")
    if any(block.starts_at < max(week.now, week.period.starts_at) for block in planned):
        found.append("a block in the past")
    if any(block.ends_at > week.period.ends_at for block in planned):
        found.append("a block after the period")
    if pinned != {(each.task_id, each.starts_at, each.ends_at) for each in week.pinned}:
        found.append("a pinned block moved")
    allowed = {task.id: _joined(task.allowed) for task in week.tasks}
    if any(not any(s <= b.starts_at and b.ends_at <= e for s, e in allowed[b.task_id]) for b in planned):
        found.append("a block where its task isn't allowed")
    if any(block.starts_at.minute % 5 or block.starts_at.second for block in planned):
        found.append("a block off the 5 minutes")
    ends = dict.fromkeys((out.task_id for out in plan.not_placed), week.period.ends_at)
    ends |= {block.task_id: block.ends_at for block in plan.blocks if block.task_id not in ends}
    for block in planned:
        waited = tasks[block.task_id].waits_for
        if any(each not in tasks or ends.get(each, block.starts_at) > block.starts_at for each in waited):
            found.append("a block before what it waits for")
    return found + _rules_broken(week, planned)


def _has_time_for_trips(week: Week, planned: list[Block]) -> bool:
    """Each way there and back is free of all else, or shared with the planned block just before or after."""
    tasks = {task.id: task for task in week.tasks}
    ways = {pair: n.minutes for n in week.near for pair in ((n.one, n.other), (n.other, n.one))}
    ways |= {(each, each): 0 for each in tasks}
    everything = [*week.busy, *week.pinned, *planned]

    def clear(starts_at: datetime, ends_at: datetime) -> bool:
        return not any(each.starts_at < ends_at and starts_at < each.ends_at for each in everything)

    def shared(one: Block, other: Block) -> bool:
        way = ways.get((one.task_id, other.task_id))
        between = minutes(one.ends_at, other.starts_at)
        return way is not None and between >= way and clear(one.ends_at, other.starts_at)

    trips: Moments = []
    for before, block, after in zip([None, *planned], planned, [*planned[1:], None], strict=False):
        there = timedelta(minutes=5 * -(-tasks[block.task_id].travel_there // 5))
        back = timedelta(minutes=5 * -(-tasks[block.task_id].travel_back // 5))
        if there and not (before and shared(before, block)):
            trips.append((block.starts_at - there, block.starts_at))
        if back and not (after and shared(block, after)):
            trips.append((block.ends_at, block.ends_at + back))
    alone = all(one[1] <= other[0] for one, other in pairwise(sorted(trips)))
    return alone and all(clear(*each) and each[0] >= week.now for each in trips)


def _joined(ranges: Iterable[Span]) -> Moments:
    found: Moments = []
    for each in sorted(ranges, key=lambda each: each.starts_at):
        if found and each.starts_at <= found[-1][1]:
            found[-1] = (found[-1][0], max(found[-1][1], each.ends_at))
        else:
            found.append((each.starts_at, each.ends_at))
    return found


def _rules_broken(week: Week, planned: list[Block]) -> list[str]:
    found = [] if _has_time_for_trips(week, planned) else ["no time for the way there or back"]
    for rule in week.rules:
        if rule.strength is Strength.WHEN_POSSIBLE:
            continue
        # The rules between blocks look at those with an exception too
        between = isinstance(rule, LongestWithoutBreak | BreakPerHour) or (isinstance(rule, Gap) and rule.tasks)
        counted = [each for each in planned if between or not _exempt(week, rule, each.task_id)]
        if not _keeps(week, counted, rule):
            found.append(f"a rule that is {rule.strength}: {rule.kind}")
    return found
