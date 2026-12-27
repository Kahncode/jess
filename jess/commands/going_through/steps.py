"""
The three typed answers a source is gone through with (tech §2.9, §4.2): its topics, what each is, and what it matches.

Each is one call of a reader with no tools. Code acts on nothing else of them: a number, a kind, a day, or one of the
short names it gave itself. The words are someone else's, kept as such.
"""

from collections.abc import Collection, Sequence
from datetime import date, timedelta
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.captures.interpreting import Known
from jess.commands.captures.reading import Day, Name, Reading, ReadingWait, Said, What
from jess.commands.items.common import Estimate, Owner
from jess.commands.mail_sorting.reading import storable

MOST_TOPICS = 40
_NUDGE = timedelta(days=1)

Ref = Annotated[str, StringConstraints(max_length=10)]
_Line = Annotated[
    str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]


class _Said(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TopicSaid(_Said):
    summary: _Line
    first: Annotated[int, Field(ge=0)]
    last: Annotated[int, Field(ge=0)]
    # Copied from the text
    excerpt: Annotated[str, BeforeValidator(storable), StringConstraints(min_length=1, max_length=500)]


class Split(_Said):
    """Step one: what the text is about, one after the other."""

    topics: Annotated[list[TopicSaid], Field(max_length=MOST_TOPICS)]


class Kind(StrEnum):
    """What a topic is. Stored with its segment: never rename one."""

    NOTHING = "nothing"
    FACT = "fact"
    YOUR_TASK = "your_task"
    YOU_PROMISED = "you_promised"
    THEY_PROMISED = "they_promised"
    OFFER = "offer"
    REFERENCE = "reference"


class KindSaid(_Said):
    number: int
    kind: Kind
    title: Annotated[Name, BeforeValidator(storable)]
    notes: Annotated[str, BeforeValidator(storable), StringConstraints(max_length=1_000)] = ""
    due: Day | None = None
    minutes: Estimate | None = None
    # Who said it, or promised it
    who: _Line | None = None


class Kinds(_Said):
    """Step two: what each topic is."""

    topics: list[KindSaid]


class MatchSaid(_Said):
    number: int
    same_as: Ref | None = None
    project: Ref | None = None
    new_project: Annotated[Name, BeforeValidator(storable)] | None = None
    # Whom it is about, of the people given
    person: Ref | None = None


class Matches(_Said):
    """Step three: what there is already that each is about."""

    topics: list[MatchSaid]


def missing(numbers: Sequence[int], wanted: Collection[int]) -> str | None:
    """What is wrong with the numbers of an answer, in words for the model."""
    return (
        None if sorted(numbers) == sorted(wanted) else f"Give one answer for each topic, by its number: {list(wanted)}"
    )


def unmatched(answer: Matches, wanted: Collection[int], known: Known, people: Collection[str]) -> str | None:
    if (wrong := missing([each.number for each in answer.topics], wanted)) is not None:
        return wrong
    for each in answer.topics:
        if each.same_as is not None and each.same_as not in known.items:
            return f"Topic {each.number}: no task {each.same_as} was given"
        if each.project is not None and each.project not in known.projects:
            return f"Topic {each.number}: no project {each.project} was given"
        if each.person is not None and each.person not in people:
            return f"Topic {each.number}: no person {each.person} was given"
    return None


def reading_of(  # noqa: PLR0913 - all that a topic came to
    kind: KindSaid, match: MatchSaid, known: Known, *, person_id: UUID | None, said: Said, excerpt: str
) -> Reading:
    """What code proposes of a topic: what there is comes first, then a project there is, then a new one."""
    same_as = known.items[match.same_as].id if match.same_as else None
    project_id = known.projects[match.project].id if match.project else None
    given = {
        "said": excerpt,
        "title": kind.title,
        "notes": kind.notes,
        "same_as": same_as,
        "project_id": project_id,
        "new_project": None if same_as or project_id else match.new_project,
        "person_ids": () if person_id is None else (person_id,),
        "source": said,
    }
    match kind.kind:
        case Kind.NOTHING | Kind.REFERENCE:
            return Reading(what=What.NOTHING, **given)
        case Kind.FACT:
            return Reading(what=What.NOTE, fact=True, **given)
        case Kind.THEY_PROMISED:
            wait = ReadingWait(who=(kind.who or "Them")[:200], what=kind.title, chase_on=_after(kind.due))
            return Reading(what=What.WAITING, wait=wait, **given)
        case Kind.OFFER:
            return Reading(what=What.TASK, owner=Owner.JESS, **given)
        case Kind.YOUR_TASK | Kind.YOU_PROMISED:
            return Reading(what=What.TASK, due=kind.due, estimate_min=kind.minutes, **given)


def _after(promised: date | None) -> date | None:
    """When to nudge: the day after it was promised for. None: the usual time."""
    return None if promised is None else promised + _NUDGE
