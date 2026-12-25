"""
Hours as moments (tech §3.10): the ranges of a week in a time zone, as spans in UTC, and where spans meet.

Pure functions. A local time follows the one rule of `jess.commands.series.rules.comes_at`: one that a clock change
skips moves forward by the gap, one that comes twice is the first. So a day's range may last an hour more or less.
"""

from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from jess.commands.series.rules import comes_at

MIDNIGHT = time()
_DAY = timedelta(days=1)


class Span(NamedTuple):
    """From a moment to a later one, the end excluded."""

    starts_at: datetime
    ends_at: datetime


class LocalRange(NamedTuple):
    """From one local time to another on one day. An end at 00:00 is the day's end."""

    starts: time
    ends: time


def merged(spans: Iterable[Span]) -> tuple[Span, ...]:
    """The spans in order, those that touch or overlap as one."""
    found: list[Span] = []
    for span in sorted(spans):
        if found and span.starts_at <= found[-1].ends_at:
            found[-1] = Span(found[-1].starts_at, max(found[-1].ends_at, span.ends_at))
        else:
            found.append(span)
    return tuple(found)


def meeting(first: tuple[Span, ...], second: tuple[Span, ...]) -> tuple[Span, ...]:
    """Where both are: each is in order, with no overlap."""
    found: list[Span] = []
    i = j = 0
    while i < len(first) and j < len(second):
        starts_at = max(first[i].starts_at, second[j].starts_at)
        ends_at = min(first[i].ends_at, second[j].ends_at)
        if starts_at < ends_at:
            found.append(Span(starts_at, ends_at))
        if first[i].ends_at <= second[j].ends_at:
            i += 1
        else:
            j += 1
    return tuple(found)


def days_of(span: Span, zone: ZoneInfo) -> Iterator[date]:
    """Every day of the zone with a moment in the span."""
    day, last = (moment.astimezone(zone).date() for moment in span)
    while day <= last:
        yield day
        day += _DAY


def spans_of(ranges_on: Callable[[date], Iterable[LocalRange]], zone: ZoneInfo, within: Span) -> tuple[Span, ...]:
    """What `ranges_on` gives for each day of the zone, as moments, cut to `within`."""
    found = []
    for day in days_of(within, zone):
        for starts, ends in ranges_on(day):
            starts_at = comes_at(day, starts, zone)
            ends_at = comes_at(day + _DAY if ends == MIDNIGHT else day, ends, zone)
            # Empty when a clock change skips the whole range
            if starts_at < ends_at:
                found.append(Span(starts_at, ends_at))
    return meeting(merged(found), (within,))


def local_ranges(span: Span, zone: ZoneInfo) -> Iterator[tuple[date, LocalRange]]:
    """The span as local times, one range for each day it is on."""
    for day in days_of(span, zone):
        whole = Span(comes_at(day, None, zone), comes_at(day + _DAY, None, zone))
        for starts_at, ends_at in meeting((span,), (whole,)):
            ends = MIDNIGHT if ends_at == whole.ends_at else ends_at.astimezone(zone).time()
            yield day, LocalRange(starts_at.astimezone(zone).time(), ends)


def without(ranges: tuple[Span, ...], taken: tuple[Span, ...]) -> tuple[Span, ...]:
    """What is left of the ranges. Both are in order, with no overlap."""
    found = []
    for starts_at, ends_at in ranges:
        for each in taken:
            if each.ends_at <= starts_at or each.starts_at >= ends_at:
                continue
            if each.starts_at > starts_at:
                found.append(Span(starts_at, each.starts_at))
            starts_at = each.ends_at  # noqa: PLW2901 - what is left of it
        if starts_at < ends_at:
            found.append(Span(starts_at, ends_at))
    return tuple(found)
