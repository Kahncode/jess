"""Time as whole steps of 5 minutes, counted from 1970, and ordered ranges of steps, the end excluded."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

STEP_MINUTES = 5
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_STEP = timedelta(minutes=STEP_MINUTES)

type Range = tuple[int, int]
type Ranges = tuple[Range, ...]


def step_before(moment: datetime) -> int:
    return (moment - _EPOCH) // _STEP


def step_after(moment: datetime) -> int:
    return -((_EPOCH - moment) // _STEP)


def moment_of(step: int) -> datetime:
    return _EPOCH + step * _STEP


def steps_for(minutes: int) -> int:
    """The steps that hold so many minutes."""
    return -(-minutes // STEP_MINUTES)


def merged(ranges: Iterable[Range]) -> Ranges:
    """In order, those that touch or overlap as one."""
    found: list[Range] = []
    for start, end in sorted(each for each in ranges if each[0] < each[1]):
        if found and start <= found[-1][1]:
            found[-1] = (found[-1][0], max(found[-1][1], end))
        else:
            found.append((start, end))
    return tuple(found)


def meeting(first: Ranges, second: Ranges) -> Ranges:
    """Where both are."""
    found: list[Range] = []
    i = j = 0
    while i < len(first) and j < len(second):
        start, end = max(first[i][0], second[j][0]), min(first[i][1], second[j][1])
        if start < end:
            found.append((start, end))
        if first[i][1] <= second[j][1]:
            i += 1
        else:
            j += 1
    return tuple(found)


def without(ranges: Ranges, taken: Ranges) -> Ranges:
    """What is left of the ranges."""
    if not ranges:
        return ()
    edges = [ranges[0][0], *(edge for each in taken for edge in each), ranges[-1][1]]
    free = [(start, end) for start, end in zip(edges[::2], edges[1::2], strict=True) if start < end]
    return meeting(ranges, tuple(free))


def starts_in(ranges: Ranges, size: int) -> Ranges:
    """Where a block of this size may start to be inside one of the ranges."""
    return tuple((start, end - size + 1) for start, end in ranges if end - start >= size)


def overlap(start: int, end: int, ranges: Iterable[Range]) -> int:
    return sum(max(0, min(end, last) - max(start, first)) for first, last in ranges)
