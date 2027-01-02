"""
When an item can happen (features §7, tech §3.6): the one place the solver and the screens read it from.

It is where your side and theirs meet: the item's windows and days (`jess.commands.scheduling.inheritance`), and the
opening hours of its place, or its own while its place has none, those of its mode, and those of each person it needs to
reach (D140). The other rules, a no-go time included, are the solver's to weigh by their strength. The line on the item's
page is given in typed parts (`parts`), never as a sentence: the app words it.
"""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import cached_property
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode
from jess.commands.scheduling.hours import Hours
from jess.commands.scheduling.inheritance import HoursRules, Placed, read_hours_rules, read_placed
from jess.commands.scheduling.item_hours import ItemHours
from jess.commands.scheduling.kinds import HoursRule, Strength
from jess.commands.scheduling.opening import KnownOpening, list_opening_hours
from jess.commands.scheduling.parts import (
    Above,
    CanHappen,
    DaysPart,
    FreeRange,
    NamedPerson,
    NamedWindow,
    ReachedPerson,
    Side,
    TheirHours,
    Unmet,
    UsualHours,
    WindowsPart,
)
from jess.commands.scheduling.rules import RuleView
from jess.commands.scheduling.scope import ScopeView
from jess.commands.scheduling.spans import MIDNIGHT, LocalRange, Span, local_ranges, meeting, merged, spans_of
from jess.commands.scheduling.windows import WindowNotFoundError, WindowView, list_windows
from jess.commands.series.engine import home_zone
from jess.commands.series.rules import comes_at
from jess.providers.events import Period


@dataclass(frozen=True)
class _Reached:
    """A side with its moments; `person`: who it is, when it is someone."""

    side: Side
    spans: tuple[Span, ...]
    person: ReachedPerson | None = None


type _Sides = list[_Reached]


def _unmet(sides: _Sides) -> Unmet | None:
    """Which two sides don't meet: a side with no time, then a pair, then one against all those before it."""
    for each in sides:
        if not each.spans:
            return _said([], each)
    for index, each in enumerate(sides):
        for before in sides[:index]:
            if not meeting(before.spans, each.spans):
                return _said([before], each)
    together = sides[0].spans
    for index, each in enumerate(sides[1:], start=1):
        together = meeting(together, each.spans)
        if not together:
            return _said(sides[:index], each)
    return None


def _said(one: _Sides, other: _Reached) -> Unmet:
    people = tuple(each.person for each in (*one, other) if each.person is not None)
    return Unmet(one=tuple(dict.fromkeys(each.side for each in one)), other=other.side, people=people)


def _key(opening: KnownOpening) -> UUID | Mode | None:
    return opening.place_id or opening.item_id or opening.mode or opening.person_id


class _Week:
    """The hours of every window, day and opening over one stretch of time, each worked out once."""

    def __init__(self, book: Book, within: Span, *, usual: bool) -> None:
        self._book, self._within, self._usual = book, within, usual
        self._known: dict[Any, tuple[Span, ...]] = {}

    def _hours(self, key: Any, hours: Hours, zone: ZoneInfo) -> tuple[Span, ...]:  # noqa: ANN401 - any hashable
        if key not in self._known:
            self._known[key] = spans_of(lambda day: hours.on(day, usual=self._usual), zone, self._within)
        return self._known[key]

    def windows(self, ids: tuple[UUID, ...]) -> tuple[Span, ...]:
        if ids not in self._known:
            windows = [self._book.windows[each] for each in ids]
            zones = [ZoneInfo(each.time_zone) if each.time_zone else self._book.zone for each in windows]
            each_spans = [self._hours(w.id, w.hours, zone) for w, zone in zip(windows, zones, strict=True)]
            self._known[ids] = merged(span for spans in each_spans for span in spans)
        return self._known[ids]

    def days(self, days: tuple[int, ...]) -> tuple[Span, ...]:
        if days not in self._known:
            whole = (LocalRange(MIDNIGHT, MIDNIGHT),)
            self._known[days] = spans_of(
                lambda day: whole if day.weekday() in days else (), self._book.zone, self._within
            )
        return self._known[days]

    def sides(self, item: Placed) -> _Sides:
        found: _Sides = [_Reached(Side.WINDOWS, self.windows(self._book.windows_of(item)[1]))]
        if days := self._book.rules.days_of(item):
            found.append(_Reached(Side.DAYS, self.days(days[1])))
        return found + self.theirs(item)

    def theirs(self, item: Placed) -> _Sides:
        found: _Sides = []
        for opening, person in self._book.theirs(item):
            side = Side.PLACE if opening.place_id else Side.ITEM if opening.item_id else Side.MODE
            spans = self._hours(_key(opening), opening.hours, ZoneInfo(opening.time_zone))
            if person is None:
                found.append(_Reached(side, spans))
            else:
                hours = {"time_zone": opening.time_zone, "hours": opening.hours}
                found.append(_Reached(Side.PERSON, spans, ReachedPerson(**dict(person), **hours)))
        return found


