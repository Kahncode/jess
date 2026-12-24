"""
When an item can happen (features §7, tech §3.6): the one place the solver and the screens read it from.

It is where your side and theirs meet: the item's windows and days (`jess.commands.scheduling.inheritance`), and the
opening hours of its place and of its mode. The other rules, a no-go time included, are the solver's to weigh by their
strength. The line on the item's page is given in typed parts, never as a sentence: the app words it.
"""

from collections import defaultdict
from collections.abc import Collection
from datetime import datetime, time, timedelta
from enum import StrEnum
from functools import cached_property
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode
from jess.commands.scheduling.hours import Hours
from jess.commands.scheduling.inheritance import HoursRules, Placed, read_hours_rules, read_placed
from jess.commands.scheduling.kinds import Strength
from jess.commands.scheduling.opening import OpeningView, list_opening_hours
from jess.commands.scheduling.scope import ScopeView
from jess.commands.scheduling.spans import MIDNIGHT, LocalRange, Span, local_ranges, meeting, merged, spans_of
from jess.commands.scheduling.windows import WindowView, list_windows
from jess.commands.series.engine import home_zone
from jess.commands.series.rules import comes_at
from jess.providers.events import Period


class Side(StrEnum):
    """What says when an item can happen: your windows and days, then their hours."""

    WINDOWS = "windows"
    DAYS = "days"
    PLACE = "place"
    MODE = "mode"


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True)


class NamedWindow(_Part):
    id: UUID
    name: str


class WindowsPart(_Part):
    windows: tuple[NamedWindow, ...]
    # Where it comes from and how strict it is; None when nothing speaks for the item: any of your windows
    said_by: ScopeView | None
    strength: Strength | None


class DaysPart(_Part):
    days: tuple[int, ...]
    said_by: ScopeView
    strength: Strength


class TheirHours(_Part):
    """The opening hours of the item's place, or of its mode, in their time zone."""

    place_id: UUID | None
    mode: Mode | None
    time_zone: str
    hours: Hours


class UsualHours(_Part):
    """In your time zone, the same hours on each of these days (0 is Monday). An end at 00:00 is the day's end."""

    days: tuple[int, ...]
    starts: time
    ends: time


class Unmet(_Part):
    """
    The sides that don't meet in the period: `one` and `other`.

    `one` is empty when `other` has no time of its own then, and has several sides when they meet each other, but
    never at a time `other` has too.
    """

    one: tuple[Side, ...]
    other: Side


class FreeRange(_Part):
    starts_at: datetime
    ends_at: datetime


class CanHappen(_Part):
    # In the period, in order, never touching: empty when it can't happen then, and `unmet` says why
    ranges: tuple[FreeRange, ...]
    unmet: Unmet | None
    windows: WindowsPart
    # None: on any day
    days: DaysPart | None
    theirs: tuple[TheirHours, ...]
    # The week the period starts in, without the exceptions on dates: "weekdays, 09:00 to 16:00"
    usual: tuple[UsualHours, ...]


type _Sides = list[tuple[Side, tuple[Span, ...]]]


def _unmet(sides: _Sides) -> Unmet | None:
    """Which two sides don't meet: a side with no time, then a pair, then one against all those before it."""
    for side, spans in sides:
        if not spans:
            return Unmet(one=(), other=side)
    for index, (side, spans) in enumerate(sides):
        for before, theirs in sides[:index]:
            if not meeting(theirs, spans):
                return Unmet(one=(before,), other=side)
    together = sides[0][1]
    for index, (side, spans) in enumerate(sides[1:], start=1):
        together = meeting(together, spans)
        if not together:
            return Unmet(one=tuple(before for before, _ in sides[:index]), other=side)
    return None


