"""
The parts Jess builds in (tech §3.13): each a query, with typed settings, that gives typed rows or nothing.

    register_part(PartKind("plan.today", "Your day", NoSettings, rows))

Register each once, at import, from a module `jess.commands` imports. Its name is stored: never rename it.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError


class NoSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RowLink(BaseModel):
    """What a row opens."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    to: Literal["item", "event", "decision", "chat", "page"]
    # Its id, or the path of a page
    id: str


class PartRow(BaseModel):
    """One thing a part shows, whole without any model."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    text: str
    # Someone else may have written some of its words, such as an email's subject. No default: each part says so
    untrusted: bool
    at: datetime | None = None
    link: RowLink | None = None


@dataclass(frozen=True)
class PartKind[S: BaseModel]:
    name: str
    # As the app and the ritual show it
    label: str
    settings: type[S]
    # The moment is the run's. Nothing to say: no row, and the part isn't shown
    rows: Callable[[AsyncSession, S, datetime], Awaitable[Sequence[PartRow]]]
    # What it shows, in a few words, on the ritual's page: "Your objectives, and what came of each"
    about: str = ""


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
