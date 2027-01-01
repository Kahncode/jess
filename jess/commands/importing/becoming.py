"""What a thing of an import would become, and what an answer changes in it: typed, so that a yes carries it out as it is."""

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, TypeAdapter

from jess.commands.captures.reading import Day
from jess.commands.importing.work import ReminderBecomes, RoutineBecomes, ScriptBecomes, SkillBecomes, WorkBecomes
from jess.commands.items.common import Body, Priority, Title
from jess.commands.items.labels import LabelName
from jess.commands.mail_sorting.reading import storable
from jess.commands.series.commands import Rule

MOST_THINGS, MOST_QUESTIONS = 100, 10
Why = Annotated[str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Heading = Annotated[
    str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
ProjectName = Annotated[
    str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class PartKind(StrEnum):
    """Stored: never rename one. In the order they are gone through."""

    TASKS = "tasks"
    RULES = "rules"
    NOTES = "notes"
    # What ran by itself, with its scripts and its skills
    WORK = "work"


# Notes are grouped, and wait: what writes them isn't built yet
GONE_THROUGH = (PartKind.TASKS, PartKind.RULES, PartKind.WORK)


class Outcome(StrEnum):
    PROPOSED = "proposed"
    SKIPPED = "skipped"
    LEFT_OUT = "left_out"


class _Kept(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TaskBecomes(_Kept):
    kind: Literal["task"] = "task"
    title: Title
    notes: Body = ""
    # Paused where it was
    someday: bool = False
    due: Day | None = None
    repeats: Rule | None = None
    priority: Priority | None = None
    labels: Annotated[tuple[LabelName, ...], Field(max_length=20)] = ()
    # By its name: the one there is, or a new one
    project: ProjectName | None = None
    steps: Annotated[tuple[Title, ...], Field(max_length=50)] = ()
    # The task it is, when you have it already. It isn't added again
    same_as: UUID | None = None
    # You, or a model, said that it isn't the one of a close title: it is added, whatever there is by its title
    another: bool = False
    # It came from an earlier import, and is another there since
    update: bool = False
    # You changed it in Jess too, so nothing of it is written unless you take it back
    changed_in_jess: bool = False


class RuleBecomes(_Kept):
    """A line of how to work with you."""

    kind: Literal["rule"] = "rule"
    page: Literal["together", "judging"]
    line: Annotated[
        str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


type AnyBecomes = TaskBecomes | RuleBecomes | WorkBecomes
type Becomes = Annotated[
    TaskBecomes | RuleBecomes | ScriptBecomes | SkillBecomes | RoutineBecomes | ReminderBecomes,
    Field(discriminator="kind"),
]
BECOMES: TypeAdapter[AnyBecomes] = TypeAdapter(Becomes)


class NewThing(_Kept):
    piece_ids: Annotated[tuple[UUID, ...], Field(min_length=1)]
    becomes: Becomes | None
    why: Why
    outcome: Outcome


class ChangeThings(_Kept):
    """What an answer changes in these things, by their positions in the part. A field that isn't given stays."""

    things: Annotated[tuple[Annotated[int, Field(ge=0)], ...], Field(min_length=1)]
    skip: bool | None = None
    someday: bool | None = None
    project: ProjectName | None = None
    # It is another task than the one there is
    another: bool = False

    def of(self, becomes: AnyBecomes) -> AnyBecomes:
        if not isinstance(becomes, TaskBecomes):
            return becomes
        given: dict[str, object] = {}
        if self.someday is not None:
            given["someday"] = self.someday
        if self.project is not None:
            given["project"] = self.project
        if self.another:
            given |= {"another": True, "same_as": None, "update": False, "changed_in_jess": False}
        return becomes.model_copy(update=given)


class KeptOption(_Kept):
    label: Heading
    changes: tuple[ChangeThings, ...] = ()


class NewQuestion(_Kept):
    title: Heading
    options: Annotated[tuple[KeptOption, ...], Field(min_length=2, max_length=4)]


class NewCard(_Kept):
    """What one card shows of a part. The things an answer changes are counted from its own first one."""

    things: Annotated[tuple[NewThing, ...], Field(max_length=MOST_THINGS)]
    questions: Annotated[tuple[NewQuestion, ...], Field(max_length=MOST_QUESTIONS)] = ()


def left_out(piece_ids: Sequence[UUID], why: str) -> NewThing:
    return NewThing(piece_ids=tuple(piece_ids), becomes=None, why=why, outcome=Outcome.LEFT_OUT)


def is_out(thing: NewThing) -> bool:
    return thing.outcome == Outcome.LEFT_OUT
