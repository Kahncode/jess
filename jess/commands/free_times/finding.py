"""Three free times for a meeting: on days of their own first, and within every rule of yours when they can be."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import NamedTuple
from uuid import uuid7
from zoneinfo import ZoneInfo

from jess.commands.free_times.gathering import Around
from jess.commands.planning.beside import Hold, place_block
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.gathering import task_block
from jess.commands.planning.rules import as_spans
from jess.commands.scheduling import spans
from jess.commands.series.rules import comes_at

MOST = 3
_DAY, _QUARTER = timedelta(days=1), timedelta(minutes=15)
# How often a time that begins at an odd minute is looked for again, at the next quarter of an hour
_TRIES = 3


class Fit(NamedTuple):
    span: spans.Span
    # It is over a limit or a break of yours that holds "when possible"
    over_a_wish: bool


@dataclass(frozen=True)
class _Search:
    around: Around
    zone: ZoneInfo
    block: BlockNow

    def look(self, taken: Sequence[spans.Span], hold: Hold) -> spans.Span | None:
        """The next free time apart from these. From a quarter of an hour when that day has one."""
        first = self._place(taken, hold)
        found, less = first, list(taken)
        for _ in range(_TRIES):
            if found is None or first is None or self._day(found) != self._day(first):
                return first
            if not (odd := found.starts_at.minute % (_QUARTER.seconds // 60)):
                return found
            quarter = found.starts_at + _QUARTER - timedelta(minutes=odd)
            less.append(spans.Span(found.starts_at, quarter))
            found = self._place(less, hold)
        return first

    def _place(self, taken: Sequence[spans.Span], hold: Hold) -> spans.Span | None:
        gathered, left = self.around.gathered, spans.merged(taken)
        (task,) = gathered.week.tasks
        allowed = tuple(spans.Span(each.starts_at, each.ends_at) for each in task.allowed)
        here = task.model_copy(update={"allowed": as_spans(spans.without(allowed, left))})
        week = gathered.week.model_copy(update={"tasks": (here,)})
        others = [task_block(each) for each in gathered.staying]
        found = place_block(replace(gathered, week=week), self.block, others, (hold,))
        return found[0] if found else None

    def _day(self, span: spans.Span) -> spans.Span:
        day = span.starts_at.astimezone(self.zone).date()
        return spans.Span(comes_at(day, None, self.zone), comes_at(day + _DAY, None, self.zone))

    def days(self, found: Sequence[Fit]) -> list[spans.Span]:
        """The days they begin on, and the rest of one that ends after midnight."""
        return [taken for each in found for taken in (self._day(each.span), each.span)]


def find_times(around: Around) -> list[Fit]:
    """
    The earliest first, three at most. It takes processor time: call it in a thread.

    Another day comes before a second time on one, even over a limit or a break you want "when possible". Your hours,
    days and no-go times hold whatever their strength, as do all rules that ask first.
    """
    gathered = around.gathered
    starts_at, (task,) = gathered.week.period.starts_at, gathered.week.tasks
    ends_at = starts_at + timedelta(minutes=task.minutes or 0)
    block = BlockNow(uuid7(), around.meeting_id, "work", starts_at, ends_at, None, pinned=False, event_id=None)
    search, found = _Search(around, gathered.horizon.zone, block), list[Fit]()
    for other_days in (True, False):
        for hold in (Hold.ALL, Hold.HOURS):
            while len(found) < MOST:
                fit = search.look(search.days(found) if other_days else [each.span for each in found], hold)
                if fit is None:
                    break
                found.append(Fit(fit, over_a_wish=hold is not Hold.ALL))
    return sorted(found)
