"""
What the Inbox shows beside a card (features §9b): the facts its kind keeps elsewhere, read with the card.

Data only, never text to show: the app writes the words (voice: Repeats and reminders, Offline and late, Failures).
Only some cards have one, each kind its own (`DecisionKind.beside`).
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _Beside(BaseModel):
    model_config = ConfigDict(frozen=True)


class ReminderBeside(_Beside):
    """A reminder's task, when the reminder was set, and, when it came late, until when Jess was offline."""

    kind: Literal["reminder"] = "reminder"
    item_id: UUID
    # The project it is in; None: on its own
    project: str | None
    estimate_min: int | None
    set_at: datetime
    # The time it was for
    due_at: datetime
    # It came late: Jess was offline until then
    late_until: datetime | None


class MissedThing(_Beside):
    # The routine, in plain words: "The morning brief"
    name: str
    due_at: datetime


class MissedBeside(_Beside):
    """What the missed card holds, and the reminders that came late meanwhile: they always come."""

    kind: Literal["missed"] = "missed"
    things: list[MissedThing]
    # The time each of them was for, the earliest first
    late_reminders: list[datetime]


class FailureBeside(_Beside):
    """A routine that keeps failing: since when, how often, when it tries next, and its last technical reason."""

    kind: Literal["failure"] = "failure"
    since: datetime
    tries: int
    last_at: datetime
    # None: it has no next time
    next_at: datetime | None
    # When it last worked, None: not once
    last_worked_at: datetime | None
    # The last failed run's output, behind "Show work"
    work: str | None


class CleanupBeside(_Beside):
    """The backups in your bucket near the limit: their size when asked, and when a no is asked about again."""

    kind: Literal["cleanup"] = "cleanup"
    size_bytes: int
    limit_gb: int
    ask_again_bytes: int
    # By how much they grow in a week
    weekly_bytes: int
    # How many months it proposes to keep
    months: int


type Beside = Annotated[ReminderBeside | MissedBeside | FailureBeside | CleanupBeside, Field(discriminator="kind")]
