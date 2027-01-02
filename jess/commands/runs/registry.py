"""
Routines, as code registers them: a name, the script it runs, and how its next time is computed (tech §3.1).

A routine registered here is off until a test-fire of it worked (`jess.commands.runs.routines`): only then is it in
the database, with its wake. Register each routine once, at import, from a module the worker imports (`jess.commands`).

Routines made of parts, yours to change, are rows: `register_kept` says where they are read. Look one up with
`routine_named`, which finds both.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import ChoosePayload
from jess.commands.runs.late import ALWAYS, LateLimit
from jess.db.time_models import ROUTINE_NAME, ROUTINE_NAME_LENGTH

RoutineName = Annotated[str, StringConstraints(pattern=ROUTINE_NAME, max_length=ROUTINE_NAME_LENGTH)]
_NAME = TypeAdapter(RoutineName)


class RunResult(StrEnum):
    """How a run ended (features §8): typed, never a string a model wrote."""

    # Something to show you
    DELIVER = "deliver"
    # It ran, and there is nothing to say
    SILENT = "silent"
    # It moved something forward
    PROGRESS = "progress"
    FAILED = "failed"
    NEEDS_YOU = "needs_you"


class Outcome(BaseModel):
    """What a script returns: its result, and its output, kept with the run."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    result: RunResult
    output: str = ""


# A script runs in its run's transaction: its writes commit with its result, or not at all
type Script = Callable[[AsyncSession], Awaitable[Outcome]]
# The routine's next time after a moment, later than it; None: it has no next time
type NextTime = Callable[[datetime], datetime | None]


@dataclass(frozen=True)
class Need:
    """Something a routine needs to run, checked before it runs (preflight): a key, a connection."""

    # In plain words, as the blocked card says it: "the Gmail connection"
    what: str
    present: Callable[[AsyncSession], Awaitable[bool]]
    # The connection it is, as the vault names it: a routine that failed because of an account offers to reconnect it
    connection: str | None = None


@dataclass(frozen=True)
class Source:
    """
    Something a routine reads, with its change marker: a value that changes whenever what it holds does.

    A condition's saved state, the changes of the calendars it reads (`jess.commands.calendars.markers`), later a Gmail
    history id (M10). `marker` returns None when the source can't tell: the routine then always runs.
    """

    name: str
    marker: Callable[[AsyncSession], Awaitable[str | None]]


@dataclass(frozen=True)
class Failing:
    """A routine that keeps failing: since when, and what its last failed run says."""

    # `twice`: the first card; `again`: after Try it now; `lasting`: once a day since
    how: Literal["twice", "again", "lasting"]
    since: datetime
    output: str


type FailureCard = Callable[[AsyncSession, Failing], Awaitable[ChoosePayload]]


@dataclass(frozen=True)
class Routine:
    name: str
    # What it is, in plain words, as its cards say it: "the invoice check"
    label: str
    script: Script
    next_time: NextTime
    # Checked before each run: one missing blocks it
    needs: tuple[Need, ...] = ()
    # What it reads: when each has a marker, all unchanged since a run that worked, the run is skipped
    sources: tuple[Source, ...] = ()
    # How long after its time it's still useful, when Jess was offline then (tech §3.4): past it, it is missed
    late_limit: LateLimit = ALWAYS
    # Its run calls a model (from M6): after a restart, it starts only once the worker has been up a while
    calls_model: bool = False
    # Its failure card in its own words. All its failures are then one problem, whatever each says: one card for them all
    failure_card: FailureCard | None = None
    # One of your check-ins, by its title: what can wait does until then, and it may notify you when it has something to
    # tell (tech §3.12)
    check_in: str | None = None
    # The check-in's notification says its run's output, "Two done, three slipped.", rather than that it is there. Words
    # of code alone: nothing of what it read
    tells_output: bool = False
    # Whether it should start a little later, for what it would tell is still being worked out: a few minutes at most
    holds_back: Callable[[AsyncSession, datetime], Awaitable[bool]] | None = None
    # It has nothing to do as it is, as one made of parts with every part off: it has no next time, and isn't run now
    empty: bool = False
    # What it needs isn't there yet, as a script that is still written: it can't be tried, so it can't be turned on
    lacks: tuple[str, ...] = ()
    # What comes of a try that worked, given its run. None: it turns the routine on
    after_try: Callable[[AsyncSession, UUID], Awaitable[None]] | None = None


ROUTINES: dict[str, Routine] = {}


@dataclass(frozen=True)
class Kept:
    """Routines kept in the database, under names of one prefix: read each time, as you may change them."""

    prefix: str
    read: Callable[[AsyncSession], Awaitable[Mapping[str, Routine]]]
    # What one that is no longer there is called
    gone: str


_KEPT: dict[str, Kept] = {}


def register_kept(kept: Kept) -> None:
    _KEPT[kept.prefix] = kept


def _kept(name: str) -> Kept | None:
    return next((each for each in _KEPT.values() if name.startswith(each.prefix)), None)


async def routine_named(session: AsyncSession, name: str) -> Routine | None:
    if (routine := ROUTINES.get(name)) is not None or (kept := _kept(name)) is None:
        return routine
    return (await kept.read(session)).get(name)


async def every_routine(session: AsyncSession) -> dict[str, Routine]:
    found = dict(ROUTINES)
    for kept in _KEPT.values():
        found |= await kept.read(session)
    return found


async def label_of(session: AsyncSession, name: str) -> str:
    """What it is, in plain words, as its cards say it: "the invoice check"."""
    if (routine := await routine_named(session, name)) is not None:
        return routine.label
    kept = _kept(name)
    return name if kept is None else kept.gone


class RoutineNameError(ValueError):
    pass


def register_routine(routine: Routine) -> Routine:
    """Register a routine under its name, stored with its runs: never rename it. Registering it again is harmless."""
    try:
        _NAME.validate_python(routine.name)
    except ValidationError as error:
        msg = f"{routine.name!r} is not a routine's name: lowercase words joined by dots"
        raise RoutineNameError(msg) from error
    registered = ROUTINES.setdefault(routine.name, routine)
    if registered is not routine:
        msg = f"Two routines are named {routine.name}"
        raise RoutineNameError(msg)
    return routine
