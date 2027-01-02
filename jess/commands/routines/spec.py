"""What a routine is, as you give it and as it is read: its name, when it runs, and its parts in their order."""

from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from jess.commands.brain.pages import PagePath
from jess.commands.routines.schedule import Schedule
from jess.commands.scheduling.hours import refuse
from jess.db.routine_models import MAX_LENGTH, MIN_LENGTH, NAME_LENGTH, WORDS_LENGTH

_NO_NUL = r"^[^\x00]*$"
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_LENGTH, pattern=r"^[^\x00\r\n]*$")
]
PartWords = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=WORDS_LENGTH, pattern=_NO_NUL)
]
_MOST_PARTS = 20
ScriptName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,59}$")]
SkillName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]


Length = Annotated[int, Field(ge=MIN_LENGTH, le=MAX_LENGTH)]


class Shipped(StrEnum):
    """Stored: never rename one."""

    BRIEF = "brief"
    WRAP = "wrap"
    WEEKLY_REVIEW = "weekly_review"
    GOALS_REVIEW = "goals_review"
    # The send list, once you gave it a time of its own
    SEND_LIST = "send_list"
    # The morning after time off, in place of the brief
    RETURN = "return_briefing"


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
    # As `GET /api/routines/parts` names it
    kind: str
    settings: dict[str, Any] = {}


class OwnPart(_Spec):
    """A part of your own: a name, and what you want in your words."""

    type: Literal["own"] = "own"
    name: Name
    words: PartWords
    kept_on: KeptOn | None = None


class ScriptPart(_Spec):
    """A script of the library, by its name: it calls no model of its own."""

    type: Literal["script"] = "script"
    script: ScriptName
    # What it is given, as its `Given` says. One with a field `found` gets what the parts before it found
    settings: dict[str, Any] = {}


class SkillPart(_Spec):
    """A skill, by its name, which Jess follows."""

    type: Literal["skill"] = "skill"
    skill: SkillName
    # What to follow it with, such as {"language": "French"}
    settings: dict[str, Any] = {}


type PartSpec = Annotated[BuiltInPart | OwnPart | ScriptPart | SkillPart, Field(discriminator="type")]


class RoutinePartSpec(_Spec):
    # Of a part the routine has already; None: a new one
    id: UUID | None = None
    is_on: bool = True
    part: PartSpec


class RoutineSpec(_Spec):
    """The routine as it is from now on: its parts are these, in this order."""

    name: Name
    schedule: Schedule
    # You answer it: each part of your own is a chat. Otherwise each ends in a few lines
    answered: bool = False
    # How long your calendar keeps for it, in minutes: of a review alone. None: as it is
    length_min: Length | None = None
    parts: Annotated[tuple[RoutinePartSpec, ...], Field(max_length=_MOST_PARTS)] = ()

    @model_validator(mode="after")
    def _parts_once(self) -> Self:
        known = [each.id for each in self.parts if each.id is not None]
        if len(set(known)) != len(known):
            refuse("part_twice", "Each part is in the routine once")
        return self


class RoutinePartView(_Spec):
    id: UUID
    is_on: bool
    # What the routine shows it as: your name for it, or the built-in one's
    name: str
    part: PartSpec
    # The page or the template it names is gone
    page_gone: bool
    # The script or the skill it names isn't in use any more
    part_gone: bool = False


class RoutineView(_Spec):
    id: UUID
    # What Automations runs, skips, moves and pauses it by
    runs_as: str
    # False: it runs by itself only once it was tried, and worked
    is_on: bool
    name: str
    # Which of those Jess ships; None: your own
    shipped: Shipped | None
    schedule: Schedule
    answered: bool
    # Asked for in a chat: it goes on with your yes, once you saw what its first run gave
    asked: bool
    # How long your calendar keeps for it, in minutes. None: it keeps none
    length_min: int | None
    # The goals review without a goal for the year: it doesn't come
    waits_for_goal: bool
    parts: tuple[RoutinePartView, ...]

    @property
    def empty(self) -> bool:
        """Every part is off, or there is none: it doesn't run."""
        return not any(each.is_on for each in self.parts)

    @property
    def rests(self) -> bool:
        """It has no next time, whatever its schedule says."""
        return self.empty or self.waits_for_goal

    @property
    def spec(self) -> RoutineSpec:
        parts = tuple(RoutinePartSpec(id=each.id, is_on=each.is_on, part=each.part) for each in self.parts)
        said = {"name": self.name, "schedule": self.schedule, "answered": self.answered}
        return RoutineSpec(**said, length_min=self.length_min, parts=parts)
