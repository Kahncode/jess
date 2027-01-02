"""
A place for one thing beside a plan that stays as it is (features §7): what planning does between two replans.

Pure functions over what was gathered, on the solver: every other block is pinned, so nothing else moves. `make_room`
alone lets blocks move, for a card that asks first.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from hashlib import sha256
from typing import Protocol
from uuid import UUID

from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.gathering import Gathered, task_block
from jess.commands.planning.rules import as_spans
from jess.commands.planning.writing import Changes, changes_of
from jess.commands.scheduling import spans
from jess.solver import Plan, Week, solve
from jess.solver.types import Busy, Exempt, Limit, Outside, Rule, Strength, Task, TaskBlock, Why, Within


class Hold(Enum):
    """Which of your "when possible" rules hold as those that ask first do."""

    ALL = "all"
    # Your hours, days and no-go times: a plan goes over a limit or a break before it goes there
    HOURS = "hours"
    # Those, and the most there may be in a day: work that isn't urgent goes over a break alone
    DAYS = "days"
    NONE = "none"


class Taken(Protocol):
    @property
    def starts_at(self) -> datetime: ...
    @property
    def ends_at(self) -> datetime: ...


@dataclass(frozen=True)
class Conflict:
    """A block to come that is on something else in your calendar."""

    block: BlockNow
    others: tuple[Taken, ...]

    @property
    def key(self) -> str:
        """The block and both times: another one once either moves."""
        both = (task_block(self.block), *self.others)
        times = [f"{each.starts_at.timestamp()}-{each.ends_at.timestamp()}" for each in both]
        return sha256(" ".join([str(self.block.id), *times]).encode()).hexdigest()


def conflicts_of(gathered: Gathered) -> list[Conflict]:
    """With what your calendars have. A trip alone pushes nothing aside: the next replan counts it."""
    return conflicts_among((*gathered.movable, *gathered.staying), gathered.events, gathered.week.now, gathered.off)


def conflicts_among(
    blocks: Iterable[BlockNow], busy: Iterable[Taken], now: datetime, off: Mapping[UUID, Iterable[Taken]]
) -> list[Conflict]:
    """In order of time. A block under way stays, whatever comes on it. `off`: when the space of each item is off."""
    busy, found = list(busy), []
    for block in blocks:
        if block.kind != "work" or block.starts_at is None or block.starts_at <= now:
            continue
        if others := tuple(
            each for each in _in_time(busy, off.get(block.item_id, ())) if _touch(task_block(block), each)
        ):
            found.append(Conflict(block, others))
    return sorted(found, key=lambda each: (task_block(each.block).starts_at, each.block.id))


def _in_time(busy: Iterable[Taken], off: Iterable[Taken]) -> list[Taken]:
    return sorted((*busy, *off), key=lambda each: (each.starts_at, each.ends_at))


def _touch(one: Taken, other: Taken) -> bool:
    return one.starts_at < other.ends_at and other.starts_at < one.ends_at


def is_free(
    gathered: Gathered, item_id: UUID, span: spans.Span, without: Collection[UUID] = (), *, asked: bool = False
) -> bool:
    """Nothing is there but these, it is to come, and its space isn't off, or, `asked`, is where it may ask to be."""
    off = gathered.off.get(item_id, ())
    if asked:
        where = [each.spans for each in gathered.asking.get(item_id, ()) if each.is_it]
        if not any(spans.meeting((span,), each) == (span,) for each in where):
            return False
        off = ()
    blocks = [task_block(each) for each in (*gathered.movable, *gathered.staying) if each.id not in without]
    taken = (*gathered.week.busy, *blocks, *off)
    return span.starts_at > gathered.week.now and not any(_touch(span, each) for each in taken)


type Places = tuple[spans.Span, ...]


