"""The week made ready to solve, in steps: the work to place, how much each part of it matters, and what is in the way."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from uuid import UUID

from jess.solver.grid import Range, Ranges, merged, step_after, step_before
from jess.solver.importance import Rank, ranks_of
from jess.solver.limits import LimitSpan, TaskGap, TaskLength, limit_spans, task_gaps, task_lengths
from jess.solver.pauses import Pause, Work, pauses_of
from jess.solver.placing import SoftRule, legal_starts
from jess.solver.splitting import current_starts, parts_of
from jess.solver.travel import Travel, travel_of
from jess.solver.types import Week
from jess.solver.work import Load, loads_of


@dataclass(frozen=True, slots=True)
class Part:
    """One block to place, of a fixed size. A task that isn't split has one."""

    index: int
    unit: int
    size: int
    # Where it may start: allowed, free, and by every rule that must hold
    starts: Ranges
    soft: tuple[SoftRule, ...]
    # Where the current plan has it
    current: int | None
    # What placing it is worth, within its level
    worth: int


@dataclass(frozen=True, slots=True)
class Unit:
    """What a task has left to place."""

    index: int
    task_id: UUID
    rank: Rank
    # In order: each is placed only if the one before is, and after it
    parts: tuple[int, ...]
    # The work that must be done before, and the step it must start after
    after: tuple[int, ...]
    earliest: int
    splittable: bool
    # Its own block that stays just before these parts, when only they are planned again
    before: Range | None = None


@dataclass(frozen=True)
class Problem:
    lo: int
    hi: int
    units: tuple[Unit, ...]
    parts: tuple[Part, ...]
    # Meetings, other taken time and pinned blocks
    taken: Ranges
    # The work among them, in order, and the blocks that stay when only some parts are planned again
    works: tuple[Work, ...]
    gaps: tuple[TaskGap, ...]
    lengths: tuple[TaskLength, ...]
    limits: tuple[LimitSpan, ...]
    pauses: tuple[Pause, ...]
    travel: Travel
    # Tasks that can't be placed whatever the time, with what they wait for (nothing: no length)
    blocked: dict[UUID, frozenset[UUID]] = field(default_factory=dict)

    def is_late(self, part: Part, start: int) -> bool:
        """Whether it would be too late for its due date there, when it could have been in time."""
        rank = self.units[part.unit].rank
        return rank.can_be_late and rank.due is not None and start + part.size > rank.due


def period_of(week: Week) -> Range:
    lo = step_after(max(week.now, week.period.starts_at))
    return lo, max(lo, step_before(week.period.ends_at))


def _break_share(pauses: tuple[Pause, ...]) -> Fraction:
    """The part of an hour of work its breaks add, by the rules on everything."""
    shares = [Fraction(0)]
    for pause in pauses:
        if pause.on_everything:
            shares += [Fraction(pause.per_hour, 60), Fraction(pause.least, pause.longest)]
    return max(shares)


def _worth(rank: Rank, sizes: tuple[int, ...]) -> list[int]:
    """By time, and half as much again for finishing."""
    worth = [2 * size * rank.weight for size in sizes]
    worth[-1] += sum(sizes) * rank.weight
    return worth


def _parts_for(week: Week, load: Load, rank: Rank, sizes: tuple[int, ...], taken: Ranges) -> list[Part]:
    """The task's parts, not numbered yet."""
    period = period_of(week)
    currents = current_starts(week, load.task.id, sizes, period[0], taken)
    legal = {size: legal_starts(week, load.task, size, period, taken) for size in set(sizes)}
    return [
        Part(0, 0, size, *legal[size], current, worth)
        for size, current, worth in zip(sizes, currents, _worth(rank, sizes), strict=True)
    ]


def make_problem(week: Week, made: dict[UUID, Sequence[Part]] | None = None) -> Problem:
    """`made` has the parts of the tasks that are settled already."""
    lo, hi = period_of(week)
    loads, blocked = loads_of(week, lo)
    taken = merged((step_before(each.starts_at), step_after(each.ends_at)) for each in (*week.busy, *week.pinned))
    ranks = ranks_of(loads, lo, hi)
    pauses = pauses_of(week, loads)
    units: list[Unit] = []
    parts: list[Part] = []
    index_of = {load.task.id: index for index, load in enumerate(loads)}
    for index, load in enumerate(loads):
        mine = (made or {}).get(load.task.id)
        if mine is None:
            mine = _parts_for(week, load, ranks[index], parts_of(week, load, lo, taken), taken)
        numbers = tuple(range(len(parts), len(parts) + len(mine)))
        parts += [replace(part, index=number, unit=index) for number, part in zip(numbers, mine, strict=True)]
        after = tuple(sorted(index_of[each] for each in load.after))
        units.append(Unit(index, load.task.id, ranks[index], numbers, after, load.earliest, load.splittable))
    return Problem(
        lo=lo,
        hi=hi,
        units=tuple(units),
        parts=tuple(parts),
        taken=taken,
        works=tuple(_fixed_work(week)),
        gaps=task_gaps(week, loads),
        lengths=task_lengths(week, loads),
        limits=limit_spans(week, loads, ranks, _break_share(pauses)),
        pauses=pauses,
        travel=travel_of(week, loads),
        blocked=blocked,
    )


def made_again(week: Week, problem: Problem, unit: Unit, sizes: tuple[int, ...] | None = None) -> Problem:
    """The problem with one task's parts made again by this week's rules, of other sizes when given."""
    made: dict[UUID, Sequence[Part]] = {
        each.task_id: [problem.parts[index] for index in each.parts] for each in problem.units
    }
    # An exception to the gap after its pinned block is one for whatever comes next
    pinned = any(each.task_id == unit.task_id for each in week.pinned)
    for load in loads_of(week, problem.lo)[0]:
        if load.task.id == unit.task_id or pinned:
            its = tuple(part.size for part in made[load.task.id])
            its = sizes if sizes and load.task.id == unit.task_id else its
            rank = next(each.rank for each in problem.units if each.task_id == load.task.id)
            made[load.task.id] = _parts_for(week, load, rank, its, problem.taken)
    return make_problem(week, made)


def _fixed_work(week: Week) -> list[Work]:
    there = [each for each in week.busy if each.is_meeting] + list(week.pinned)
    ranges = merged((step_before(each.starts_at), step_after(each.ends_at)) for each in there)
    return [Work(start, end, None) for start, end in ranges]
