"""
What a model is asked about a capture, and its typed answer (features §5, tech §3.8, §4.2): one call, no tools.

Code gives it what there is, your projects, labels, windows and the open items it may speak of, each under a short name
such as `I3`, and takes back those names alone. Whatever the model isn't sure of comes with a question, or it is asked
again: code never fills in a guess.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.captures.reading import Changes, Day, Name, Reading, ReadingChoice, ReadingWait, Unclear, What
from jess.commands.decisions.templates import PlainText
from jess.commands.decisions.templates import Title as Question
from jess.commands.items.common import Estimate, Mode, Owner
from jess.commands.items.labels import LabelName
from jess.commands.items.waiting import What as WaitedFor
from jess.commands.items.waiting import Who
from jess.commands.learning.lengths import UsualLengths
from jess.commands.people.naming import linked
from jess.commands.places.commands import Address
from jess.commands.scheduling.parts import NamedPerson

Ref = Annotated[str, StringConstraints(max_length=10)]


class _Said(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sure(StrEnum):
    CLEAR = "clear"
    LIKELY = "likely"
    UNCLEAR = "unclear"


class Sureness(_Said):
    """How sure it is of each: `clear` when it was said, `likely` when anyone would read it so, else `unclear`."""

    what: Sure
    owner: Sure
    project: Sure
    labels: Sure
    due: Sure
    minutes: Sure
    place: Sure
    windows: Sure
    same_as: Sure


class WaitSaid(_Said):
    who: Who
    what: WaitedFor
    chase_on: Day | None = None


class OptionSaid(_Said):
    """A full answer, with what it changes: null leaves the rest as it was read."""

    label: PlainText
    what: What | None = None
    title: Name | None = None
    owner: Owner | None = None
    project: Ref | None = None
    new_project: Name | None = None
    due: Day | None = None
    for_this_week: bool | None = None
    minutes: Estimate | None = None
    mode: Mode | None = None
    needs_to_reach: bool | None = None
    waiting: WaitSaid | None = None
    same_as: Ref | None = None


class QuestionSaid(_Said):
    title: Question
    options: Annotated[list[OptionSaid], Field(min_length=2, max_length=4)]


class PlaceSaid(_Said):
    """Home, an address in full, or the name of a place."""

    home: bool = False
    address: Address | None = None
    name: Name | None = None


class ThingSaid(_Said):
    said: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)]
    what: What
    title: Name
    notes: Annotated[str, StringConstraints(max_length=20_000)] = ""
    owner: Owner = Owner.YOU
    project: Ref | None = None
    new_project: Name | None = None
    labels: Annotated[list[Ref], Field(max_length=10)] = []
    area: LabelName | None = None
    due: Day | None = None
    for_this_week: bool = False
    several_sessions: bool = False
    minutes: Estimate | None = None
    mode: Mode | None = None
    place: PlaceSaid | None = None
    windows: Annotated[list[Ref], Field(max_length=10)] = []
    people: Annotated[list[Name], Field(max_length=20)] = []
    needs_to_reach: bool = False
    waiting: WaitSaid | None = None
    same_as: Ref | None = None
    sure: Sureness
    questions: Annotated[list[QuestionSaid], Field(max_length=3)] = []


class Found(_Said):
    things: Annotated[list[ThingSaid], Field(max_length=100)]


@dataclass(frozen=True)
class Named:
    id: UUID
    name: str
    # Its name may be someone else's words
    outside: bool = False


@dataclass
class Known:
    """What there is, as the model is told of it, by its short names."""

    projects: dict[str, Named] = field(default_factory=dict)
    items: dict[str, Named] = field(default_factory=dict)
    labels: dict[str, Named] = field(default_factory=dict)
    windows: dict[str, Named] = field(default_factory=dict)
    # Never told to the model: their names may be someone else's words
    places: dict[str, UUID] = field(default_factory=dict)
    # Nor these: code finds who a name is, so a shared one is never settled by a guess
    people: list[NamedPerson] = field(default_factory=list)
    # Areas of life noted before that no label covers
    areas: list[str] = field(default_factory=list)
    usual: UsualLengths = field(default_factory=UsualLengths)
    # The project you set beside it, or the one that is in
    typed_project: UUID | None = None
    # When it was said, where you are
    today: date = date.min
    week_ends: date = date.min
    zone: str = "UTC"
    language: str | None = None

    def told(self, shown: Mapping[UUID, str] = MappingProxyType({})) -> str:
        """`shown`: the names from outside, as a model may read them."""
        parts = [
            f"Said on {self.today:%A} {self.today.isoformat()}, {self.zone}. This week ends on {self.week_ends}.",
            f"The user's language: {self.language}." if self.language else "",
            _listed("Projects", self.projects, shown),
            _listed("Labels", self.labels, shown),
            "Areas noted that no label covers: " + ", ".join(self.areas) if self.areas else "",
            _listed("Times of the week", self.windows),
            _listed("Tasks there are", self.items, shown),
            self._lengths(),
        ]
        return "\n\n".join(each for each in parts if each)

    def _lengths(self) -> str:
        """The usual ones, of the projects told and of none: how long, never what."""
        refs = {None: "in no project", **{each.id: f"in {ref}" for ref, each in self.projects.items()}}
        lines = [
            f"- {mode} {refs[project]}: {minutes} min"
            for (mode, project), minutes in self.usual.by_kind.items()
            if project in refs
        ]
        return "What their tasks usually take:\n" + "\n".join(lines) if lines else ""

    def minutes(self, thing: ThingSaid) -> int | None:
        """How long it takes: as they said, else what such a task usually takes them, else as the model reads it."""
        if thing.sure.minutes is Sure.UNCLEAR:
            return None
        said = thing.minutes is not None and thing.sure.minutes is Sure.CLEAR
        if said or thing.what not in {What.TASK, What.WAITING}:
            return thing.minutes
        project = self.typed_project
        if project is None:
            # In a new project, or one still to settle, there is no history to go by: not even that of no project
            if thing.sure.project is Sure.UNCLEAR or (thing.new_project and not thing.project):
                return thing.minutes
            project = self.projects[thing.project].id if thing.project else None
        return self.usual.of(thing.mode, project) or thing.minutes


def _listed(name: str, known: dict[str, Named], shown: Mapping[UUID, str] = MappingProxyType({})) -> str:
    lines = [f"- {ref}: {shown[each.id] if each.outside else each.name}" for ref, each in known.items()]
    return f"{name}:\n" + ("\n".join(lines) or "None")


def problem(found: Found, known: Known, *, whole: bool) -> str | None:
    """What is wrong with the answer, in words for the model. `whole`: your words, which can't come to nothing."""
    if whole and not found.things:
        return "Nothing was found: give at least one thing"
    wrong = [f'"{each.title}": {why}' for each in found.things for why in _wrong(each, known)]
    return "; ".join(wrong[:10]) or None


