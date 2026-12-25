"""
How Jess read one thing of a capture: typed, with the ids it stands for, so that code can carry it out as it is.

Kept with the thing (`capture_things.reading`): a yes carries out a proposal, and an answer completes what was unclear.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.decisions.templates import PlainText
from jess.commands.decisions.templates import Title as Question
from jess.commands.items.common import Body, Estimate, Mode, Owner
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
    # The task it is; null: it is another one
    same_as: UUID | None = None


class ReadingChoice(_Kept):
    label: PlainText
    changes: Changes


class Unclear(_Kept):
    """A question about it, each option a full answer."""

    title: Question
    options: Annotated[tuple[ReadingChoice, ...], Field(min_length=2, max_length=4)]
    answered: bool = False


class ReadingWait(_Kept):
    who: Who
    what: WaitedFor
    chase_on: Day | None = None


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
    wait: ReadingWait | None = None
    # The open item it is, or that a note is about
    same_as: UUID | None = None
    questions: tuple[Unclear, ...] = ()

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
        return self.model_copy(update=given)

    def answered(self, number: int, option: int) -> Self:
        asked = self.questions[number]
        questions = list(self.questions)
        questions[number] = asked.model_copy(update={"answered": True})
        return self.changed(asked.options[option].changes).model_copy(update={"questions": tuple(questions)})

    def settled(self) -> Self:
        """With nothing left to ask."""
        return self.model_copy(update={"questions": ()})


_MAY_BE_NONE = frozenset({"project_id", "new_project", "due", "estimate_min", "mode", "same_as"})


def as_it_is(text: str) -> Reading:
    """Your words, kept as they are, for when no model could read them: you say what they are."""
    line = " ".join(text.strip().splitlines()[0].split())
    title = line if len(line) <= _TITLE else line[: _TITLE - 1].rstrip() + "…"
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