class _Week:
    """The hours of every window, day and opening over one stretch of time, each worked out once."""

    def __init__(self, book: _Book, within: Span, *, usual: bool) -> None:
        self._book, self._within, self._usual = book, within, usual
        self._known: dict[Any, tuple[Span, ...]] = {}

    def _hours(self, key: Any, hours: Hours, zone: ZoneInfo) -> tuple[Span, ...]:  # noqa: ANN401 - any hashable
        if key not in self._known:
            self._known[key] = spans_of(lambda day: hours.on(day, usual=self._usual), zone, self._within)
        return self._known[key]

    def _windows(self, ids: tuple[UUID, ...]) -> tuple[Span, ...]:
        if ids not in self._known:
            windows = [self._book.windows[each] for each in ids]
            zones = [ZoneInfo(each.time_zone) if each.time_zone else self._book.zone for each in windows]
            each_spans = [self._hours(w.id, w.hours, zone) for w, zone in zip(windows, zones, strict=True)]
            self._known[ids] = merged(span for spans in each_spans for span in spans)
        return self._known[ids]

    def _days(self, days: tuple[int, ...]) -> tuple[Span, ...]:
        if days not in self._known:
            whole = (LocalRange(MIDNIGHT, MIDNIGHT),)
            self._known[days] = spans_of(
                lambda day: whole if day.weekday() in days else (), self._book.zone, self._within
            )
        return self._known[days]

    def sides(self, item: Placed) -> _Sides:
        found: _Sides = [(Side.WINDOWS, self._windows(self._book.windows_of(item)[1]))]
        if days := self._book.rules.days_of(item):
            found.append((Side.DAYS, self._days(days[1])))
        for opening in self._book.theirs(item):
            side = Side.PLACE if opening.place_id else Side.MODE
            key = opening.place_id or opening.mode
            found.append((side, self._hours(key, opening.hours, ZoneInfo(opening.time_zone))))
        return found


class _Book:
    """Every window, rule and opening hours, read once for all the items asked about."""

    def __init__(
        self, zone: ZoneInfo, windows: list[WindowView], rules: HoursRules, openings: list[OpeningView], within: Span
    ) -> None:
        self.zone, self.rules = zone, rules
        self.windows = {window.id: window for window in windows}
        self._openings = {opening.place_id or opening.mode: opening for opening in openings}
        first = within.starts_at.astimezone(zone).date()
        week = Span(comes_at(first, None, zone), comes_at(first + timedelta(days=7), None, zone))
        self._asked, self._usual = _Week(self, within, usual=False), _Week(self, week, usual=True)

    @cached_property
    def _every_window(self) -> tuple[UUID, ...]:
        return tuple(self.windows)

    def windows_of(self, item: Placed) -> tuple[WindowsPart, tuple[UUID, ...]]:
        said = self.rules.windows_of(item)
        rule, ids = said or (None, self._every_window)
        part = WindowsPart(
            windows=tuple(NamedWindow(id=each, name=self.windows[each].name) for each in ids),
            said_by=rule.applies_to if rule else None,
            strength=rule.strength if rule else None,
        )
        return part, ids

    def theirs(self, item: Placed) -> list[OpeningView]:
        found = [self._openings.get(key) for key in (item.place_id, item.mode) if key is not None]
        return [opening for opening in found if opening is not None]

    def _usual_hours(self, item: Placed) -> tuple[UsualHours, ...]:
        days: dict[LocalRange, set[int]] = defaultdict(set)
        for span in _together(self._usual.sides(item)):
            for day, hours in local_ranges(span, self.zone):
                days[hours].add(day.weekday())
        found = [UsualHours(days=tuple(sorted(on)), starts=at.starts, ends=at.ends) for at, on in days.items()]
        return tuple(sorted(found, key=lambda each: (each.days, each.starts)))

    def can_happen(self, item: Placed) -> CanHappen:
        sides = self._asked.sides(item)
        spans = _together(sides)
        days = self.rules.days_of(item)
        return CanHappen(
            ranges=tuple(FreeRange(starts_at=starts_at, ends_at=ends_at) for starts_at, ends_at in spans),
            unmet=None if spans else _unmet(sides),
            windows=self.windows_of(item)[0],
            days=DaysPart(days=days[1], said_by=days[0].applies_to, strength=days[0].strength) if days else None,
            theirs=tuple(TheirHours(**dict(opening)) for opening in self.theirs(item)),
            usual=self._usual_hours(item),
        )


def _together(sides: _Sides) -> tuple[Span, ...]:
    (_, spans), *others = sides
    for _, each in others:
        spans = meeting(spans, each)
    return spans


async def when_it_can_happen(
    session: AsyncSession, item_ids: Collection[UUID], period: Period
) -> dict[UUID, CanHappen]:
    """
    When each item can happen in the period, by its id.

    Raises `NoTimeZoneError` without a time zone for what follows you, and `ItemNotFoundError` for an unknown item.
    """
    book = _Book(
        await home_zone(session),
        await list_windows(session),
        await read_hours_rules(session),
        await list_opening_hours(session),
        Span(period.starts_at, period.ends_at),
    )
    return {item.id: book.can_happen(item) for item in await read_placed(session, item_ids)}
