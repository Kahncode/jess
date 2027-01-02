"""
Your rules and hours as the solver takes them (tech §3.6): local hours as moments, and what each rule applies to.

What an item's windows and days are is a rule of the kind "hours" with its strength, so the solver may relax it. What
nothing relaxes is where a task is `allowed`: in some window of yours, whichever, while who it needs can be reached.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, NamedTuple
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRange
from jess.commands.planning.allowed import DuringOff, lent_to, may_ask, where_allowed
from jess.commands.planning.away import days_travelling
from jess.commands.planning.own_words import OwnRule, answers_to, applies, as_rules, read_given
from jess.commands.planning.tasks import Wanted
from jess.commands.scheduling import spans
from jess.commands.scheduling.can_happen import Book, read_book
from jess.commands.scheduling.inheritance import Placed, read_hours_rules, read_placed
from jess.commands.scheduling.kinds import (
    BreakPerHourRule,
    GapRule,
    HoursRule,
    LimitDayRule,
    LimitTravelDayRule,
    LimitWeekRule,
    LongestTaskRule,
    LongestWithoutBreakRule,
    NoGoRule,
    OwnWordsRule,
    PreferredRule,
)
from jess.commands.scheduling.opening import list_opening_hours
from jess.commands.scheduling.parts import Unmet
from jess.commands.scheduling.rules import RuleView, list_rules
from jess.commands.scheduling.scope import ScopeView
from jess.commands.series.rules import comes_at
from jess.commands.time_off.off import Asking, OffTimes, off_times
from jess.commands.time_off.rules import TimeOffRules
from jess.db.planning_models import KeptDay, PlanException
from jess.library.planning import Times
from jess.providers.events import Period
from jess.solver.types import (
    BreakPerHour,
    Exempt,
    Gap,
    Limit,
    LongestTask,
    LongestWithoutBreak,
    Outside,
    Rule,
    Span,
    Spans,
    Strength,
    Within,
)

_DAY, _WEEK = timedelta(days=1), 7
type _Days = tuple[date, ...]


@dataclass(frozen=True)
class Hours:
    """Where each item is allowed, and every rule for the solver."""

    allowed: dict[UUID, tuple[spans.Span, ...]]
    rules: tuple[Rule, ...]
    # The solver's rules by id: the rule of yours each one comes from
    origins: dict[UUID, UUID]
    exceptions: frozenset[Exempt]
    # Those that can't be anywhere in what is left of the weeks planned, whatever the rules: whose hours don't meet
    unmet: dict[UUID, Unmet]
    # When nothing of each item is planned as its space is off, for those whose space ever is
    off: dict[UUID, tuple[spans.Span, ...]] = field(default_factory=dict)
    # Where each may ask to be planned all the same
    asking: dict[UUID, tuple[Asking, ...]] = field(default_factory=dict)


def as_spans(found: Iterable[spans.Span]) -> Spans:
    return tuple(Span(starts_at=each.starts_at, ends_at=each.ends_at) for each in found)


@dataclass
class _Translation:
    zone: ZoneInfo
    # Every day of the weeks planned
    days: _Days
    items: list[Placed]
    off: OffTimes
    # Those you keep to your limit
    kept_days: frozenset[date]
    # Those you travel on, also after these weeks: a due date further out counts them (`feasibility`)
    travel_days: _Days
    rules: list[Rule] = field(default_factory=list)
    origins: dict[UUID, UUID] = field(default_factory=dict)

    def on_days(self, weekdays: Collection[int] | None, starts: time, ends: time) -> Spans:
        """The same local hours on each of the days planned."""
        return self._on([day for day in self.days if weekdays is None or day.weekday() in weekdays], starts, ends)

    def _on(self, days: Iterable[date], starts: time, ends: time) -> Spans:
        """One span for each day: a limit is for one day."""
        found = []
        for day in days:
            last = day + _DAY if ends == spans.MIDNIGHT else day
            starts_at, ends_at = comes_at(day, starts, self.zone), comes_at(last, ends, self.zone)
            if starts_at < ends_at:  # a clock change may skip all of it
                found.append(Span(starts_at=starts_at, ends_at=ends_at))
        return tuple(found)

    def weeks(self) -> Spans:
        firsts = self.days[::_WEEK]
        return tuple(
            Span(
                starts_at=comes_at(day, None, self.zone), ends_at=comes_at(day + timedelta(days=_WEEK), None, self.zone)
            )
            for day in firsts
        )

    def tasks_of(self, scope: ScopeView) -> frozenset[UUID] | None:
        """None: everything."""
        if (scope.space_id, scope.item_id, scope.mode) == (None, None, None):
            return None
        return frozenset(each.id for each in self.items if applies(scope, each))

    def add(self, rule: RuleView) -> None:  # noqa: C901 - one case for each kind
        tasks = self.tasks_of(rule.applies_to)
        if tasks is not None and not tasks:
            return
        said = {"id": rule.id, "strength": Strength(rule.strength.value), "tasks": tasks}
        self.origins[rule.id] = rule.id
        match rule.parameters:
            case NoGoRule(days=days, starts=starts, ends=ends):
                self.rules.append(Outside(**said, spans=self.on_days(days, starts, ends)))
            case PreferredRule(days=days, starts=starts, ends=ends):
                self.rules.append(Within(**said, spans=self.on_days(days, starts, ends)))
            case GapRule(minutes=minutes):
                self.rules.append(Gap(**said, minutes=minutes))
            case LimitDayRule(minutes=minutes, tasks=most, starts=starts, ends=ends):
                counts = {
                    "minutes": minutes,
                    "max_tasks": most,
                    "counts_meetings": tasks is None and minutes is not None,
                }
                self._add_day_limit(said, counts, self.days, (starts or spans.MIDNIGHT, ends or spans.MIDNIGHT))
            case LimitTravelDayRule(minutes=minutes):
                self._add_day_limit(said, {"minutes": minutes}, self.travel_days)
            case LimitWeekRule(minutes=minutes):
                self.rules.append(Limit(**said, spans=self.weeks(), minutes=minutes))
            case LongestTaskRule(minutes=minutes):
                self.rules.append(LongestTask(**said, minutes=minutes))
            case LongestWithoutBreakRule(minutes=minutes, break_minutes=least):
                self.rules.append(LongestWithoutBreak(**said, minutes=minutes, break_minutes=least))
            case BreakPerHourRule(break_minutes=minutes):
                self.rules.append(BreakPerHour(**said, break_minutes=minutes))
            case HoursRule() | OwnWordsRule():
                pass  # `add_hours`: which one holds for an item is inherited. `add_own`: what it answered

    def _add_day_limit(
        self,
        said: dict[str, Any],
        most: dict[str, Any],
        days: _Days,
        hours: tuple[time, time] = (spans.MIDNIGHT, spans.MIDNIGHT),
    ) -> None:
        """One that is "when possible" gives way for urgent work only, and always holds on the days you keep to it."""
        gives_way = said["strength"] is Strength.WHEN_POSSIBLE
        kept = self.kept_days if gives_way else frozenset()
        if within := self._on([day for day in days if day not in kept], *hours):
            self.rules.append(Limit(**said, spans=within, only_for_urgent=gives_way, **most))
        if within := self._on([day for day in days if day in kept], *hours):
            made = uuid.uuid5(said["id"], "kept")
            self.origins[made] = said["id"]
            self.rules.append(Limit(**said | {"id": made, "strength": Strength.ALWAYS}, spans=within, **most))

    def own(self, rule: RuleView, said: OwnWordsRule) -> OwnRule:
        tasks = frozenset(each.id for each in self.items if applies(rule.applies_to, each))
        return OwnRule(rule.id, said, Strength(rule.strength.value), tasks)

    def add_own(self, rule: OwnRule, answers: Mapping[UUID, Times]) -> None:
        for made in as_rules(rule, answers, self.days, self.zone):
            self.origins[made.id] = rule.id
            self.rules.append(made)

    def add_hours(self, book: Book) -> None:
        """
        Each rule on hours, for the items that get their windows from it, their days, or both.

        Both are one rule for the solver, so one exception to it is enough.
        """
        groups: dict[_HoursOf, set[UUID]] = defaultdict(set)
        by_id: dict[UUID, RuleView] = {}
        for item in self.items:
            windows, days = book.rules.windows_of(item), book.rules.days_of(item)
            said = {rule.id: rule for rule, _ in (each for each in (windows, days) if each)}
            by_id |= said
            for rule_id, rule in said.items():
                # The hours of its space or of everything, never those you gave the item, its project or its mode
                general = rule.applies_to.item_id is None and rule.applies_to.mode is None
                lent = lent_to(book, self.off, item.space_id) if general else ()
                by_windows = bool(windows) and windows[0].id == rule_id
                by_days = bool(days) and days[0].id == rule_id
                groups[_HoursOf(rule_id, by_windows, by_days, item.space_id if lent else None, lent)].add(item.id)
        for of, items in groups.items():
            rule, parameters = by_id[of.rule_id], by_id[of.rule_id].parameters
            assert isinstance(parameters, HoursRule)  # noqa: S101 - `HoursRules` has no other
            sides = [book.asked.windows(parameters.windows)] if of.windows else []
            sides += [book.asked.days(parameters.days or ())] if of.days else []
            within = spans.merged([*(sides[0] if len(sides) == 1 else spans.meeting(*sides)), *of.lent])
            made = uuid.uuid5(of.rule_id, f"{of.windows}-{of.days}" + (f"-{of.space_id}" if of.lent else ""))
            self.origins[made] = of.rule_id
            strength = Strength(rule.strength.value)
            self.rules.append(Within(id=made, strength=strength, tasks=frozenset(items), spans=as_spans(within)))


class _HoursOf(NamedTuple):
    """A rule on hours as it holds for some items: what they get from it."""

    rule_id: UUID
    windows: bool
    days: bool
    # The space of the items, when others lend it time
    space_id: UUID | None
    lent: tuple[spans.Span, ...]


async def read_hours(  # noqa: PLR0913, PLR0917 - the items, and the times
    session: AsyncSession,
    item_ids: Collection[UUID],
    days: _Days,
    until: datetime,
    now: datetime,
    zone: ZoneInfo,
    busy: Sequence[BusyRange],
    *,
    also: Sequence[Placed] = (),
    keep_day: date | None = None,
    own_words: bool = True,
    wanted: Mapping[UUID, Wanted] | None = None,
    as_if: Mapping[UUID, TimeOffRules] | None = None,
) -> Hours:
    """
    For these items, on the days planned; where each is allowed goes on until `until`, for due dates further out.

    `busy`: your calendars, for your rules in your own words: `UnansweredError` when one wasn't asked about them yet.

    `also`: what is to be placed and is no item, such as a meeting that isn't agreed yet.

    `keep_day`: a day to keep to your limit, beside those that are already.

    `own_words`: False leaves out your rules in your own words.

    `wanted`: the tasks among them, for how long each is. `as_if`: as in `off_times`.
    """
    period = Period(starts_at=comes_at(days[0], None, zone), ends_at=until)
    book = await read_book(session, period, await read_hours_rules(session), await list_opening_hours(session))
    items = [*await read_placed(session, item_ids), *also]
    off = await off_times(session, spans.Span(period.starts_at, period.ends_at), zone, as_if)
    during = DuringOff(off, wanted or {})
    kept = (await session.execute(select(KeptDay.day).where(KeptDay.day.in_(days)))).scalars()
    travel_days = await days_travelling(session, days[0], until.astimezone(zone).date())
    made = _Translation(zone, days, items, off, frozenset({*kept, *([keep_day] if keep_day else [])}), travel_days)
    rules = await list_rules(session)
    for rule in rules:
        made.add(rule)
    made.add_hours(book)
    asked = [each for each in rules if each.is_on] if own_words else []
    if own := [made.own(each, each.parameters) for each in asked if isinstance(each.parameters, OwnWordsRule)]:
        given = await read_given(session, days, zone, book.windows.values(), busy, items)
        for rule, answers in (await answers_to(session, given, own)).items():
            made.add_own(next(each for each in own if each.id == rule), answers)
    yes = select(PlanException.rule_id, PlanException.item_id).where(PlanException.until > now)
    given = {(rule_id, item_id) for rule_id, item_id in await session.execute(yes)}
    exceptions = frozenset(
        Exempt(rule_id=made_id, task_id=item_id)
        for made_id, rule_id in made.origins.items()
        for said, item_id in given
        if said == rule_id
    )
    allowed = {item.id: where_allowed(book, item, during) for item in items}
    ends_at = comes_at(days[-1] + _DAY, None, zone)
    left = spans.Span(max(now, period.starts_at), ends_at)
    unmet = {item.id: why for item in items if (why := book.never_reached(item, left))} if now < ends_at else {}
    made.rules += during.limits(items)
    return Hours(allowed, tuple(made.rules), made.origins, exceptions, unmet, *_off_of(book, items, during))


def _off_of(
    book: Book, items: Iterable[Placed], during: DuringOff
) -> tuple[dict[UUID, tuple[spans.Span, ...]], dict[UUID, tuple[Asking, ...]]]:
    off = {item.id: times for item in items if (times := during.closed(item))}
    return off, {item.id: found for item in items if item.id in off and (found := may_ask(book, item, during))}
