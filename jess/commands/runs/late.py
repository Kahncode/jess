"""
Late limits (tech §3.4): how long after its time a wake is still worth running, once Jess is back from being offline.

- **A late wake** came due while Jess was offline: before the worker came up, or longer than `LATE_AFTER` ago (an
  update's pause, a database outage). It is a catch-up.
- **Its time** is the latest of its times that has come: a wake late for several of its times runs once, for the last.
- **Within its limit** it runs once, late, and its run says the time it was for (`runs.late_for`). **Past it**, it is
  missed: one card for everything missed (`jess.commands.runs.missed`).

Each routine declares its limit (`Routine.late_limit`): always, however late, unless its use is tied to a time, such as
the morning brief, until noon. You may change it per routine (`routines.set_late_limit`).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

# Claimed more than this after its time, a wake was missed by the loop, which claims within a second while it runs
LATE_AFTER = timedelta(minutes=5)
# The most of a wake's times walked through to find its latest: beyond, the last one reached is its time
_MOST_TIMES = 10_000


@dataclass(frozen=True)
class LateLimit:
    """
    How long after its time a wake is still useful. Neither set: always, however late.

    `within`: this long after its time. `until`: until this time of day, in your home time zone, on the day it was due
    (the next day when that time had passed already).
    """

    within: timedelta | None = None
    until: time | None = None

    def __post_init__(self) -> None:
        if self.within is not None and self.until is not None:
            msg = "A late limit is a duration or a time of day, not both"
            raise ValueError(msg)
        if self.within is not None and self.within < timedelta(0):
            msg = "A late limit can't be negative"
            raise ValueError(msg)

    def deadline(self, due_at: datetime, zone: ZoneInfo) -> datetime | None:
        """The last moment the wake due at `due_at` is still useful; None: always."""
        if self.within is not None:
            return due_at + self.within
        if self.until is None:
            return None
        local = due_at.astimezone(zone)
        end = datetime.combine(local.date(), self.until, zone)
        if end <= local:
            end = datetime.combine(local.date() + timedelta(days=1), self.until, zone)
        return end.astimezone(UTC)


ALWAYS = LateLimit()


def late_before(now: datetime, up_since: datetime) -> datetime:
    """A wake due before this is late: it came due while Jess was offline, before the worker was up or long ago."""
    return max(up_since, now - LATE_AFTER)


def latest_time(next_time: Callable[[datetime], datetime | None], due_at: datetime, now: datetime) -> datetime:
    """The latest of the wake's times up to `now`, from `due_at` on: the one a late wake runs for."""
    latest = due_at
    for _ in range(_MOST_TIMES):
        following = next_time(latest)
        if following is None or following > now or following <= latest:
            break
        latest = following
    return latest


def chosen_limit(declared: LateLimit, *, is_set: bool, within: timedelta | None) -> LateLimit:
    """The routine's late limit: yours once you set it (a duration, or always), the one its code declares otherwise."""
    if not is_set:
        return declared
    return ALWAYS if within is None else LateLimit(within=within)
