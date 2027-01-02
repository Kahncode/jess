"""
When each space is off, and why: time off, and the public holidays for work (features §7b).

Only what an event or a calendar there is now says: time off whose calendar is no longer connected says nothing.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from functools import cached_property
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import exists, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of
from jess.commands.items.common import Mode
from jess.commands.scheduling import spans
from jess.commands.scheduling.inheritance import Placed
from jess.commands.series.rules import comes_at
from jess.commands.spaces import is_work
from jess.commands.time_off.fine import Fine, fine_during
from jess.commands.time_off.holidays import Holiday, read_holidays
from jess.commands.time_off.rules import ExceptionKind, TimeOffRules
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.models import Space
from jess.db.time_off_models import TimeOff, TimeOffAsk, TimeOffYes


class WhyOff(StrEnum):
    TIME_OFF = "time_off"
    HOLIDAY = "holiday"


class Off(BaseModel):
    """A time a space is off. `title`: its event's, or the holiday's name."""

    # The time off's; None: a holiday
    id: UUID | None = None
    # The events it is, in Jess's copy: one for each account that has the calendar
    event_ids: tuple[UUID, ...] = ()
    space_id: UUID
    space: str
    why: WhyOff
    title: str
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class Asking:
    """Time that something may ask to be planned in, and the kind of thing it would be."""

    kind: ExceptionKind
    starts_at: datetime
    spans: tuple[spans.Span, ...]
    # Whether it is of that kind, as a model said of its title. None: it didn't say yet
    is_it: bool | None = None


@dataclass(frozen=True)
class OffTimes:
    """Every time a space is off in a period, whole, the earliest first."""

    found: tuple[Off, ...] = ()
    spaces: frozenset[UUID] = field(default_factory=frozenset)
    # By time off, for those whose rules you confirmed. Any other is fully off
    fine: Mapping[UUID, Fine] = field(default_factory=dict)
    # By item: the times you said yes to for it
    yeses: Mapping[UUID, tuple[spans.Span, ...]] = field(default_factory=dict)
    # By item, its title and a kind's words: whether it is of that kind. Without an answer, it isn't
    of_kind: Mapping[tuple[UUID, str, str], bool] = field(default_factory=dict)

    @cached_property
    def by_space(self) -> Mapping[UUID, tuple[spans.Span, ...]]:
        times: dict[UUID, list[spans.Span]] = defaultdict(list)
        for each in self.found:
            times[each.space_id].append(spans.Span(each.starts_at, each.ends_at))
        return {space_id: spans.merged(each) for space_id, each in times.items()}

    def of(self, space_id: UUID) -> tuple[spans.Span, ...]:
        return self.by_space.get(space_id, ())

    def _fine(self, each: Off) -> Fine | None:
        return None if each.id is None else self.fine.get(each.id)

    def _closed_by(self, each: Off, mode: Mode | None, minutes: int | None) -> tuple[spans.Span, ...]:
        """A period you gave rules to says it for the holidays in it too."""
        whole = (spans.Span(each.starts_at, each.ends_at),)
        if (fine := self._fine(each)) is not None:
            return spans.without(whole, fine.open_to(mode, minutes))
        if each.why is not WhyOff.HOLIDAY:
            return whole
        ruled = (one for one in self.found if one.space_id == each.space_id and self._fine(one))
        return spans.without(whole, spans.merged(spans.Span(one.starts_at, one.ends_at) for one in ruled))

    def closed(self, item: Placed, minutes: int | None) -> tuple[spans.Span, ...]:
        """When nothing of this length is planned for the item: its space is off, and neither rules nor a yes let it."""
        mine = (each for each in self.found if each.space_id == item.space_id)
        found = spans.merged(span for each in mine for span in self._closed_by(each, item.mode, minutes))
        return spans.without(found, self.yeses.get(item.id, ()))

    def opened(self, space_id: UUID) -> tuple[spans.Span, ...]:
        """What the rules open to anything of the space."""
        mine = (fine for each in self.found if each.space_id == space_id and (fine := self._fine(each)))
        return spans.merged(span for fine in mine for each in fine.openings for span in each.spans)

    def asking(self, item: Placed, minutes: int | None, title: str, *, urgent: bool) -> tuple[Asking, ...]:
        """Where it may ask to be planned all the same, by kind. What another period closes stays closed."""
        found, mine = [], [each for each in self.found if each.space_id == item.space_id]
        for each in mine:
            if (fine := self._fine(each)) is None:
                continue
            others = [span for one in mine if one is not each for span in self._closed_by(one, item.mode, minutes)]
            closed = spans.without(self._closed_by(each, item.mode, minutes), spans.merged(others))
            kinds = fine.may_ask(item.mode, urgent=urgent)
            for kind in kinds if closed else ():
                is_it = self.of_kind.get((item.id, title, kind.words))
                found.append(Asking(kind, each.starts_at, closed, is_it))
        return tuple(found)

    @cached_property
    def everywhere(self) -> tuple[spans.Span, ...]:
        """When every space is off."""
        each = [self.of(space_id) for space_id in sorted(self.spaces)]
        together = each[0] if each else ()
        for one in each[1:]:
            together = spans.meeting(together, one)
        return together

    def within(self, span: spans.Span) -> list[Off]:
        return [each for each in self.found if each.starts_at < span.ends_at and each.ends_at > span.starts_at]


async def off_times(
    session: AsyncSession, within: spans.Span, zone: ZoneInfo, as_if: Mapping[UUID, TimeOffRules] | None = None
) -> OffTimes:
    """`as_if`: these rules for these periods, as if you had confirmed them: to show what a plan would do."""
    names = dict((await session.execute(select(Space.id, Space.name))).all())
    periods = await _periods(session, within, zone, names)
    found, said = [each for each, _ in periods], {each.id: rules for each, rules in periods} | dict(as_if or {})
    fine = {
        each.id: fine_during(rules, spans.Span(each.starts_at, each.ends_at), zone)
        for each in found
        if each.id is not None and (rules := said[each.id]) is not None
    }
    holidays = await read_holidays(session, _first(within, zone), _last(within, zone))
    found += _holidays(holidays, names, zone)
    ordered = sorted(found, key=lambda e: (e.starts_at, e.ends_at, e.space_id))
    of_kind = {}
    if any(each.rules.exceptions for each in fine.values()):
        row = TimeOffAsk
        query = select(row.item_id, row.title, row.words, row.is_it).where(row.is_it.is_not(None))
        of_kind = {(each.item_id, each.title, each.words): each.is_it for each in await session.execute(query)}
    return OffTimes(tuple(ordered), frozenset(names), fine, await _yeses(session, within), of_kind)


async def _yeses(session: AsyncSession, within: spans.Span) -> dict[UUID, tuple[spans.Span, ...]]:
    row, found = TimeOffYes, defaultdict[UUID, list[spans.Span]](list)
    query = select(row.item_id, row.starts_at, row.ends_at)
    for each in await session.execute(query.where(row.starts_at < within.ends_at, row.ends_at > within.starts_at)):
        found[each.item_id].append(spans.Span(each.starts_at, each.ends_at))
    return {item_id: spans.merged(each) for item_id, each in found.items()}


async def read_periods(
    session: AsyncSession, within: spans.Span, zone: ZoneInfo
) -> list[tuple[Off, TimeOffRules | None]]:
    """Your time off alone, the earliest first, each with its rules once you confirmed them."""
    names = dict((await session.execute(select(Space.id, Space.name))).all())
    return sorted(await _periods(session, within, zone, names), key=lambda each: (each[0].starts_at, each[0].space_id))


def _first(within: spans.Span, zone: ZoneInfo) -> date:
    return within.starts_at.astimezone(zone).date()


def _last(within: spans.Span, zone: ZoneInfo) -> date:
    return within.ends_at.astimezone(zone).date()


async def _periods(
    session: AsyncSession, within: spans.Span, zone: ZoneInfo, names: Mapping[UUID, str]
) -> list[tuple[Off, TimeOffRules | None]]:
    """Each with its rules, once you confirmed them, until it ended when that was before its event said."""
    row, event = TimeOff, CalendarEventRow
    connected = exists().where(CalendarRow.external_id == row.calendar_id)
    near = or_(
        (row.starts_at < within.ends_at) & (row.ends_at > within.starts_at),
        (row.starts_on <= _last(within, zone)) & (row.ends_on > _first(within, zone)),
    )
    in_copy = (
        select(func.array_agg(event.id).label("ids"), func.min(event.title).label("title"))
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(CalendarRow.external_id == row.calendar_id, event.external_id == row.event_id)
        .correlate(row)
        .lateral()
    )
    query = (
        select(row, in_copy.c.ids, in_copy.c.title)
        .join(in_copy, true())
        .where(connected, near)
        .execution_options(populate_existing=True)
    )
    found = []
    for each, ids, named in await session.execute(query):
        starts_at, ends_at = times_of(each, zone)
        if each.ended_at is not None and (ends_at := min(ends_at, each.ended_at)) <= starts_at:
            continue
        of = {"space_id": each.space_id, "space": names[each.space_id], "why": WhyOff.TIME_OFF}
        off = Off(
            id=each.id,
            event_ids=tuple(sorted(ids or ())),
            **of,
            title=named or "",
            starts_at=starts_at,
            ends_at=ends_at,
        )
        found.append((off, TimeOffRules.model_validate(each.rules) if each.confirmed else None))
    return found


def _holidays(holidays: Iterable[Holiday], names: Mapping[UUID, str], zone: ZoneInfo) -> list[Off]:
    return [
        Off(
            event_ids=each.event_ids,
            space_id=space_id,
            space=name,
            why=WhyOff.HOLIDAY,
            title=each.name,
            starts_at=comes_at(each.starts_on, None, zone),
            ends_at=comes_at(each.ends_on, None, zone),
        )
        for each in holidays
        for space_id, name in names.items()
        if is_work(name)
    ]
