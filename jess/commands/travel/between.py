"""
The trips of a day (features §7): from each place to the next, and from home, or where you stay, and back at its ends.

Each `Between` is worked out by itself, from what it says alone. So a digest of that tells whether a trip is to be
worked out again, without asking Google Maps.
"""

import hashlib
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from jess.commands.travel.rules import TravelMode, TravelRules
from jess.commands.travel.stays import Stay
from jess.commands.travel.stops import Anchor, Stop


class Way(StrEnum):
    """Stored with each trip: never rename one."""

    THERE = "there"
    BACK = "back"


type Key = tuple[Anchor, Way]


@dataclass(frozen=True)
class Between:
    """The time between two places of a day, None at its ends. `during`: `after` is while you are somewhere else."""

    before: Stop | None
    after: Stop | None
    during: bool = False

    @property
    def stay(self) -> Stay | None:
        """Both are from the same one."""
        stop = self.after or self.before
        return stop.stay if stop else None

    @property
    def keys(self) -> tuple[Key, ...]:
        """The way back from the first, and the way to the second, whether or not each needs a block."""
        back = [(self.before.anchor, Way.BACK)] if self.before else []
        there = [(self.after.anchor, Way.THERE)] if self.after else []
        return (*back, *there)

    def is_over(self, now: datetime) -> bool:
        """Nothing about it is to come: what is written stays as it is."""
        if self.after is not None:
            return self.after.starts_at <= now
        return self.before is None or self.before.ends_at <= now


def betweens_of(stops: Iterable[Stop], zone: ZoneInfo) -> list[Between]:
    """In order. A day is the one it begins on, where you are. The day you leave has two: from home, and from there."""
    days: dict[tuple[date, Stay | None], list[Stop]] = defaultdict(list)
    for stop in sorted(stops, key=lambda each: (each.starts_at, each.ends_at, str(each.anchor))):
        days[stop.starts_at.astimezone(zone).date(), stop.stay].append(stop)
    found = []
    for day in days.values():
        last: Stop | None = None
        for stop in day:
            if last is not None and stop.ends_at <= last.ends_at and stop.starts_at < last.ends_at:
                found.append(Between(None, stop, during=True))
                continue
            found.append(Between(last, stop))
            last = None if stop.one_way else stop
        if last is not None:
            found.append(Between(last, None))
    return found


@dataclass(frozen=True)
class Around:
    """What every trip depends on."""

    home: str | None
    rules: TravelRules
    # The Google Maps key in use, None without one
    key: str | None

    def digest(self, between: Between, asked: Mapping[Key, TravelMode]) -> str:
        said: list[Any] = [self.home, self.key, self.rules.model_dump_json(), between.during]
        for stop in (between.before, between.after):
            if stop is not None:
                said += [stop.anchor, stop.place, stop.goes_in]
        said += [between.before and between.before.ends_at.timestamp()]
        said += [between.after and between.after.starts_at.timestamp()]
        said += [asked.get(key) for key in between.keys]
        said += [between.stay] if between.stay else []
        return hashlib.sha256(repr(said).encode()).hexdigest()
