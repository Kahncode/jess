"""
What the solver takes and what it returns.

Times are moments: whoever calls turns local hours into them, over clock changes (`jess.commands.scheduling.spans`), so
nothing here knows a time zone. A rule says which tasks it applies to; `None` is everything.
"""

from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Span(_Data):
    """From a moment to a later one, the end excluded."""

    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.starts_at >= self.ends_at:
            msg = "A span ends after it starts"
            raise ValueError(msg)
        return self


type Spans = tuple[Span, ...]
Minutes = Annotated[int, Field(ge=1)]


class Priority(StrEnum):
    """An item's own values, the most important first."""

    URGENT = "urgent"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Objective(StrEnum):
    """Chosen for this week, or kept from an earlier one: those come first."""

    CARRIED_OVER = "carried_over"
    THIS_WEEK = "this_week"


class Strength(StrEnum):
    """Hard, firm and soft, with a rule's own values."""

    ALWAYS = "always"
    ASK_FIRST = "ask_first"
    WHEN_POSSIBLE = "when_possible"


class Task(_Data):
    """Work to place. An objective with tasks under it is one too: its length includes theirs (`part_of`)."""

    id: UUID
    # What is left to do. None: not known, so it isn't placed
    minutes: Minutes | None
    # Where it may be, whatever the rules say: nothing is placed outside
    allowed: Spans
    due: AwareDatetime | None = None
    priority: Priority | None = None
    splittable: bool = False
    # Unfinished tasks it comes after. One that isn't in the week keeps it waiting
    waits_for: frozenset[UUID] = frozenset()
    objective: Objective | None = None
    # The task it is under, which only gets blocks of its own for the time its tasks leave, and whose objective it shares
    part_of: UUID | None = None
    # On the way to where it happens and back: free of anything else, unless a task near it shares the trip (`Week.near`)
    travel_there: Annotated[int, Field(ge=0)] = 0
    travel_back: Annotated[int, Field(ge=0)] = 0


class Busy(Span):
    """Time that is taken. A meeting counts as work, for limits and breaks; lunch doesn't."""

    is_meeting: bool = True


class TaskBlock(Span):
    """A block there is already: one you pinned, or one of the current plan."""

    task_id: UUID


class Near(_Data):
    """Two tasks near each other: when one follows the other, one trip of so long is between them, either way."""

    one: UUID
    other: UUID
    minutes: Annotated[int, Field(ge=0)]


class _Rule(_Data):
    id: UUID
    strength: Strength
    tasks: frozenset[UUID] | None = None


class Within(_Rule):
    """Only in these spans: windows, days, preferred times."""

    kind: Literal["within"] = "within"
    spans: Spans


class Outside(_Rule):
    """Never in these spans: no-go times."""

    kind: Literal["outside"] = "outside"
    spans: Spans


class Gap(_Rule):
    """Free time after each block of its tasks; for everything, after each meeting."""

    kind: Literal["gap"] = "gap"
    minutes: Minutes


class Limit(_Rule):
    """
    At most so long, or so many tasks, in each of these spans: a day, an evening, a week.

    Give each day as a span of its own: days that touch, merged as one, would have one limit together.
    `counts_meetings` adds the meetings, and the breaks that work earns by the rules on breaks. `only_for_urgent`: when it
    is "when possible", it gives way only for what is urgent, overdue or would miss its due date (D205).
    """

    kind: Literal["limit"] = "limit"
    spans: Spans
    minutes: Minutes | None = None
    max_tasks: Minutes | None = None
    counts_meetings: bool = False
    always: bool = True  # not one on some days alone, or for one week
    only_for_urgent: bool = False

    @model_validator(mode="after")
    def _one_limit(self) -> Self:
        if (self.minutes is None) == (self.max_tasks is None):
            msg = "A limit is a time or a number of tasks"
            raise ValueError(msg)
        return self


class LongestTask(_Rule):
    """The most of one task in one go."""

    kind: Literal["longest_task"] = "longest_task"
    minutes: Minutes


