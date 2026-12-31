"""
Quiet hours (D162): the time outside your windows, where you are. Nothing else sets them.

Pure: from your windows as they are, each time asked. Only what you gave a time comes through: your reminders and your
check-ins.
"""

from datetime import datetime, timedelta

from jess.commands.routines.schedule import YourHours
from jess.commands.scheduling.spans import Span
from jess.db.notification_models import NotificationKind

COME_THROUGH = frozenset({NotificationKind.ASKED, NotificationKind.CHECK_IN})
_DAY = timedelta(days=1)
# With no window that far, it is asked again a day later
_LOOKS_AHEAD = 400
_WEEK = 7


def quiet_until(hours: YourHours, now: datetime) -> datetime | None:
    """When the quiet hours end. None: it isn't quiet now, or you have no windows, so nothing says when it is."""
    if not hours.windows:
        return None
    today = now.astimezone(hours.zone).date()
    # From the day before: a window in another time zone may still be open
    for number in range(-1, _LOOKS_AHEAD):
        ahead = [span for span, _ in hours.on(today + number * _DAY) if span.ends_at > now]
        if any(span.starts_at <= now for span in ahead):
            return None
        # One that starts later the day before never hides one open since today
        if number >= 0 and ahead:
            return min(span.starts_at for span in ahead)
    return now + _DAY


def quiet_times(hours: YourHours, now: datetime) -> list[Span]:
    """The quiet hours of the week from now, in order, the one it is in first. None without windows."""
    today = now.astimezone(hours.zone).date()
    # A week around it: what is quiet now may have begun days ago, and the last may end days after
    spans = [span for number in range(-_WEEK, 2 * _WEEK + 1) for span, _ in hours.on(today + number * _DAY)]
    found: list[Span] = []
    open_until: datetime | None = None
    for span in sorted(spans):
        if open_until is not None and span.starts_at > open_until:
            found.append(Span(open_until, span.starts_at))
        open_until = span.ends_at if open_until is None else max(open_until, span.ends_at)
    return [each for each in found if each.ends_at > now and each.starts_at < now + _WEEK * _DAY]