class Book:
    """Every window, rule and opening hours, read once for all the items asked about."""

    def __init__(
        self, zone: ZoneInfo, windows: list[WindowView], rules: HoursRules, openings: list[KnownOpening], within: Span
    ) -> None:
        self.zone, self.rules = zone, rules
        self.windows = {window.id: window for window in windows}
        self._openings = {_key(opening): opening for opening in openings}
        first = within.starts_at.astimezone(zone).date()
        week = Span(comes_at(first, None, zone), comes_at(first + timedelta(days=7), None, zone))
        self.asked, self._usual = _Week(self, within, usual=False), _Week(self, week, usual=True)

    @cached_property
    def every_window(self) -> tuple[UUID, ...]:
        return tuple(self.windows)

    def work_windows_of(self, space_id: UUID) -> tuple[UUID, ...]:
        """The windows a space has for work: among those its hours say, else among all of yours."""
        levels = (self.rules.spaces.get(space_id), self.rules.everything)
        said = (rule.parameters.windows for rule in levels if rule and isinstance(rule.parameters, HoursRule))
        ids = next((windows for windows in said if windows), self.every_window)
        return tuple(each for each in ids if self.windows[each].work)

    def windows_of(self, item: Placed, *, above: bool = False) -> tuple[WindowsPart, tuple[UUID, ...]]:
        said = self.rules.windows_of(item, above=above)
        rule, ids = said or (None, self.every_window)
        part = WindowsPart(
            windows=tuple(NamedWindow(id=each, name=self.windows[each].name) for each in ids),
            said_by=rule.applies_to if rule else None,
            strength=rule.strength if rule else None,
        )
        return part, ids

    def _days_part(self, item: Placed, *, above: bool = False) -> DaysPart | None:
        if (said := self.rules.days_of(item, above=above)) is None:
            return None
        rule, days = said
        return DaysPart(days=days, said_by=rule.applies_to, strength=rule.strength)

    def theirs(self, item: Placed) -> list[tuple[KnownOpening, NamedPerson | None]]:
        """The hours it depends on, and whose they are when they are someone's. A person without any limits nothing."""
        reached = self._openings.get(item.place_id) or self._openings.get(item.id)
        found = [(reached, None), (self._openings.get(item.mode), None)]
        found += [(self._openings.get(person.id), person) for person in item.people]
        return [(opening, person) for opening, person in found if opening is not None]

    def never_reached(self, item: Placed, within: Span) -> Unmet | None:
        """Why no window of yours meets the hours it depends on then, whatever its rules. None: some time does."""
        sides = [_Reached(Side.WINDOWS, self.asked.windows(self.every_window)), *self.asked.theirs(item)]
        return _unmet([replace(each, spans=meeting(each.spans, (within,))) for each in sides])

    def _usual_hours(self, item: Placed) -> tuple[UsualHours, ...]:
        days: dict[LocalRange, set[int]] = defaultdict(set)
        for span in _together(self._usual.sides(item)):
            for day, hours in local_ranges(span, self.zone):
                days[hours].add(day.weekday())
        found = [UsualHours(days=tuple(sorted(on)), starts=at.starts, ends=at.ends) for at, on in days.items()]
        return tuple(sorted(found, key=lambda each: (each.days, each.starts)))

    def can_happen(self, item: Placed) -> CanHappen:
        sides = self.asked.sides(item)
        spans = _together(sides)
        return CanHappen(
            ranges=tuple(FreeRange(starts_at=starts_at, ends_at=ends_at) for starts_at, ends_at in spans),
            unmet=None if spans else _unmet(sides),
            windows=self.windows_of(item)[0],
            days=self._days_part(item),
            above=Above(windows=self.windows_of(item, above=True)[0], days=self._days_part(item, above=True)),
            theirs=tuple(TheirHours(**dict(opening), person=person) for opening, person in self.theirs(item)),
            usual=self._usual_hours(item),
        )


def _together(sides: _Sides) -> tuple[Span, ...]:
    spans = sides[0].spans
    for each in sides[1:]:
        spans = meeting(spans, each.spans)
    return spans


async def when_it_can_happen(
    session: AsyncSession, item_ids: Collection[UUID], period: Period
) -> dict[UUID, CanHappen]:
    """
    When each item can happen in the period, by its id.

    Raises `NoTimeZoneError` without a time zone for what follows you, and `ItemNotFoundError` for an unknown item.
    """
    book = await read_book(session, period, await read_hours_rules(session), await list_opening_hours(session))
    return {item.id: book.can_happen(item) for item in await read_placed(session, item_ids)}


async def read_book(session: AsyncSession, period: Period, rules: HoursRules, openings: list[KnownOpening]) -> Book:
    within = Span(period.starts_at, period.ends_at)
    return Book(await home_zone(session), await list_windows(session), rules, openings, within)


async def if_it_said(session: AsyncSession, item_id: UUID, hours: ItemHours, period: Period) -> CanHappen:
    """When the item could happen if it said this, before it is saved. It writes nothing."""
    [item] = await read_placed(session, [item_id])
    rules = await read_hours_rules(session)
    items = {each: rule for each, rule in rules.items.items() if each != item_id}
    if hours.windows or hours.days:
        said = HoursRule(windows=hours.windows, days=hours.days)
        own = rules.items.get(item_id)
        strength = hours.strength or (own.strength if own else Strength.WHEN_POSSIBLE)
        # Not a rule there is: its id is never read
        items[item_id] = RuleView(id=item_id, parameters=said, strength=strength, applies_to=ScopeView(item_id=item_id))
    openings = await list_opening_hours(session)
    if hours.theirs is not None:
        openings = [each for each in openings if _key(each) not in (item.place_id, item_id)]
        if (given := hours.theirs.opening) is not None:
            of = {"place_id": item.place_id, "item_id": None if item.place_id else item_id}
            openings.append(KnownOpening(mode=None, person_id=None, **of, **dict(given)))
    if not set(hours.windows) <= {window.id for window in await list_windows(session)}:
        raise WindowNotFoundError
    return (await read_book(session, period, replace(rules, items=items), openings)).can_happen(item)