def _wrong(thing: ThingSaid, known: Known) -> Iterator[str]:
    for said in (thing, *(option for asked in thing.questions for option in asked.options)):
        if said.project is not None and said.project not in known.projects:
            yield f"no project {said.project} was given"
        if said.same_as is not None and said.same_as not in known.items | known.projects:
            yield f"no task {said.same_as} was given"
        if said.what is What.WAITING and said.waiting is None and thing.waiting is None:
            yield "say in `waiting` who the user waits on, and for what"
    if unknown := [each for each in thing.labels if each not in known.labels]:
        yield f"no label {', '.join(unknown)} was given"
    if unknown := [each for each in thing.windows if each not in known.windows]:
        yield f"no time of the week {', '.join(unknown)} was given"
    if not thing.questions and (unsure := list(_unsure(thing))):
        yield f"you aren't sure of {', '.join(unsure)}: ask a question about it"


def _unsure(thing: ThingSaid) -> Iterator[str]:
    """What must be asked: a wrong owner, label, place or time of the week is left out instead."""
    sure = thing.sure
    if thing.what is What.NOTHING:
        return
    for name in ("what", "project", "due", "minutes", "same_as"):
        if getattr(sure, name) is Sure.UNCLEAR:
            yield name
    # A new project only when it is clearly named
    if thing.new_project is not None and sure.project is Sure.LIKELY:
        yield "the new project"


def resolved(thing: ThingSaid, known: Known) -> Reading:
    """The reading, with the ids its names stand for. What is unclear is left out: its question settles it."""
    sure, place = thing.sure, thing.place if thing.sure.place is not Sure.UNCLEAR else None
    project_clear = sure.project is not Sure.UNCLEAR
    items = known.items | known.projects
    return Reading(
        said=thing.said,
        what=thing.what,
        title=thing.title,
        notes=thing.notes.replace("\0", ""),
        # Jess's, or together, only when you said so
        owner=thing.owner if sure.owner is Sure.CLEAR else Owner.YOU,
        project_id=known.projects[thing.project].id if thing.project and project_clear else None,
        new_project=thing.new_project if not thing.project and sure.project is Sure.CLEAR else None,
        label_ids=tuple(known.labels[each].id for each in thing.labels) if sure.labels is not Sure.UNCLEAR else (),
        due=thing.due if sure.due is not Sure.UNCLEAR else None,
        for_this_week=thing.for_this_week,
        estimate_min=known.minutes(thing),
        mode=thing.mode,
        at_home=place is not None and place.home,
        address=place.address if place else None,
        place_id=known.places.get(_name(place.name)) if place and place.name else None,
        window_ids=tuple(known.windows[each].id for each in thing.windows) if sure.windows is not Sure.UNCLEAR else (),
        person_ids=tuple(linked(thing.people, known.people)[0]),
        reach_people=thing.needs_to_reach,
        wait=ReadingWait(**thing.waiting.model_dump()) if thing.waiting else None,
        same_as=items[thing.same_as].id if thing.same_as and sure.same_as is not Sure.UNCLEAR else None,
        questions=tuple(_unclear(each, known) for each in thing.questions),
        area=thing.area if not thing.labels else None,
        several_sessions=thing.several_sessions,
    )


def _unclear(asked: QuestionSaid, known: Known) -> Unclear:
    # Asked whether it is one there already: an option that names none says it is another
    whether_same = any(each.same_as is not None for each in asked.options)
    options = tuple(_choice(each, known, whether_same=whether_same) for each in asked.options)
    return Unclear(title=asked.title, options=options)


# Of an option: its label, and what a reading has under another name
_OTHERWISE_NAMED = {"label", "project", "minutes", "needs_to_reach", "waiting", "same_as"}


def _choice(option: OptionSaid, known: Known, *, whether_same: bool) -> ReadingChoice:
    given = option.model_dump(exclude_none=True, exclude=_OTHERWISE_NAMED)
    if option.project is not None:
        given["project_id"] = known.projects[option.project].id
    if option.minutes is not None:
        given["estimate_min"] = option.minutes
    if option.needs_to_reach is not None:
        given["reach_people"] = option.needs_to_reach
    if option.waiting is not None:
        given["wait"] = ReadingWait(**option.waiting.model_dump())
    if whether_same:
        given["same_as"] = (known.items | known.projects)[option.same_as].id if option.same_as else None
    return ReadingChoice(label=option.label, changes=Changes(**given))


def _name(name: str) -> str:
    return " ".join(name.casefold().split())
