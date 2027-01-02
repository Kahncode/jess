"""
How long things take against what was said (tech §3.8, D201, D202): for everything, each mode, and each project in a mode.

Pure. Ratios are averaged by their logarithm, so twice as long and half as long weigh the same.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from math import exp, log, sqrt
from uuid import UUID

from jess.commands.items.common import Mode, Took
from jess.commands.pace.leaning import ASSUMED, Seen, fading, lean

# A ratio is never outside these, nor is what one task says: one that took all week counts as three times as long
LEAST, MOST = 1 / 3, 3.0
_FARTHEST = log(MOST)
_HALF_LIFE_DAYS = 56
# "Longer" and "quicker" than the time it had
_SAID = {Took.LONGER: 1.3, Took.ABOUT_RIGHT: 1.0, Took.QUICKER: 1 / 1.3}
# What you didn't say, nor show by changing the block, tells half as much
_UNSAID = 0.5
# As blocks are placed
_STEP = 5
# The part of a day left free for lengths that are off: so much of their spread, and no more than this
_BUFFER, _MOST_BUFFER = 0.25, 0.2


@dataclass(frozen=True)
class Finished:
    """A task that was done, or one occurrence of it: what was said, the time it had, and what you made of it."""

    day: date
    mode: Mode | None
    project_id: UUID | None
    said: int | None
    planned: int
    # Of that, what was over when it was done
    spent: int
    took: Took | None = None
    # You gave its blocks another length
    resized: bool = False


@dataclass(frozen=True)
class Learned:
    ratio: float = 1.0
    spread: float = 0.0
    tasks: int = 0


@dataclass(frozen=True)
class Ratios:
    everything: Learned = Learned()
    modes: Mapping[Mode, Learned] = field(default_factory=dict)
    projects: Mapping[tuple[UUID, Mode | None], Learned] = field(default_factory=dict)

    def of(self, mode: Mode | None, project_id: UUID | None) -> float:
        found = self.projects.get((project_id, mode)) if project_id else None
        found = found or (self.modes.get(mode) if mode else None)
        return (found or self.everything).ratio

    @property
    def buffer(self) -> float:
        """The part of a day left free: more, the less lengths can be told."""
        return min(_MOST_BUFFER, _BUFFER * self.everything.spread)


def corrected(minutes: int, ratio: float) -> int:
    """To five minutes, and never the other way from what was said."""
    rounded = round(minutes * ratio / _STEP) * _STEP
    return max(minutes, rounded) if ratio >= 1 else max(1, min(minutes, rounded))


def time_taken(task: Finished) -> Seen | None:
    """The minutes it took, and how much that tells. None: nothing tells."""
    if task.took is not None:
        # Done without a planned time, it is beside what was said
        beside = task.planned or task.said
        return None if not beside else Seen(beside * _SAID[task.took], 1.0)
    if not task.spent:
        return None
    if task.resized:
        return Seen(task.spent, 1.0)
    # Ticked as it began: it was done before
    return None if task.spent < task.planned * LEAST else Seen(task.spent, _UNSAID)


def learn_ratios(finished: Sequence[Finished], today: date) -> Ratios:
    """Whatever is given, each ratio is between `LEAST` and `MOST`."""
    seen: list[tuple[Mode | None, UUID | None, Seen]] = []
    for task in finished:
        if task.said and (took := time_taken(task)) is not None:
            off = max(-_FARTHEST, min(_FARTHEST, log(took.value / task.said)))
            seen.append((task.mode, task.project_id, Seen(off, took.weight * fading(task.day, today, _HALF_LIFE_DAYS))))

    def those(wanted: Callable[[Mode | None, UUID | None], bool]) -> list[Seen]:
        return [each for mode, project, each in seen if wanted(mode, project)]

    modes, projects = {}, {}
    for mode in {mode for mode, _, _ in seen if mode is not None}:
        own = those(lambda m, _, mode=mode: m == mode)
        modes[mode] = _learned(own, those(lambda m, _, mode=mode: m != mode))
    for project, mode in {(project, mode) for mode, project, _ in seen if project is not None}:
        own = those(lambda m, p, mode=mode, project=project: (m, p) == (mode, project))
        beside = those(lambda m, p, mode=mode, project=project: m == mode and p != project) if mode else []
        rest = those(lambda m, p, mode=mode, project=project: m != mode if mode else (m, p) != (mode, project))
        projects[project, mode] = _learned(own, rest, beside)
    return Ratios(_learned(those(lambda *_: True)), modes, projects)


def _learned(own: Sequence[Seen], *wider: Sequence[Seen]) -> Learned:
    middle = lean(0.0, *wider, own)
    apart = sum(each.weight * (each.value - middle) ** 2 for each in own)
    spread = sqrt(apart / (ASSUMED + sum(each.weight for each in own)))
    return Learned(max(LEAST, min(MOST, exp(middle))), spread, len(own))
