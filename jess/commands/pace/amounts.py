"""
How much gets done in a day (tech §3.9, D202), as the daily limit counts it: with meetings, and the breaks work earns.

Pure. It starts at the daily limit and moves towards what was done on the days something slipped. A day everything was
done says only that as much as that fits. So it never says less than it knows, and what you once didn't do fades.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from jess.commands.items.common import Mode
from jess.commands.pace.leaning import ASSUMED, Seen, fading, lean

_HALF_LIFE_DAYS = 28
# A bad month never leaves less than this of where it started
_LEAST = 0.25


@dataclass(frozen=True)
class Piece:
    """A task's time on a day, by its corrected length."""

    minutes: int
    done: bool
    mode: Mode | None = None
    # Those it was in, wholly or in part
    windows: frozenset[UUID] = frozenset()


@dataclass(frozen=True)
class DaySeen:
    day: date
    meetings: int = 0
    # Without what slipped because an event took its place: that is no slip of yours
    pieces: tuple[Piece, ...] = ()


@dataclass(frozen=True)
class Amount:
    minutes: int
    # How many days it rests on
    days: int = 0


@dataclass(frozen=True)
class Amounts:
    day: Amount
    weekdays: Mapping[int, Amount] = field(default_factory=dict)
    modes: Mapping[Mode, Amount] = field(default_factory=dict)
    windows: Mapping[UUID, Amount] = field(default_factory=dict)


@dataclass(frozen=True)
class _Full:
    """How full a day was, and how much of it was done."""

    day: date
    planned: float
    done: float


def learn_amounts(
    days: Iterable[DaySeen], limit: int, break_share: float, windows: Mapping[UUID, int], today: date
) -> Amounts:
    """
    `break_share`: the breaks each minute of work earns. `windows`: the most minutes of each in a day.

    None of it is over the limit.
    """
    days = sorted((each for each in days if each.pieces), key=lambda each: each.day)
    seen = _evidence([_whole(each, break_share) for each in days], limit, today)
    weekdays = {}
    for weekday in {day.weekday() for day, _ in seen}:
        own = [each for day, each in seen if day.weekday() == weekday]
        others = [each for day, each in seen if day.weekday() != weekday]
        weekdays[weekday] = _amount(limit, others, own)
    modes = {piece.mode for each in days for piece in each.pieces if piece.mode is not None}
    found_modes = {mode: _of(days, lambda piece, mode=mode: piece.mode == mode, limit, today) for mode in modes}
    found_windows = {
        window: _of(days, lambda piece, window=window: window in piece.windows, min(limit, most), today)
        for window, most in windows.items()
        if most > 0
    }
    return Amounts(
        _amount(limit, [each for _, each in seen]),
        weekdays,
        {mode: found for mode, found in found_modes.items() if found.days},
        {window: found for window, found in found_windows.items() if found.days},
    )


def _whole(day: DaySeen, break_share: float) -> _Full:
    planned = day.meetings + sum(each.minutes for each in day.pieces)
    done = day.meetings + sum(each.minutes for each in day.pieces if each.done)
    return _Full(day.day, planned * (1 + break_share), done * (1 + break_share))


def _of(days: Sequence[DaySeen], counts: Callable[[Piece], bool], start: int, today: date) -> Amount:
    full = [
        _Full(each.day, sum(p.minutes for p in mine), sum(p.minutes for p in mine if p.done))
        for each in days
        if (mine := [piece for piece in each.pieces if counts(piece)])
    ]
    return _amount(start, [each for _, each in _evidence(full, start, today)])


def _evidence(days: Sequence[_Full], start: int, today: date) -> list[tuple[date, Seen]]:
    """Of each day that says something, in order. One that was half empty says little of how much fits."""
    found, total, weight = [], ASSUMED * start, ASSUMED
    for each in days:
        if each.done >= each.planned and each.done <= total / weight:
            continue
        seen = Seen(
            min(each.done, start), min(1.0, 2 * each.planned / start) * fading(each.day, today, _HALF_LIFE_DAYS)
        )
        total, weight = total + seen.value * seen.weight, weight + seen.weight
        found.append((each.day, seen))
    return found


def _amount(start: int, *groups: Sequence[Seen]) -> Amount:
    minutes = max(start * _LEAST, min(start, lean(start, *groups)))
    return Amount(round(minutes), len(groups[-1]))
