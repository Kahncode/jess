"""A condition as a command gives it: what it checks, and the deadline it fires on if it hasn't come true by then."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from jess.commands.items.common import Status


class _Spec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ItemStatusIs(_Spec):
    """When an item's status changes: to `status` ("when Book the room is done"), or, with none, to any other."""

    kind: Literal["items.status"] = "items.status"
    item_id: UUID
    status: Status | None = Status.DONE


class TimePasses(_Spec):
    """When a moment has come."""

    kind: Literal["time.passed"] = "time.passed"
    at: AwareDatetime


class EventEnds(_Spec):
    """When a calendar event has ended, as it is then: moved, its new end; cancelled or deleted, at once."""

    kind: Literal["events.ended"] = "events.ended"
    # Its id in the copy of the calendars (`GET /api/calendar/events`)
    event_id: UUID


class EventChanges(_Spec):
    """When someone else than Jess changes a calendar event's time, place, title or status, or deletes it."""

    kind: Literal["events.changed"] = "events.changed"
    event_id: UUID


class ReplyArrives(_Spec):
    """When someone else writes in a thread of emails. An automatic answer isn't one: its return date moves the deadline."""

    kind: Literal["mail.replied"] = "mail.replied"
    connection_id: UUID
    # The provider's id
    thread_id: Annotated[str, Field(min_length=1, max_length=255)]


type ConditionSpec = Annotated[
    ItemStatusIs | TimePasses | EventEnds | EventChanges | ReplyArrives, Field(discriminator="kind")
]


class OnCondition(_Spec):
    """When a condition comes true, or at its deadline, whichever comes first: it fires once."""

    kind: Literal["condition"] = "condition"
    condition: ConditionSpec
    deadline: AwareDatetime
