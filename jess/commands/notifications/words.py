"""What a notification says, and why it came, as Activity tells it (voice: Notifications)."""

import re
from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from jess.commands.notifications.gate import Moment, Verdict
from jess.commands.runs.cards import time_words
from jess.db.notification_models import NotificationKind, NotificationRow
from jess.db.notification_models import NotificationReason as Why

_TITLE, _BODY, _NAMED = 80, 200, 3
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MARKS = re.compile(r"[*_`#>]+")
HIDDEN = "Something needs you."
_REASONS = {
    Why.FAILED: "Something you depend on failed. I tell you once, however often it fails.",
    Why.ASKED: "You asked me to tell you.",
    Why.CHECK_IN: "It is one of your check-ins.",
    Why.TOGETHER: "It was time for a task we do together.",
    Why.GATHERING: "I wait a moment for what comes with it.",
    Why.TIME_OFF: "You are off. I keep it until you are back, as your time off doesn't let it through.",
    Why.KIND_OFF: "You turned off this kind of notification. {waits}",
    Why.LESS_OF_THIS: 'You said "Less of this". It waits for your next check-in.',
    Why.DAILY_LIMIT: "You had as many notifications today as you allow. {waits}",
    Why.TOLD_AT_CHECK_IN: "Your check-in had it, so I didn't interrupt you for it.",
    Why.NO_DEVICE: "None of your devices takes notifications. {waits}",
    Why.SETTLED: "It was settled before I could tell you.",
}


def why(verdict: Verdict, kind: NotificationKind, decide_by: datetime | None, moment: Moment, zone: ZoneInfo) -> str:
    def said(at: datetime) -> str:
        return time_words(at, moment.now, zone)

    if verdict.reason is Why.QUIET_HOURS and verdict.look_at is not None:
        return f"These are your quiet hours. I tell you when they end, at {said(verdict.look_at)}."
    if verdict.reason is Why.NEXT_CHECK_IN and moment.next_check_in is not None:
        return f"It can wait for your check-in at {said(moment.next_check_in)}."
    if verdict.reason is Why.BEFORE_CHECK_IN and decide_by is not None:
        if moment.next_check_in is None:
            return f"It had to be decided by {said(decide_by)}, and you have no check-in before that."
        return f"It had to be decided by {said(decide_by)}, before your check-in at {said(moment.next_check_in)}."
    waits = "Its chat is in Chats." if kind is NotificationKind.TOGETHER else "It waits in the Inbox."
    return _REASONS[verdict.reason].format(waits=waits)


def from_now_on(sorts: int, next_check_in: datetime | None, now: datetime, zone: ZoneInfo) -> str:
    """Said back to "Less of this"."""
    waits = "this waits" if sorts == 1 else "these wait"
    if next_check_in is None:
        return f"From now on {waits} in the Inbox."
    at = max(next_check_in, now).astimezone(zone)
    today = "today at " if at.date() == now.astimezone(zone).date() else ""
    return f"From now on {waits} for your check-in, {today}{time_words(at, now, zone)}."


def plain(line: str | None) -> str:
    """A card's Markdown line as a lock screen shows it: text on one line, cut short."""
    text = _MARKS.sub("", _LINK.sub(r"\1", line or "")).replace("&lt;", "<")
    return cut(" ".join(text.split()), _BODY)


def cut(text: str, length: int) -> str:
    return text if len(text) <= length else f"{text[: length - 1].rstrip()}…"


def title_and_body(rows: Sequence[NotificationRow]) -> tuple[str, str]:
    if len(rows) == 1:
        return cut(rows[0].title, _TITLE), rows[0].line
    named = [cut(row.title, _TITLE) for row in rows[:_NAMED]]
    more = [f"And {len(rows) - _NAMED} more"] if len(rows) > _NAMED else []
    return f"{len(rows)} things for you", "\n".join(named + more)


def last_of_today(waiting: int, first_by: datetime | None, now: datetime, zone: ZoneInfo) -> str:
    """With the last one your daily limit allows: what waits, and by when."""
    if not waiting:
        return "This is the last one today."
    verb = "waits" if waiting == 1 else "wait"
    by = "" if first_by is None else f", the first by {time_words(first_by, now, zone)}"
    return f"This is the last one today. {waiting} more {verb} in the Inbox{by}."