class LongestWithoutBreak(_Rule):
    """After so long at most, meetings included, a break of at least so long."""

    kind: Literal["longest_without_break"] = "longest_without_break"
    minutes: Minutes
    break_minutes: Minutes


class BreakPerHour(_Rule):
    """
    The break each hour of work earns.

    It is taken together, by the time the longest work without a break is over; without that rule, after an hour, or
    after the block that lasts longer.
    """

    kind: Literal["break_per_hour"] = "break_per_hour"
    break_minutes: Minutes


type Rule = Annotated[
    Within | Outside | Gap | Limit | LongestTask | LongestWithoutBreak | BreakPerHour, Field(discriminator="kind")
]


class Exempt(_Data):
    """
    Your yes to one exception: this firm rule doesn't hold for this task.

    A gap or a break is between blocks: it gives way beside the task's block, whichever of the two the rule is on.
    """

    rule_id: UUID
    task_id: UUID


class Week(_Data):
    """Everything a plan depends on."""

    period: Span
    now: AwareDatetime
    tasks: tuple[Task, ...]
    busy: tuple[Busy, ...] = ()
    pinned: tuple[TaskBlock, ...] = ()
    current: tuple[TaskBlock, ...] = ()
    rules: tuple[Rule, ...] = ()
    exceptions: frozenset[Exempt] = frozenset()
    near: tuple[Near, ...] = ()

    @model_validator(mode="after")
    def _ids_once(self) -> Self:
        for ids in ([task.id for task in self.tasks], [rule.id for rule in self.rules]):
            if len(ids) != len(set(ids)):
                msg = "Each task and each rule is given once"
                raise ValueError(msg)
        return self


class Why(StrEnum):
    """Why a block has its place in the plan."""

    PINNED = "pinned"
    OVERDUE = "overdue"
    # It would miss its due date otherwise
    DUE = "due"
    CARRIED_OVER = "carried_over"
    OBJECTIVE = "objective"
    # Work that matters more waits for it
    NEEDED_FIRST = "needed_first"
    PRIORITY = "priority"


class Block(TaskBlock):
    why: Why
    # It ends after the task's due date
    late: bool = False
    # It was in the current plan, at this time
    kept: bool = False


class WhyNot(StrEnum):
    NO_LENGTH = "no_length"
    # What it waits for isn't in the plan: `waits_for`
    WAITS = "waits"
    # Its allowed time is over or too short, even with nothing else in it
    NOT_ALLOWED = "not_allowed"
    # Meetings and pinned blocks take the time it is allowed
    BUSY = "busy"
    # Rules leave no place, even in a week without other tasks: `rules`
    RULES = "rules"
    # What matters more has the time
    FULL = "full"


class WayOut(_Data):
    """The one firm rule to break for the task to fit, and when it would start."""

    rule_id: UUID
    starts_at: AwareDatetime


class NotPlaced(_Data):
    task_id: UUID
    # What didn't fit: all of the task, or the rest of a splittable one. None: not known
    minutes: int | None
    why: WhyNot
    waits_for: frozenset[UUID] = frozenset()
    rules: tuple[UUID, ...] = ()
    way_out: WayOut | None = None


class Relaxed(Span):
    """A soft rule that isn't kept then, or a firm one you allowed an exception to."""

    rule_id: UUID
    task_ids: frozenset[UUID]


class OverLimit(Relaxed):
    """A span over a limit that gives way only for urgent work: `task_ids` is that work."""

    # How far over, in time or in tasks
    minutes: int | None
    tasks: int | None


class Collision(_Data):
    """A pinned block on something else: reported, never moved."""

    pinned: TaskBlock
    other: Busy | TaskBlock


class Plan(_Data):
    # In order, pinned ones included
    blocks: tuple[Block, ...]
    not_placed: tuple[NotPlaced, ...]
    relaxed: tuple[Relaxed, ...]
    collisions: tuple[Collision, ...]
    over_limit: tuple[OverLimit, ...] = ()
