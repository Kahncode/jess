"""
The gate (tech §3.12): whether a candidate goes out now, waits, or never does. Pure, and in the order of the spec.

Its last two steps are elsewhere: what goes out together is one notification (`passing`), and what was raised already is
no new candidate (`candidates`).
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from jess.commands.notifications.quiet import COME_THROUGH
from jess.commands.time_off.away import Away
from jess.db.notification_models import NotificationKind, NotificationReason, NotificationState

# A check-in may take a moment to run: what waited for it is looked at again after
AFTER_CHECK_IN = timedelta(minutes=5)
_SENT = {
    NotificationKind.DECISION: NotificationReason.BEFORE_CHECK_IN,
    NotificationKind.FAILURE: NotificationReason.FAILED,
    NotificationKind.ASKED: NotificationReason.ASKED,
    NotificationKind.CHECK_IN: NotificationReason.CHECK_IN,
    NotificationKind.TOGETHER: NotificationReason.TOGETHER,
}


@dataclass(frozen=True)
class Candidate:
    kind: NotificationKind
    sort: str | None
    decide_by: datetime | None
    since: datetime
    # The spaces it is about. None of them: it is about no space
    about: frozenset[UUID] = frozenset()


@dataclass(frozen=True)
class Moment:
    """All that decides, at one moment."""

    now: datetime
    off: frozenset[NotificationKind] = frozenset()
    less: frozenset[str] = frozenset()
    # None: it isn't quiet
    quiet_until: datetime | None = None
    # How many more today; None: no limit
    left: int | None = None
    # The next check-in, or one that is due or running now
    next_check_in: datetime | None = None
    last_check_in: datetime | None = None
    away: Away = field(default_factory=Away)


@dataclass(frozen=True)
class Verdict:
    state: NotificationState
    reason: NotificationReason
    look_at: datetime | None = None


def counts(kind: NotificationKind) -> bool:
    """Against your daily limit: what you gave a time never does."""
    return kind not in COME_THROUGH


def judge(candidate: Candidate, moment: Moment) -> Verdict:
    stopped = (
        _unwanted(candidate, moment)
        or _not_now(candidate, moment)
        or _over_limit(candidate, moment)
        or _for_check_in(candidate, moment)
    )
    return stopped or Verdict(NotificationState.SENT, _SENT[candidate.kind])


def _unwanted(candidate: Candidate, moment: Moment) -> Verdict | None:
    if candidate.kind in moment.off:
        return _refused(NotificationReason.KIND_OFF)
    return _refused(NotificationReason.LESS_OF_THIS) if candidate.sort in moment.less else None


def _not_now(candidate: Candidate, moment: Moment) -> Verdict | None:
    if (until := moment.away.held_until(candidate.kind, candidate.about, moment.now)) is not None:
        return _held(NotificationReason.TIME_OFF, until)
    if moment.quiet_until is None or candidate.kind in COME_THROUGH:
        return None
    return _held(NotificationReason.QUIET_HOURS, moment.quiet_until)


def _over_limit(candidate: Candidate, moment: Moment) -> Verdict | None:
    over = moment.left is not None and moment.left <= 0 and counts(candidate.kind)
    return _refused(NotificationReason.DAILY_LIMIT) if over else None


def _for_check_in(candidate: Candidate, moment: Moment) -> Verdict | None:
    """A decision goes out only when its time would pass before the next check-in, and no check-in had it yet."""
    if candidate.kind is not NotificationKind.DECISION:
        return None
    if moment.last_check_in is not None and moment.last_check_in >= candidate.since:
        return _refused(NotificationReason.TOLD_AT_CHECK_IN)
    by = max(candidate.decide_by or moment.now, moment.now)
    if moment.next_check_in is None or by < moment.next_check_in:
        return None
    return _held(NotificationReason.NEXT_CHECK_IN, max(moment.next_check_in, moment.now) + AFTER_CHECK_IN)


def _refused(reason: NotificationReason) -> Verdict:
    return Verdict(NotificationState.REFUSED, reason)


def _held(reason: NotificationReason, look_at: datetime) -> Verdict:
    return Verdict(NotificationState.HELD, reason, look_at)
