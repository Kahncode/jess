"""What a ritual is, as you give it and as it is read: its name, when it runs, and its parts in their order."""

from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from jess.commands.brain.pages import PagePath
from jess.commands.rituals.schedule import Schedule
from jess.commands.scheduling.hours import refuse
from jess.db.ritual_models import NAME_LENGTH, WORDS_LENGTH

_NO_NUL = r"^[^\x00]*$"
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_LENGTH, pattern=r"^[^\x00\r\n]*$")
]
PartWords = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=WORDS_LENGTH, pattern=_NO_NUL)
]
_MOST_PARTS = 20


class Shipped(StrEnum):
    """Stored: never rename one."""

    BRIEF = "brief"
    WRAP = "wrap"
    WEEKLY_REVIEW = "weekly_review"
    # The send list, once you gave it a time of its own
    SEND_LIST = "send_list"


class _Spec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class KeptOn(_Spec):
    """
    The brain page a part of your own keeps what came out of it on.

    With `new`, the page is a template: each time, or each week, gets a copy of its own.
    """

    page: PagePath
    new: Literal["each_time", "each_week"] | None = None


class BuiltInPart(_Spec):
    type: Literal["built_in"] = "built_in"
    # As `GET /api/rituals/parts` names it
    kind: str
    settings: dict[str, Any] = {}


class OwnPart(_Spec):
    """A part of your own: a name, and what you want in your words."""

    type: Literal["own"] = "own"
    name: Name
    words: PartWords
    kept_on: KeptOn | None = None


type PartSpec = Annotated[BuiltInPart | OwnPart, Field(discriminator="type")]


class RitualPartSpec(_Spec):
    # Of a part the ritual has already; None: a new one
    id: UUID | None = None
    is_on: bool = True
    part: PartSpec


class RitualSpec(_Spec):
    """The ritual as it is from now on: its parts are these, in this order."""

    name: Name
    schedule: Schedule
    # You answer it: each part of your own is a chat. Otherwise each ends in a few lines
    answered: bool = False
    parts: Annotated[tuple[RitualPartSpec, ...], Field(max_length=_MOST_PARTS)] = ()

    @model_validator(mode="after")
    def _parts_once(self) -> Self:
        known = [each.id for each in self.parts if each.id is not None]
        if len(set(known)) != len(known):
            refuse("part_twice", "Each part is in the ritual once")
        return self


class RitualPartView(_Spec):
    id: UUID
    is_on: bool
    # What the ritual shows it as: your name for it, or the built-in one's
    name: str
    part: PartSpec
    # The page or the template it names is gone
    page_gone: bool


class RitualView(_Spec):
    id: UUID
    # Its routine: what Automations runs, skips, moves and pauses it by
    routine: str
    # False: it runs by itself only once it was tried, and worked
    is_on: bool
    name: str
    # Which of those Jess ships; None: your own
    shipped: Shipped | None
    schedule: Schedule
    answered: bool
    parts: tuple[RitualPartView, ...]

    @property
    def empty(self) -> bool:
        """Every part is off, or there is none: it doesn't run."""
        return not any(each.is_on for each in self.parts)

    @property
    def spec(self) -> RitualSpec:
        parts = tuple(RitualPartSpec(id=each.id, is_on=each.is_on, part=each.part) for each in self.parts)
        return RitualSpec(name=self.name, schedule=self.schedule, answered=self.answered, parts=parts)
