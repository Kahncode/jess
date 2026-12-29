"""What the Inbox shows beside a rule in your own words: a week of yours, with what it changes (features §7)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from jess.commands.scheduling.kinds import Strength
from jess.commands.scheduling.scope import ScopeView


class _Shown(BaseModel):
    model_config = ConfigDict(frozen=True)
    starts_at: datetime
    ends_at: datetime


class EventShown(_Shown):
    title: str


class BlockShown(_Shown):
    """A task planned then. `against`: the rule says never at that time."""

    title: str
    against: bool


class RuledOut(_Shown):
    # Of which modes of work; empty: of all it applies to
    modes: list[str] = []
    # Only rather not then
    rather_not: bool = False


class RuledDay(BaseModel, frozen=True):
    day: date
    events: list[EventShown]
    planned: list[BlockShown]
    ruled_out: list[RuledOut]


class OwnRuleBeside(BaseModel, frozen=True):
    """As it was when Jess asked: the rule there would be says the same then, whatever your week became since."""

    kind: Literal["own_rule"] = "own_rule"
    words: str
    strength: Strength
    applies_to: ScopeView
    # What the rule it takes the place of said
    instead_of: str | None
    week: list[RuledDay]
