"""What a thing of an import would become, and what an answer changes in it: typed, so that a yes carries it out as it is."""

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, TypeAdapter

from jess.commands.brain.known import one_line
from jess.commands.brain.paths import PageKind, page_path
from jess.commands.captures.reading import Day
from jess.commands.importing.work import ReminderBecomes, RoutineBecomes, ScriptBecomes, SkillBecomes, WorkBecomes
from jess.commands.items.common import Body, Priority, Title
from jess.commands.items.labels import LabelName
from jess.commands.mail_sorting.reading import storable
from jess.commands.series.commands import Rule

MOST_THINGS, MOST_QUESTIONS = 100, 10
# Why a text is left out without being read, and the longest that is, in characters
HELD = "This seems to give me orders, so I took nothing from it. It has a card of its own"
UNREAD = "I can't read any words in this file"
TOO_LONG = "This is too long for me to go through"
LONGEST = 400_000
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


class LeftLines(_Kept):
    """Lines of a note that aren't on its page, as they were, and why."""

    lines: Annotated[str, Field(min_length=1)]
    why: Why


class NoteBecomes(_Kept):
    """
    A page of the brain, of one note or of several that are one.

    Whose words they are isn't here: only your answer to a question of code's says so (`importing.authors`).
    """

    kind: Literal["note"] = "note"
    page: Literal[PageKind.PERSON, PageKind.COMPANY, PageKind.PROJECT, PageKind.NOTE]
    name: Annotated[str, AfterValidator(lambda name: page_path(f"{name}.md").removesuffix(".md"))]
    # The notes as they were, one after the other: what the page says but for what code adds when it is kept
    text: str
    # In a model's words
    summary: Annotated[str, AfterValidator(one_line), Field(max_length=300)] = ""
    links: Annotated[tuple[str, ...], Field(max_length=20)] = ()
    left_out: tuple[LeftLines, ...] = ()
    # Whose claim it stays, whatever you answer: a page of the web, or words that seemed to give orders
    claimed_by: str | None = None
    # The page an earlier import made of it: what is new is added there
    page_id: UUID | None = None


class CoreBecomes(_Kept):
    """A line of the core facts. It is added by a yes of its own alone, so it starts skipped."""

    kind: Literal["core"] = "core"
    line: Annotated[str, BeforeValidator(storable), AfterValidator(one_line), Field(min_length=1, max_length=500)]


class FileBecomes(_Kept):
    """A file kept among the sources, and linked from the pages of the notes that show it."""

    kind: Literal["file"] = "file"
    name: Annotated[str, Field(min_length=1, max_length=255)]


type AnyBecomes = TaskBecomes | RuleBecomes | NoteBecomes | CoreBecomes | FileBecomes | WorkBecomes
type Becomes = Annotated[
    TaskBecomes
    | RuleBecomes
    | NoteBecomes
    | CoreBecomes
    | FileBecomes
    | ScriptBecomes
    | SkillBecomes
    | RoutineBecomes
    | ReminderBecomes,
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
