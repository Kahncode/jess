"""What a run of the planner did, or why it did nothing, as it is kept (`plan_runs`) and as the API gives it."""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from jess.commands.calendars.syncing import UnreadCalendar
from jess.commands.calendars.writes import LeftEvent
from jess.commands.scheduling.parts import Unmet
from jess.solver.types import Why, WhyNot


class _Kept(BaseModel):
    """Stored: never rename a field, nor a value of its enums."""

    model_config = ConfigDict(frozen=True)


class When(_Kept):
    starts_at: datetime
    ends_at: datetime


class PlannedBlock(_Kept):
    """A block the plan added or moved: `was` is where it was before."""

    block_id: UUID
    item_id: UUID
    title: str
    now: When
    was: When | None = None
    why: Why
    # It ends after the task's due date
    late: bool


class RemovedBlock(_Kept):
    """A block that is gone: its task is among those that didn't fit, or isn't to be planned any more."""

    item_id: UUID
    title: str
    was: When


class ChangedInGoogle(_Kept):
    """A block you moved or deleted in Google since the last replan. `now`: None once deleted, or on a day alone."""

    item_id: UUID
    title: str
    was: When | None
    now: When | None
    deleted: bool


class WayOutKind(StrEnum):
    NEXT_WEEK = "next_week"
    DROP = "drop"
    ALLOW_EXCEPTION = "allow_exception"
    GIVE_LENGTH = "give_length"


class OfferedException(_Kept):
    """The one firm rule to break for the task to fit, and when it would start."""

    rule_id: UUID
    starts_at: datetime


class DidNotFit(_Kept):
    item_id: UUID
    title: str
    due: date | None
    # The week it had been moved to by then, by its first day
    plan_from: date | None = None
    # What didn't fit: all of it, or the rest. None: its length isn't known
    minutes: int | None
    why: WhyNot
    # `waits`: the items it comes after
    waits_for: tuple[UUID, ...] = ()
    # `rules`: those that leave no place
    rules: tuple[UUID, ...] = ()
    # `not_allowed`: whose hours don't meet in the weeks planned. None: they do, but not for long enough
    unmet: Unmet | None = None
    # Only those that exist
    ways_out: tuple[WayOutKind, ...]
    exception: OfferedException | None = None


class RelaxedRule(_Kept):
    """A rule the plan doesn't keep then: one of "when possible", or one you allowed an exception to."""

    rule_id: UUID
    item_ids: tuple[UUID, ...]
    starts_at: datetime
    ends_at: datetime


class WentOver(_Kept):
    """A task a day is longer for: urgent, or due before there is time within your limit."""

    item_id: UUID
    title: str
    due: date | None
    # What was left to do of it. None: a plan kept before this was said
    minutes: int | None = None


class DayOverLimit(_Kept):
    """A day the plan made longer than a limit of yours, and why (D205)."""

    day: date
    rule_id: UUID
    # By how much, in time or in tasks, as the limit is
    minutes: int | None
    tasks: int | None
    because: tuple[WentOver, ...]


class PinnedOnSomething(_Kept):
    """A block you pinned that is on a meeting, or on another pinned block: it isn't moved."""

    item_id: UUID
    title: str
    starts_at: datetime
    ends_at: datetime


class PlanResult(_Kept):
    period: When
    moved: tuple[PlannedBlock, ...] = ()
    added: tuple[PlannedBlock, ...] = ()
    removed: tuple[RemovedBlock, ...] = ()
    changed_in_google: tuple[ChangedInGoogle, ...] = ()
    did_not_fit: tuple[DidNotFit, ...] = ()
    relaxed: tuple[RelaxedRule, ...] = ()
    over_limit: tuple[DayOverLimit, ...] = ()
    collisions: tuple[PinnedOnSomething, ...] = ()
    # Due after the period, with too little time left before
    due_at_risk: tuple[UUID, ...] = ()


class WhyRefused(StrEnum):
    # `unread` says which calendars, and why
    CALENDAR_UNREAD = "calendar_unread"
    NO_TIME_ZONE = "no_time_zone"
    # The Jess calendar isn't set up
    NO_JESS_CALENDAR = "no_jess_calendar"
    # The calendar couldn't be written: `left` is what couldn't be taken back
    WRITE_FAILED = "write_failed"
    # Something changed each time, while it was planned
    KEPT_CHANGING = "kept_changing"
    # An exception: its time was taken since, or the task no longer needs one
    NO_LONGER_FREE = "no_longer_free"
    # One of your rules in your own words didn't answer, or not with times: `rule`
    RULE_UNANSWERED = "rule_unanswered"
    # Something unexpected stopped it
    FAILED = "failed"


class UnansweredRule(_Kept):
    rule_id: UUID
    words: str


class Refusal(_Kept):
    why: WhyRefused
    rule: UnansweredRule | None = None
    unread: tuple[UnreadCalendar, ...] = ()
    left: tuple[LeftEvent, ...] = ()
    detail: Annotated[str, Field(max_length=500)] = ""


class RefusedError(Exception):
    """Ends a run: nothing is planned, and nothing of it was written but what the refusal names."""

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.why.value)
        self.refusal = refusal
