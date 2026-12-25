"""Weeks for the solver's tests, built by hand, and the plan's rules checked apart from the solver's own code."""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from jess.commands.scheduling import spans
from jess.solver import Plan, Week
from jess.solver.types import (
    Block,
    BreakPerHour,
    Exempt,
    Gap,
    Limit,
    LongestTask,
    LongestWithoutBreak,
    Outside,
    Rule,
    Span,
    Strength,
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


def minutes(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 60


def _shared(block: Span, each: Span) -> float:
    return max(0.0, minutes(max(block.starts_at, each.starts_at), min(block.ends_at, each.ends_at)))


def _overlapping(one: Span, other: Span) -> bool:
    return one.starts_at < other.ends_at and other.starts_at < one.ends_at


def _too_long_without_break(week: Week, mine: list[Block], rule: LongestWithoutBreak) -> bool:
    """A stretch of work, with gaps shorter than the break, longer than the rule allows, and planned here."""
    ids = {id(each) for each in mine}
    works = sorted([*(b for b in week.busy if b.is_meeting), *week.pinned, *mine], key=lambda each: each.starts_at)
    stretch: list[Span] = []
    for work in [*works, None]:
        end = max((each.ends_at for each in stretch), default=None)
        if stretch and end and (work is None or minutes(end, work.starts_at) >= rule.break_minutes):
            planned = any(
                id(e) in ids and (rule.tasks is None or getattr(e, "task_id", None) in rule.tasks) for e in stretch
            )
            if planned and minutes(stretch[0].starts_at, end) > rule.minutes:
                return True
            stretch = []
        if work is not None:
            stretch.append(work)
    return False


def _keeps(week: Week, planned: list[Block], rule: Rule) -> bool:  # noqa: PLR0911 - one line for each kind
    """Whether the planned blocks keep a rule. What was there already never breaks one by itself."""
    mine = [each for each in planned if rule.tasks is None or each.task_id in rule.tasks]
    match rule:
        case Within():
            return all(any(s.starts_at <= b.starts_at and b.ends_at <= s.ends_at for s in rule.spans) for b in mine)
        case Outside():
            return not any(_overlapping(block, each) for block in mine for each in rule.spans)
        case LongestTask():
            return all(minutes(block.starts_at, block.ends_at) <= rule.minutes for block in mine)
        case Gap(tasks=None):
            ends = [each.ends_at for each in week.busy if each.is_meeting]
            return not any(0 <= minutes(end, block.starts_at) < rule.minutes for end in ends for block in mine)
        case Gap():
            others = [*week.busy, *week.pinned, *planned]
            return not any(0 <= minutes(b.ends_at, o.starts_at) < rule.minutes for b in mine for o in others)
        case Limit():
            return all(_within_limit(week, mine, rule, each) for each in rule.spans)
        case LongestWithoutBreak():
            return not _too_long_without_break(week, planned, rule)
        case BreakPerHour():
            return True  # with the longest work without a break: its own test


def _within_limit(week: Week, mine: list[Block], rule: Limit, each: Span) -> bool:
    here = [block for block in mine if _shared(block, each)]
    pinned = [p for p in week.pinned if _shared(p, each) and (rule.tasks is None or p.task_id in rule.tasks)]
    if not here:
        return True
    if rule.max_tasks is not None:
        return len({block.task_id for block in (*here, *pinned)}) <= rule.max_tasks
    meetings = [busy for busy in week.busy if busy.is_meeting] if rule.counts_meetings else []
    return sum(_shared(block, each) for block in (*here, *pinned, *meetings)) <= (rule.minutes or 0)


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


def _joined(ranges: Iterable[Span]) -> Moments:
    found: Moments = []
    for each in sorted(ranges, key=lambda each: each.starts_at):
        if found and each.starts_at <= found[-1][1]:
            found[-1] = (found[-1][0], max(found[-1][1], each.ends_at))
        else:
            found.append((each.starts_at, each.ends_at))
    return found


def _rules_broken(week: Week, planned: list[Block]) -> list[str]:
    found = []
    for rule in week.rules:
        if rule.strength is Strength.WHEN_POSSIBLE:
            continue
        counted = [
            each
            for each in planned
            if rule.strength is Strength.ALWAYS or Exempt(rule_id=rule.id, task_id=each.task_id) not in week.exceptions
        ]
        if not _keeps(week, counted, rule):
            found.append(f"a rule that is {rule.strength}: {rule.kind}")
    return found
