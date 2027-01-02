"""
What the reader says of a part of jobs, scripts and skills (tech §4.2, §4.8), and what code makes of it.

Its words are someone else's. Code acts on the typed fields: a name code can check, a time, the tools it may need.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field

from jess.commands.importing.becoming import NewThing, Outcome, Why, left_out
from jess.commands.importing.work import (
    MOST_PARTS,
    WRITTEN,
    Does,
    ImportedPart,
    ImportedSchedule,
    ReminderBecomes,
    RoutineBecomes,
    ScriptBecomes,
    SkillBecomes,
    WorkBecomes,
)
from jess.commands.items.common import Body, Title
from jess.commands.mail_sorting.reading import storable
from jess.commands.routines.spec import Name, OwnPart, ScriptName, ScriptPart, SkillName

_Numbers = Annotated[list[Annotated[int, Field(ge=0)]], Field(min_length=1, max_length=40)]
_TOLD, _WHY = 20, 500


class _Said(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The numbers of the texts it is about
    of: _Numbers
    does: Does
    why: Why


class NothingSaid(_Said):
    becomes: Literal["nothing"]


class ScriptSaid(_Said):
    becomes: Literal["script"]
    name: ScriptName
    tools: Annotated[list[str], Field(max_length=8)] = []


class SkillSaid(_Said):
    becomes: Literal["skill"]
    name: SkillName


class RoutineSaid(_Said):
    becomes: Literal["routine"]
    name: Name
    schedule: ImportedSchedule
    parts: Annotated[list[ImportedPart], Field(min_length=1, max_length=MOST_PARTS)]


class ReminderSaid(_Said):
    becomes: Literal["reminder"]
    title: Annotated[Title, BeforeValidator(storable)]
    notes: Annotated[Body, BeforeValidator(storable)] = ""
    at: AwareDatetime


type ThingSaid = Annotated[
    NothingSaid | ScriptSaid | SkillSaid | RoutineSaid | ReminderSaid, Field(discriminator="becomes")
]


class WorkSaid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    things: Annotated[list[ThingSaid], Field(min_length=1, max_length=100)]


@dataclass(frozen=True)
class Has:
    """What Jess has now, by kind and name, and which of its tools a script may name."""

    library: frozenset[tuple[str, str]]
    tools: frozenset[str]
    # Of a text that became a script or a skill in an earlier import: that one, by the number of the text
    became: Mapping[int, tuple[str, str]]


def work_problem(said: WorkSaid, numbers: Collection[int], has: Has) -> str | None:
    """What doesn't hold of it, all at once: it is asked again once only."""
    wrong = [*_unsaid(said, numbers), *_named_wrong(said, has)]
    return "\n".join(wrong[:_TOLD]) or None


def _unsaid(said: WorkSaid, numbers: Collection[int]) -> list[str]:
    told = {number for each in said.things for number in each.of}
    wrong = [f"There is no text {each}" for each in sorted(told - set(numbers))]
    if missing := sorted(set(numbers) - told):
        wrong.append(f"Say what becomes of each text, nothing included: {', '.join(map(str, missing[:_TOLD]))}")
    return wrong


def _named_wrong(said: WorkSaid, has: Has) -> list[str]:
    wrong, new = list[str](), list[tuple[str, str]]()
    for each in said.things:
        if not isinstance(each, ScriptSaid | SkillSaid):
            continue
        named = (each.becomes, each.name)
        if named in new:
            wrong.append(f"Two are named {each.name}")
        if named in has.library and named not in {has.became.get(number) for number in each.of}:
            wrong.append(f"There is a {each.becomes} named {each.name} already: use it, or give this one another name")
        new.append(named)
        if isinstance(each, ScriptSaid) and (unknown := set(each.tools) - has.tools):
            wrong.append(f"No tool is named {', '.join(sorted(unknown))}")
    for each in said.things:
        if isinstance(each, RoutineSaid):
            named = {
                (part.type, part.script if isinstance(part, ScriptPart) else part.skill)
                for part in each.parts
                if not isinstance(part, OwnPart)
            }
            gone = sorted(named - {*new, *has.library})
            wrong += [f'The routine "{each.name}" names the {kind} {name}, which isn\'t there' for kind, name in gone]
    return wrong


def work_as_things(said: WorkSaid, pieces: Mapping[int, UUID], has: Has, now: datetime) -> list[NewThing]:
    """What is made comes before what isn't, and scripts and skills before the routine that uses them."""
    found = list[NewThing]()
    for each in said.things:
        piece_ids = tuple(dict.fromkeys(pieces[number] for number in each.of))
        if isinstance(each, ReminderSaid) and each.at <= now:
            found.append(left_out(piece_ids, _together(each.does, "It was to run once, and that time has passed")))
        elif (becomes := _becomes(each, has)) is None:
            found.append(left_out(piece_ids, _together(each.does, each.why)))
        else:
            found.append(NewThing(piece_ids=piece_ids, becomes=becomes, why=each.why, outcome=Outcome.PROPOSED))
    return sorted(found, key=lambda each: (each.becomes is None, not isinstance(each.becomes, WRITTEN)))


def _together(does: str, why: str) -> str:
    return f"{does.rstrip('.')}. {why}"[:_WHY]


def _becomes(said: ThingSaid, has: Has) -> WorkBecomes | None:
    if isinstance(said, ScriptSaid):
        # A name it had already is the one it became: `work_problem` lets no other through
        update = ("script", said.name) in has.library
        return ScriptBecomes(name=said.name, does=said.does, tools=tuple(said.tools), update=update)
    if isinstance(said, SkillSaid):
        return SkillBecomes(name=said.name, does=said.does, update=("skill", said.name) in has.library)
    if isinstance(said, RoutineSaid):
        return RoutineBecomes(name=said.name, does=said.does, schedule=said.schedule, parts=tuple(said.parts))
    if isinstance(said, ReminderSaid):
        return ReminderBecomes(title=said.title, notes=said.notes, at=said.at)
    return None
