"""
Whose words each part of an answer holds (tech §1.3): declared here, for every type a tool answers with.

A type that isn't declared, and the whole answer of a tool that doesn't say what it answers, is someone else's words:
marked, checked, and tainting whoever reads it. In a declared type, each text counts as words but those in `codes`.
"""

import types
from dataclasses import dataclass
from enum import Enum, StrEnum
from functools import cache
from typing import Annotated, Any, Literal, TypeAliasType, Union, get_args, get_origin
from uuid import UUID

from pydantic import BaseModel

from jess.commands.calendars.syncing import UnreadCalendar
from jess.commands.calendars.views import BlockView, CalendarEventView, CalendarHealth
from jess.commands.calendars.writes import LeftEvent
from jess.commands.item_work.views import JessAtWork, JessMade
from jess.commands.items.at_work import AgentAtWork
from jess.commands.items.common import ItemRef, ItemView
from jess.commands.items.labels import LabelListed, LabelView
from jess.commands.items.lists import ItemSummary, OpenWait
from jess.commands.items.log import EventView
from jess.commands.items.next_step import Step, StepWait
from jess.commands.items.read import ItemDetail, LinkedItem, WaitView
from jess.commands.places.views import PlaceView
from jess.commands.planning.days import DayWindow
from jess.commands.planning.result import (
    ChangedInGoogle,
    DidNotFit,
    PinnedOnSomething,
    PlannedBlock,
    Refusal,
    RemovedBlock,
    UnansweredRule,
    WentOver,
)
from jess.commands.routines.found import FoundPart
from jess.commands.routines.kinds import PartRow, RowLink
from jess.commands.scheduling.kinds import OwnWordsRule
from jess.commands.scheduling.parts import NamedPerson, ReachedPerson
from jess.commands.scheduling.scope import ScopeView
from jess.commands.series.views import SeriesView
from jess.commands.settings import SettingsView
from jess.commands.spaces import SpaceListed
from jess.commands.time_off.off import Off


class Whose(StrEnum):
    # Yours, or words code wrote
    YOURS = "yours"
    # The item's it names in `id` or `item_id`: outside once anyone else may have written in it
    ITEM = "item"
    # Its own name, a label's, a person's or a company's: outside once a tainted run wrote it
    NAME = "name"
    # Its own `untrusted` says so
    ROW = "row"
    # Those of what it is part of
    PART = "part"
    # Always someone else's, or nobody can tell
    OUTSIDE = "outside"
    # The web's: someone else's too, by the page it names in `address`. No card ever asks about one (D180)
    WEB = "web"


@dataclass(frozen=True)
class Declared:
    whose: Whose
    # Its texts that are no words: a state, an address of a page
    codes: frozenset[str] = frozenset()


_ITEM, _YOURS = Declared(Whose.ITEM), Declared(Whose.YOURS)
_FACETS = Declared(Whose.ITEM, frozenset({"state"}))


class Quoted(BaseModel):
    """What a refusal says that quotes an item."""

    item_id: UUID
    said: dict[str, Any]


DECLARED: dict[type[BaseModel], Declared] = {
    ItemView: _FACETS,
    ItemDetail: _FACETS,
    ItemSummary: _FACETS,
    ItemRef: _ITEM,
    Step: _ITEM,
    StepWait: _ITEM,
    LinkedItem: _ITEM,
    Quoted: _ITEM,
    WaitView: Declared(Whose.PART),
    OpenWait: Declared(Whose.PART),
    EventView: Declared(Whose.PART),
    AgentAtWork: Declared(Whose.PART),
    JessAtWork: Declared(Whose.PART),
    JessMade: Declared(Whose.PART),
    BlockView: _ITEM,
    PlannedBlock: _ITEM,
    RemovedBlock: _ITEM,
    ChangedInGoogle: _ITEM,
    DidNotFit: _ITEM,
    WentOver: _ITEM,
    PinnedOnSomething: _ITEM,
    SeriesView: _YOURS,
    CalendarEventView: Declared(Whose.ROW, frozenset({"link"})),
    PlaceView: Declared(Whose.ROW),
    PartRow: Declared(Whose.ROW),
    FoundPart: Declared(Whose.ROW, frozenset({"part"})),
    RowLink: Declared(Whose.PART, frozenset({"id"})),
    # The name of a calendar shared with you is its owner's
    CalendarHealth: Declared(Whose.ROW, frozenset({"color"})),
    UnreadCalendar: Declared(Whose.OUTSIDE),
    LeftEvent: Declared(Whose.OUTSIDE, frozenset({"calendar_id", "event_id", "was"})),
    Refusal: _YOURS,
    # Words you wrote in a chat, which the tool that asked for your yes looked for there
    UnansweredRule: _YOURS,
    OwnWordsRule: Declared(Whose.YOURS, frozenset({"script", "version"})),
    LabelView: Declared(Whose.NAME),
    LabelListed: Declared(Whose.NAME),
    SpaceListed: _YOURS,
    DayWindow: _YOURS,
    # Its title may be a shared calendar's; the space is yours
    Off: Declared(Whose.OUTSIDE, frozenset({"space"})),
    ScopeView: _ITEM,
    SettingsView: _YOURS,
    # Their names are those of your pages, which a run may have made
    NamedPerson: Declared(Whose.NAME),
    ReachedPerson: Declared(Whose.NAME, frozenset({"time_zone"})),
}


def declare(kind: type[BaseModel], whose: Whose, *codes: str) -> None:
    """For a type a tool defines for its own answer."""
    DECLARED[kind] = Declared(whose, frozenset(codes))


def _parts(annotation: Any) -> tuple[Any, ...]:  # noqa: ANN401 - any annotation
    """What it is made of; itself alone when it is of nothing else."""
    if isinstance(annotation, TypeAliasType):
        return _parts(annotation.__value__)
    origin = get_origin(annotation)
    if origin is Literal:
        return ()
    if isinstance(origin, TypeAliasType):
        return _parts(origin.__value__)
    if origin is Annotated:
        return _parts(get_args(annotation)[0])
    if origin in {Union, types.UnionType} or origin is not None:
        return tuple(part for each in get_args(annotation) for part in _parts(each))
    return (annotation,)


def _is_text(part: Any) -> bool:  # noqa: ANN401 - as above
    return part in {Any, object} or (isinstance(part, type) and issubclass(part, str) and not issubclass(part, Enum))


@cache
def words_of(kind: type[BaseModel]) -> frozenset[str]:
    """The fields that may hold words."""
    codes = DECLARED[kind].codes if kind in DECLARED else frozenset()
    fields = kind.model_fields.items()
    texts = {name for name, each in fields if any(_is_text(part) for part in _parts(each.annotation))}
    return frozenset(texts - codes)


def undeclared(answer: type[BaseModel]) -> set[type[BaseModel]]:
    """The types with words an answer can hold that nothing here says whose they are."""
    seen: set[type[BaseModel]] = set()
    left = [answer]
    while left:
        kind = left.pop()
        if kind in seen:
            continue
        seen.add(kind)
        parts = [part for each in kind.model_fields.values() for part in _parts(each.annotation)]
        left += [part for part in parts if isinstance(part, type) and issubclass(part, BaseModel)]
    return {kind for kind in seen if kind not in DECLARED and words_of(kind)}
