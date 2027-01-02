"""What a job, a script or a skill of an import would become (features §4b): typed, so that a yes carries it out as it is."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.items.common import Body, Title
from jess.commands.mail_sorting.reading import storable
from jess.commands.routines.schedule import AtTime, FileAdded, FollowsHours, MeetingEnded, NewMail
from jess.commands.routines.spec import Name, OwnPart, ScriptName, ScriptPart, SkillName, SkillPart
from jess.library.plain import has_code

MOST_PARTS = 10


def _in_words(text: object) -> object:
    if isinstance(text, str) and has_code(text):
        msg = "plain words, for someone who reads no code: no code, no file and no function's name"
        raise ValueError(msg)
    return storable(text)


# What it does, as the card says it: nobody is asked about code
Does = Annotated[
    str, BeforeValidator(_in_words), StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]


class _Kept(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _Written(_Kept):
    """One that Jess writes once you kept it."""

    does: Does
    # It came from an earlier import, and is another there since: the one of this name is written again
    update: bool = False
    # You changed it in Jess too, so it isn't written again unless you take it back
    changed_in_jess: bool = False


class ScriptBecomes(_Written):
    kind: Literal["script"] = "script"
    name: ScriptName
    # Jess's own tools it needs, by name
    tools: Annotated[tuple[str, ...], Field(max_length=8)] = ()


class SkillBecomes(_Written):
    kind: Literal["skill"] = "skill"
    name: SkillName


type ImportedPart = Annotated[OwnPart | ScriptPart | SkillPart, Field(discriminator="type")]


class StartsOnEvent(_Kept):
    kind: Literal["when_happens"] = "when_happens"
    event: Annotated[NewMail | FileAdded | MeetingEnded, Field(discriminator="on")]


type ImportedSchedule = Annotated[AtTime | FollowsHours | StartsOnEvent, Field(discriminator="kind")]


class RoutineBecomes(_Kept):
    """What ran by itself. A part names a script or a skill of the same card, or one Jess has."""

    kind: Literal["routine"] = "routine"
    name: Name
    does: Does
    schedule: ImportedSchedule
    parts: Annotated[tuple[ImportedPart, ...], Field(min_length=1, max_length=MOST_PARTS)]
    # The routine it became in an earlier import: it is changed, and no second one is added
    same_as: UUID | None = None
    changed_in_jess: bool = False


class ReminderBecomes(_Kept):
    """A job that was to run once."""

    kind: Literal["reminder"] = "reminder"
    title: Title
    notes: Body = ""
    at: AwareDatetime


type WorkBecomes = ScriptBecomes | SkillBecomes | RoutineBecomes | ReminderBecomes
WRITTEN = (ScriptBecomes, SkillBecomes)


def named_by(routine: RoutineBecomes) -> set[tuple[str, str]]:
    """The scripts and the skills its parts name, each with its kind."""
    return {("script", each.script) for each in routine.parts if isinstance(each, ScriptPart)} | {
        ("skill", each.skill) for each in routine.parts if isinstance(each, SkillPart)
    }
