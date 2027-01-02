"""
What a period's rules let through (tech §3.11): which tasks, when, and how much a day. Pure.

Only rules you confirmed get here. A time is open to a task when every period over it opens it: another one over the same
days, without rules, still closes them.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from jess.commands.items.common import Mode
from jess.commands.scheduling import spans
from jess.commands.time_off.rules import AllowedWindow, DailyHours, ExceptionKind, TimeOffRules


@dataclass(frozen=True)
class Opening:
    """An allowed window on one of the days, less what is blocked."""

    window: AllowedWindow
    spans: tuple[spans.Span, ...]

    @property
    def whole(self) -> spans.Span:
        """From its first moment to its last: what is blocked in between takes nothing anyway."""
        return spans.Span(self.spans[0].starts_at, self.spans[-1].ends_at)

    def lets(self, mode: Mode | None, minutes: int | None) -> bool:
        """A length nobody knows may be too long."""
        longest, modes = self.window.longest_task, self.window.modes
        return (longest is None or (minutes is not None and minutes <= longest)) and (not modes or mode in modes)


@dataclass(frozen=True)
class Fine:
    """What is fine during one period."""

    rules: TimeOffRules
    openings: tuple[Opening, ...]

    def open_to(self, mode: Mode | None, minutes: int | None) -> tuple[spans.Span, ...]:
        return spans.merged(span for each in self.openings if each.lets(mode, minutes) for span in each.spans)

    def may_ask(self, mode: Mode | None, *, urgent: bool) -> Iterator[ExceptionKind]:
        """The kinds it may be of, by what code knows. Whether its words are the kind's is asked apart (`asks`)."""
        for each in self.rules.exceptions:
            if (urgent or not each.urgent_only) and (not each.modes or mode in each.modes):
                yield each


def fine_during(rules: TimeOffRules, span: spans.Span, zone: ZoneInfo) -> Fine:
    found = []
    blocked = spans.merged(part for each in rules.blocked for part in _on_days(each, span, zone))
    for window in rules.allowed:
        for part in _on_days(window, span, zone):
            left = spans.without((part,), blocked)
            found += [Opening(window, left)] if left else []
    return Fine(rules, tuple(found))


def _on_days(hours: DailyHours, span: spans.Span, zone: ZoneInfo) -> Iterator[spans.Span]:
    """A span for each day: a limit is for one day."""
    whole = (spans.LocalRange(hours.starts, hours.ends),)
    for day in spans.days_of(span, zone):
        if hours.days and day.weekday() not in hours.days:
            continue
        yield from spans.spans_of(lambda each, day=day: whole if each == day else (), zone, span)
