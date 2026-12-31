"""
How Jess read one thing of a capture: typed, with the ids it stands for, so that code can carry it out as it is.

Kept with the thing (`capture_things.reading`): a yes carries out a proposal, and an answer completes what was unclear.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.decisions.templates import PlainText
from jess.commands.decisions.templates import Title as Question
from jess.commands.items.common import Body, Estimate, Mode, Owner
from jess.commands.items.labels import LabelName
from jess.commands.items.waiting import What as WaitedFor
from jess.commands.items.waiting import Who
from jess.commands.places.commands import Address

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# A day anything is due: far enough to be meant, and one every date around it exists for
Day = Annotated[date, Field(ge=date(2001, 1, 1), lt=date(2200, 1, 1))]


class What(StrEnum):
    TASK = "task"
    PROJECT = "project"
    # Someone owes it to you
    WAITING = "waiting"
    SOMEDAY = "someday"
    # Something to know, with nothing to do
    NOTE = "note"
    NOTHING = "nothing"


class _Kept(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ReadingWait(_Kept):
    who: Who
    what: WaitedFor
    chase_on: Day | None = None


class Changes(_Kept):
    """What an answer, or you, change of a reading: the fields given alone."""

    what: What | None = None
    title: Name | None = None
    owner: Owner | None = None
    # One there is, or the name of a new one
    project_id: UUID | None = None
    new_project: Name | None = None
    label_ids: tuple[UUID, ...] | None = None
    due: Day | None = None
    for_this_week: bool | None = None
    estimate_min: Estimate | None = None
    mode: Mode | None = None
    # Whether it needs to reach the people it is with
    reach_people: bool | None = None
    # Who owes it to you, and what: needed to make it `waiting`
    wait: ReadingWait | None = None
    # The task it is; null: it is another one
    same_as: UUID | None = None


class ReadingChoice(_Kept):
    label: PlainText
    changes: Changes

    def never_jess(self) -> Self:
        given = self.changes.model_dump(exclude_unset=True, exclude={"owner"})
        return self.model_copy(update={"changes": Changes(**given)})


class Unclear(_Kept):
    """A question about it, each option a full answer."""

    title: Question
    options: Annotated[tuple[ReadingChoice, ...], Field(min_length=2, max_length=4)]
    answered: bool = False


class Said(_Kept):
    """Where it was said, for what a source gone through led to (features §5b)."""

    segment_id: UUID
    # Who said it, and where: "Ada, in the emails The move". Whose claim a fact is
    by: Annotated[str, StringConstraints(max_length=300)]


class Reading(_Kept):
    # The words it comes from
    said: str
    what: What
    title: Name
    notes: Body = ""
    owner: Owner = Owner.YOU
    project_id: UUID | None = None
    new_project: Name | None = None
    label_ids: tuple[UUID, ...] = ()
    due: Day | None = None
    for_this_week: bool = False
    estimate_min: Estimate | None = None
    mode: Mode | None = None
    at_home: bool = False
    address: Address | None = None
    place_id: UUID | None = None
    window_ids: tuple[UUID, ...] = ()
    # Who it is with, among the people you know, and whether it needs to reach them
    person_ids: tuple[UUID, ...] = ()
    reach_people: bool = False
    wait: ReadingWait | None = None
    # The open item it is, or that a note is about
    same_as: UUID | None = None
    questions: tuple[Unclear, ...] = ()
    # The area of life it is in, when none of your labels fits it
    area: LabelName | None = None
    # Clearly several sessions of work: it is split once it is added
    several_sessions: bool = False
    # None: from a capture of its own words
    source: Said | None = None
    # Something to know that belongs in the brain, as a claim; it is a `note` that makes no item
    fact: bool = False
    # Nobody asked for it, but Jess could do some work about it: offered, never proposed as a task to keep
    offer: bool = False
    # The fields you gave since, by an answer or a change: they win over what is there
    yours: tuple[str, ...] = ()

    @property
    def is_apart(self) -> bool:
        """You said that it is another one than any there is."""
        return "same_as" in self.yours and self.same_as is None

    @property
    def is_fact(self) -> bool:
        """You may have said since that it is a task."""
        return self.fact and self.what is What.NOTE

    @property
    def kind(self) -> str:
        """What is counted of your answers (D134). `offer`: work for Jess, whose answers count by the kind of work."""
        if self.is_fact:
            return "fact"
        if self.source is None or self.what is What.NOTHING:
            return self.what
        if self.offer:
            return "offer"
        return self.what if self.same_as is None else "update"

    @property
    def is_clear(self) -> bool:
        return all(each.answered for each in self.questions)

    def changed(self, changes: Changes) -> Self:
        given = {name: getattr(changes, name) for name in changes.model_fields_set}
        given = {name: value for name, value in given.items() if value is not None or name in _MAY_BE_NONE}
        # One project: the last one said
        if given.get("project_id"):
            given["new_project"] = None
        elif given.get("new_project"):
            given["project_id"] = None
        yours = tuple(sorted({*self.yours, *given}))
        return self.model_copy(update={**given, "yours": yours})

    def answered(self, number: int, option: int, *, in_your_project: bool = False) -> Self:
        """`in_your_project`: you typed one, which no option of Jess's changes. Its title is Jess's words too."""
        asked = self.questions[number]
        questions = list(self.questions)
        questions[number] = asked.model_copy(update={"answered": True})
        after = self.changed(asked.options[option].changes)
        not_yours = {"title", *(PROJECT if in_your_project else ())} - set(self.yours)
        yours = tuple(each for each in after.yours if each not in not_yours)
        return after.model_copy(update={"questions": tuple(questions), "yours": yours})

    def settled(self) -> Self:
        """With nothing left to ask."""
        return self.model_copy(update={"questions": ()})

    def never_jess(self) -> Self:
        """Yours, whatever an option says: someone else's words never give Jess work."""
        questions = tuple(
            asked.model_copy(update={"options": tuple(each.never_jess() for each in asked.options)})
            for asked in self.questions
        )
        return self.model_copy(update={"owner": Owner.YOU, "questions": questions})

    def kept(self) -> dict[str, Any]:
        """As stored: only what was given, as a field an option leaves out isn't one it empties."""
        return self.model_dump(mode="json", exclude_unset=True)


PROJECT = frozenset({"project_id", "new_project"})

_MAY_BE_NONE = frozenset({"project_id", "new_project", "due", "estimate_min", "mode", "same_as"})


def _headline(text: str) -> str:
    line = " ".join(text.strip().splitlines()[0].split())
    return line if len(line) <= _TITLE else line[: _TITLE - 1].rstrip() + "…"


def note_of(text: str, about: UUID) -> Reading:
    title = _headline(text)
    notes = "" if text.strip() == title else text
    return Reading(said=text, what=What.NOTE, title=title, notes=notes, same_as=about)


def as_it_is(text: str) -> Reading:
    """Your words, kept as they are, for when no model could read them: you say what they are."""
    title = _headline(text)
    options = (
        ReadingChoice(label="A task", changes=Changes(what=What.TASK)),
        ReadingChoice(label="Something for later", changes=Changes(what=What.SOMEDAY)),
        ReadingChoice(label="Nothing, drop it", changes=Changes(what=What.NOTHING)),
    )
    asked = Unclear(title="I couldn't sort this. What is it?", options=options)
    return Reading(
        said=text, what=What.TASK, title=title, notes="" if text.strip() == title else text, questions=(asked,)
    )


_TITLE = 200
