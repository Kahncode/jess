"""
What time off holds back while it lasts (tech §3.11): which routines pause, and what may still reach you.

Time off alone: a public holiday only changes what is planned (D209). Something is held when every space it is about is
off and none of them lets it through; what is about no space is about all of them. A period's own rules count once you
confirmed them, and until then it is fully off.
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.scheduling.spans import Span, meeting, merged, without
from jess.commands.spaces import is_work
from jess.commands.time_off.off import OffTimes, read_periods
from jess.commands.time_off.rules import TimeOffRules
from jess.commands.zones import zone_or_utc
from jess.db.models import Space
from jess.db.notification_models import NotificationKind

# What an outage may have kept from being passed over, and as far as anything is waited for
_BACK, _AHEAD = timedelta(days=60), timedelta(days=400)


@dataclass(frozen=True)
class Period:
    space_id: UUID
    span: Span
    rules: TimeOffRules = field(default_factory=TimeOffRules)


@dataclass(frozen=True)
class Away:
    """Pure: your time off around now, and the spaces there are."""

    off: OffTimes = field(default_factory=OffTimes)
    periods: tuple[Period, ...] = ()
    # Those for work
    work: frozenset[UUID] = frozenset()

    def spans(self, about: Collection[UUID] = ()) -> tuple[Span, ...]:
        """When all of these spaces are off at once. None given: when everything is."""
        if not about:
            return self.off.everywhere
        first, *others = [self.off.of(each) for each in about]
        for each in others:
            first = meeting(first, each)
        return first

    def is_off(self, at: datetime, about: Collection[UUID] = ()) -> bool:
        return any(each.starts_at <= at < each.ends_at for each in self.spans(about))

    def off_at(self, at: datetime) -> frozenset[UUID]:
        return frozenset(each.space_id for each in self.periods if each.span.starts_at <= at < each.span.ends_at)

    def held_until(self, kind: NotificationKind, about: Collection[UUID], now: datetime) -> datetime | None:
        """When a notification may reach you. None: now."""
        found = []
        for space_id in about or self.off.spaces:
            here = (each for each in self.periods if each.space_id == space_id)
            holding = [
                each.span.ends_at
                for each in here
                if each.span.starts_at <= now < each.span.ends_at and kind not in each.rules.notifications
            ]
            if not holding:
                return None
            found.append(max(holding))
        return min(found, default=None)

    def pauses(self, routine_id: UUID, space_id: UUID | None) -> tuple[Span, ...]:
        """When a routine that brings you something doesn't run: about one space, or about them all."""
        goes_on = merged(each.span for each in self.periods if routine_id in each.rules.routines.running)
        named = (each.span for each in self.periods if routine_id in each.rules.routines.paused)
        return merged([*without(self.spans(() if space_id is None else (space_id,)), goes_on), *named])


async def read_away(session: AsyncSession, now: datetime) -> Away:
    names = dict((await session.execute(select(Space.id, Space.name))).all())
    found = await read_periods(session, Span(now - _BACK, now + _AHEAD), await zone_or_utc(session), names)
    return Away(
        OffTimes(tuple(off for _, off in found), frozenset(names)),
        tuple(
            Period(
                off.space_id,
                Span(off.starts_at, off.ends_at),
                TimeOffRules.model_validate(row.rules) if row.confirmed and row.rules else TimeOffRules(),
            )
            for row, off in found
        ),
        frozenset(each for each, name in names.items() if is_work(name)),
    )


async def off_now(session: AsyncSession, now: datetime) -> frozenset[UUID]:
    """The spaces that are off, which what comes to you leaves out."""
    return (await read_away(session, now)).off_at(now)
