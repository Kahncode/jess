"""What the Inbox shows beside the rules of time off: three days as the planner would make them (features §7b)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from jess.commands.decisions.own_rule import EventShown


class OffHours(BaseModel):
    model_config = ConfigDict(frozen=True)
    starts_at: datetime
    ends_at: datetime


class OffDay(BaseModel, frozen=True):
    """Stored with its card: never rename a field. `closed` and `open`: what the rules say of the spaces that are off."""

    which: Literal["before", "typical", "back"]
    day: date
    events: list[EventShown]
    planned: list[EventShown]
    closed: list[OffHours]
    open: list[OffHours]


class TimeOffRulesBeside(BaseModel, frozen=True):
    """As it was when Jess asked."""

    kind: Literal["time_off_rules"] = "time_off_rules"
    # The spaces that are off, and the first and the last day
    spaces: list[str]
    first: date
    last: date
    days: list[OffDay]
