"""
The rules on breaks.

Work follows on until a real break: one as long as the rule asks, and as what was worked since the last one earned.
Shorter gaps are part of the work. The rule is kept when no such stretch with a planned block lasts longer than the
longest there may be. What was there already, meetings and pinned blocks, breaks no rule by itself.
"""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import NamedTuple
from uuid import UUID

from jess.solver.grid import STEP_MINUTES, steps_for
from jess.solver.rules import ALLOWED_COST, SOFT_COST, covered, exempted
from jess.solver.types import BreakPerHour, LongestWithoutBreak, Strength, Week
from jess.solver.work import Load

_HOUR = 60 // STEP_MINUTES


class Work(NamedTuple):
    start: int
    end: int
    # The unit of a planned block; None for a meeting or a pinned block
    unit: int | None


@dataclass(frozen=True, slots=True)
class Pause:
    """After `longest` steps at most, a break of `least` steps, and of `per_hour` minutes for each hour worked."""

    rule_id: UUID
    # None: it must hold, but for a stretch with a block of an exempt unit
    cost: int | None
    units: frozenset[int]
    exempt: frozenset[int]
    on_everything: bool
    longest: int
    least: int
    per_hour: int
    # A block longer than the longest work is kept whole: its break only comes after
    long_blocks: bool

    def cost_of(self, units: Iterable[int]) -> int | None:
        """What a stretch of these units that is too long costs."""
        return ALLOWED_COST if self.cost is None and not self.exempt.isdisjoint(units) else self.cost

    def break_after(self, worked: int) -> int:
        """The steps of break asked after so many steps of work."""
        return max(self.least, -(-worked * self.per_hour // 60))


class Stretch(NamedTuple):
    start: int
    end: int
    units: tuple[int, ...]
    # A single block, and nothing else
    alone: bool


def pauses_of(week: Week, loads: list[Load]) -> tuple[Pause, ...]:
    """The break an hour earns is due when the longest work without a break is over, so each adds to those rules."""
    ids = [load.task.id for load in loads]
    without = [rule for rule in week.rules if isinstance(rule, LongestWithoutBreak)]
    found = []
    for rule in week.rules:
        cost = SOFT_COST if rule.strength is Strength.WHEN_POSSIBLE else None
        units, exempt, everything = covered(rule, ids), exempted(week, rule, ids), rule.tasks is None
        if isinstance(rule, LongestWithoutBreak):
            longest, least = rule.minutes // STEP_MINUTES, steps_for(rule.break_minutes)
            found.append(Pause(rule.id, cost, units, exempt, everything, max(1, longest), least, 0, long_blocks=False))
        elif isinstance(rule, BreakPerHour):
            longest = min((other.minutes // STEP_MINUTES for other in without), default=_HOUR)
            least = max((steps_for(other.break_minutes) for other in without), default=1)
            found.append(
                Pause(
                    rule.id,
                    cost,
                    units,
                    exempt,
                    everything,
                    max(1, longest),
                    least,
                    rule.break_minutes,
                    long_blocks=True,
                )
            )
    return tuple(found)


def stretches(pause: Pause, works: Sequence[Work]) -> Iterator[Stretch]:
    """The works, in order, as stretches with no real break in them."""
    start = end = worked = count = 0
    units: list[int] = []
    for work in works:
        if count and work.start - end >= pause.break_after(worked):
            yield Stretch(start, end, tuple(units), count == 1)
            count, units = 0, []
        if not count:
            start = end = work.start
            worked = 0
        worked += max(0, work.end - max(end, work.start))
        end = max(end, work.end)
        count += 1
        if work.unit is not None:
            units.append(work.unit)
    if count:
        yield Stretch(start, end, tuple(units), count == 1)


def too_long(pause: Pause, works: Sequence[Work]) -> Iterator[Stretch]:
    """The stretches that break the rule."""
    for stretch in stretches(pause, works):
        whole = pause.long_blocks and stretch.alone
        if stretch.end - stretch.start > pause.longest and not whole and not pause.units.isdisjoint(stretch.units):
            yield stretch