def place_block(
    gathered: Gathered,
    block: BlockNow,
    others: Sequence[TaskBlock],
    holds: Sequence[Hold] = (Hold.ALL, Hold.HOURS),
) -> Places | None:
    """The next free time for a block, in one go and within your hours; over a limit or a break only if it must."""
    task = _task(gathered, block.item_id)
    if task is None:
        return None
    here = task_block(block)
    minutes = -(-int((here.ends_at - here.starts_at).total_seconds()) // 60)
    alone = task.model_copy(update={"id": block.id, "minutes": max(1, minutes), "due": None, "splittable": False})
    for hold in holds:
        if found := _placed(gathered, alone, block.item_id, others, hold)[0]:
            return found
    return None


def place_task(
    gathered: Gathered, item_id: UUID, others: Sequence[TaskBlock], hold: Hold
) -> tuple[Places | None, Plan | None]:
    """What is left of a task, in free time by these rules; and the plan that says why not."""
    task = _task(gathered, item_id)
    if task is None or not (minutes := left_to_plan(gathered, item_id)):
        return None, None
    return _placed(gathered, task.model_copy(update={"minutes": minutes}), item_id, others, hold)


def place_within(  # noqa: PLR0913, PLR0917 - how long, where, and beside what
    gathered: Gathered,
    item_id: UUID,
    minutes: int,
    where: Iterable[spans.Span],
    others: Sequence[TaskBlock],
    hold: Hold,
) -> Places | None:
    """One block of it there, wherever else it is allowed."""
    if (task := _task(gathered, item_id)) is None:
        return None
    alone = task.model_copy(update={"minutes": minutes, "splittable": False, "allowed": as_spans(where)})
    return _placed(gathered, alone, item_id, others, hold)[0]


def left_to_plan(gathered: Gathered, item_id: UUID) -> int:
    """The minutes of it that have no time yet; 0 when there is nothing, or when its length isn't known."""
    task, wanted = _task(gathered, item_id), gathered.wanted.get(item_id)
    if task is None or task.minutes is None or wanted is None:
        return 0
    planned = _planned_minutes(gathered).get(item_id, 0)
    # The length of the block of one that isn't split is the one you want
    if planned and not wanted.splittable:
        return 0
    # Nor is what was learned since it was planned: the next replan gives it that
    learned = (wanted.length or 0) - (wanted.estimate or 0)
    left = task.minutes - planned
    return 0 if planned and left <= learned else max(0, left)


def _task(gathered: Gathered, item_id: UUID) -> Task | None:
    return next((each for each in gathered.week.tasks if each.id == item_id), None)


def _placed(
    gathered: Gathered, task: Task, item_id: UUID, others: Sequence[TaskBlock], hold: Hold
) -> tuple[Places | None, Plan | None]:
    allowed = _in_order(gathered, task, item_id, others)
    if allowed is None:
        return None, None
    due = task.due or next((each.due for each in gathered.week.tasks if each.id == item_id), None)
    if due is not None and due > gathered.week.now:
        allowed = _between(allowed, None, due)
    changes = {"allowed": as_spans(allowed), "waits_for": frozenset(), "part_of": None, "objective": None}
    week = gathered.week.model_copy(
        update={
            "tasks": (task.model_copy(update=changes),),
            "pinned": tuple(others),
            "current": (),
            "busy": (*gathered.week.busy, *trips_beside(gathered, others)),
            "rules": tuple(_held(each, hold, item_id, task.id) for each in gathered.week.rules),
            "exceptions": _exceptions(gathered.week, item_id, task.id),
        }
    )
    plan = solve(week)
    found = [spans.Span(each.starts_at, each.ends_at) for each in plan.blocks if each.why is not Why.PINNED]
    return (tuple(found) if found and not plan.not_placed else None), plan


def trips_beside(gathered: Gathered, blocks: Sequence[TaskBlock]) -> list[Busy]:
    """The way to the blocks a replan may move, and back: taken while they stay. The week has those of all the others."""
    ways = {each.id: (each.travel_there, each.travel_back) for each in gathered.week.tasks}
    counted = {(each.item_id, *_times(each)) for each in gathered.staying}
    taken = spans.merged(spans.Span(each.starts_at, each.ends_at) for each in blocks)
    found = []
    for each in blocks:
        there, back = ways.get(each.task_id, (0, 0))
        if not (there or back) or (each.task_id, each.starts_at, each.ends_at) in counted:
            continue
        around = spans.Span(each.starts_at - timedelta(minutes=there), each.ends_at + timedelta(minutes=back))
        free = spans.without((around,), taken)
        found += [Busy(starts_at=span.starts_at, ends_at=span.ends_at, is_meeting=False) for span in free]
    return found


def _in_order(
    gathered: Gathered, task: Task, item_id: UUID, others: Sequence[TaskBlock]
) -> tuple[spans.Span, ...] | None:
    """After what it waits for and before what waits for it. None when what it waits for has no time yet."""
    wanted = gathered.wanted.get(item_id)
    first = {each for each in wanted.waits_for if each in gathered.wanted} if wanted else set()
    ends = {each.task_id: each.ends_at for each in sorted(others, key=lambda each: each.ends_at)}
    if not first <= ends.keys():
        return None
    after = max((ends[each] for each in first), default=None)
    waiting = {each.id for each in gathered.wanted.values() if item_id in each.waits_for}
    before = min(
        (e.starts_at for e in others if e.task_id in waiting and e.starts_at > gathered.week.now), default=None
    )
    allowed = tuple(spans.Span(each.starts_at, each.ends_at) for each in task.allowed)
    return _between(allowed, after, before)


def _between(allowed: Iterable[spans.Span], after: datetime | None, before: datetime | None) -> tuple[spans.Span, ...]:
    found = []
    for starts_at, ends_at in allowed:
        first = max(starts_at, after) if after is not None else starts_at
        last = min(ends_at, before) if before is not None else ends_at
        if first < last:
            found.append(spans.Span(first, last))
    return tuple(found)


def _held(rule: Rule, hold: Hold, item_id: UUID | None = None, stand_in: UUID | None = None) -> Rule:
    """The rule for `stand_in` as for its item, and as strong as it is to be."""
    changes: dict[str, object] = {}
    if stand_in is not None and rule.tasks is not None and item_id in rule.tasks:
        changes["tasks"] = rule.tasks | {stand_in}
    if stand_in is not None and isinstance(rule, Limit):
        # Whoever asks says which limits hold for this one thing: a meeting, or what you may say yes to
        changes["only_for_urgent"] = False
    holds = hold is Hold.ALL or (hold in {Hold.HOURS, Hold.DAYS} and isinstance(rule, Within | Outside))
    holds = holds or (hold is Hold.DAYS and isinstance(rule, Limit) and rule.only_for_urgent)
    if holds and rule.strength is Strength.WHEN_POSSIBLE:
        changes["strength"] = Strength.ASK_FIRST
    return rule.model_copy(update=changes)


def _exceptions(week: Week, item_id: UUID, stand_in: UUID) -> frozenset[Exempt]:
    """Those you allowed for the item hold for what stands for it."""
    also = [Exempt(rule_id=each.rule_id, task_id=stand_in) for each in week.exceptions if each.task_id == item_id]
    return week.exceptions.union(also)


def make_room(gathered: Gathered, item_id: UUID) -> Changes | None:
    """
    What would move for the task to fit, within your hours. None when something else would then be left out, or late.

    Only what is planned already is in it: what didn't fit before isn't slipped in.
    """
    planned = _planned_minutes(gathered)
    new = _task(gathered, item_id)
    if new is None or new.minutes is None or item_id in planned:
        return None
    ids = {*planned, item_id}
    tasks = tuple(
        each.model_copy(
            update={
                "minutes": planned.get(each.id, each.minutes),
                "waits_for": each.waits_for & ids,
                "part_of": None,
            }
        )
        for each in gathered.week.tasks
        if each.id in ids
    )
    rules = tuple(_held(each, Hold.HOURS) for each in gathered.week.rules)
    plan = solve(gathered.week.model_copy(update={"tasks": tasks, "rules": rules}))
    before = {(each.item_id, *_times(each)) for each in gathered.movable}
    late = any(each.late and (each.task_id, each.starts_at, each.ends_at) not in before for each in plan.blocks)
    if plan.not_placed or late:
        return None
    return changes_of(gathered, plan)


def _times(block: BlockNow) -> tuple[object, object]:
    return block.starts_at, block.ends_at


def _planned_minutes(gathered: Gathered) -> dict[UUID, int]:
    """Of each task, by its blocks still to come."""
    lasts: dict[UUID, timedelta] = {}
    for each in (*gathered.week.pinned, *gathered.week.current):
        if each.ends_at > gathered.week.now:
            lasts[each.task_id] = lasts.get(each.task_id, timedelta()) + (each.ends_at - each.starts_at)
    return {each: max(1, int(length.total_seconds()) // 60) for each, length in lasts.items()}
