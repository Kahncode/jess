"""
The parts Jess builds in (tech §3.13): each a query, with typed settings, that gives typed rows or nothing.

    register_part(PartKind("plan.today", "Your day", NoSettings, rows))

Register each once, at import, from a module `jess.commands` imports. Its name is stored: never rename it.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.routines.schedule import StartsOn


class NoSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RowLink(BaseModel):
    """What a row opens."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    to: Literal["item", "event", "decision", "email", "chat", "page"]
    # Its id, or the path of a page
    id: str


class PartRow(BaseModel):
    """One thing a part shows, whole without any model."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    text: str
    # Someone else may have written some of its words, such as an email's subject. No default: each part says so
    untrusted: bool
    # What `at` or `on` is, or what else there is to say of it: "Next: Call the bank"
    note: str | None = None
    at: datetime | None = None
    ends_at: datetime | None = None
    # A day with no time
    on: date | None = None
    due: date | None = None
    # The days it was seen on, when it is about several
    days: tuple[date, ...] = ()
    link: RowLink | None = None
    # The change set that Undo takes back
    undo: UUID | None = None
    # How long the task took: quicker, about right or longer (`POST /api/items/{id}/took`)
    asks: Literal["took"] | None = None


@dataclass(frozen=True)
class Moment:
    """What a part that goes on from the last time is told of its run."""

    now: datetime
    # When the routine ran before. None: never
    since: datetime | None
    # What started this run, by its keys (`jess.commands.routines.events`)
    events: tuple[str, ...] = ()
    # What it starts on, when that is something that happens
    starts_on: StartsOn | None = None


async def no_rows(_: AsyncSession, __: BaseModel, ___: datetime) -> Sequence[PartRow]:
    """For a kind with `of_run`."""
    return []


@dataclass(frozen=True)
class PartKind[S: BaseModel]:
    name: str
    # As the app and the routine show it
    label: str
    settings: type[S]
    # The moment is the run's. Nothing to say: no row, and the part isn't shown
    rows: Callable[[AsyncSession, S, datetime], Awaitable[Sequence[PartRow]]]
    # What it shows, in a few words, on the routine's page: "Your objectives, and what came of each"
    about: str = ""
    # What its rows that open something are, for one and for more, in the line that says the routine is there: "slipped"
    counted: tuple[str, str] | None = None
    # Said in a sentence of its own: "One question."
    apart: bool = False
    # It leaves out what an earlier part showed
    only_new: bool = False
    # In the place of `rows`, for one that does something of its own each time
    of_run: Callable[[AsyncSession, S, Moment], Awaitable[Sequence[PartRow]]] | None = None
    # Queues a run of its own that words its rows, with no tools; `tainted`: some are someone else's words. It is then in
    # no other run's words, and is never why a routine says it is there
    worded_by: Callable[[AsyncSession, bool], Awaitable[UUID]] | None = None


PART_KINDS: dict[str, PartKind[Any]] = {}


class UnknownPartError(CommandError):
    status = 422
    code = "unknown_part"

    def __init__(self, kind: str) -> None:
        super().__init__(f"There is no part named {kind}")


def register_part[S: BaseModel](kind: PartKind[S]) -> PartKind[S]:
    if PART_KINDS.setdefault(kind.name, kind) is not kind:
        msg = f"Two parts are named {kind.name}"
        raise ValueError(msg)
    return kind


def part_kind(name: str) -> PartKind[Any]:
    if (kind := PART_KINDS.get(name)) is None:
        raise UnknownPartError(name)
    return kind
