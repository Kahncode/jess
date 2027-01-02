"""A capture as the API shows it, and reading them."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Priority
from jess.commands.layer import NotFoundError
from jess.db.capture_models import Capture
from jess.db.models import ChangeSet

MOST_LISTED = 500


class Source(StrEnum):
    TYPED = "typed"
    VOICE = "voice"
    PASTED = "pasted"
    PICTURE = "picture"
    SHARED = "shared"
    # A thread of emails, sorted by the mail's routine: no device adds one
    MAIL = "mail"
    # A file of any kind, which becomes a source of its own (`jess.commands.sources`)
    FILE = "file"
    # The notes of a meeting, found after it (`jess.commands.after_meetings`): no device adds one
    MEETING = "meeting"


# Your own words. All else is outside material, a new source too until it is declared here (tech §1.3)
OWN_WORDS = frozenset({Source.TYPED, Source.VOICE})


class CaptureState(StrEnum):
    # A recording, to be transcribed
    WAITING = "waiting"
    # It couldn't be, for now: `failure` says why, and `next_try_at` when it goes again by itself
    FAILED = "failed"
    # Its text waits for you, who asked to read it first
    TO_READ = "to_read"
    # Jess has it, and will sort it. With a `failure`, it couldn't for now
    TO_SORT = "to_sort"
    SORTED = "sorted"
    # You took back what sorting it did: never stored
    UNDONE = "undone"


class Outcome(StrEnum):
    """What became of one thing found in a capture. Stored: never rename one."""

    ADDED = "added"
    # It was there already, or is a note on something that was
    MATCHED = "matched"
    # Not clear: its item isn't planned until you answer
    ASKED = "asked"
    # From outside: nothing is added until you say so
    PROPOSED = "proposed"
    SKIPPED = "skipped"
    # There is nothing to do or to keep
    NOTHING = "nothing"
    # No model could read it: your words, as they were
    UNSORTED = "unsorted"
    # A fact, kept in the brain: it has no item
    REMEMBERED = "remembered"
    # Work Jess could do about it, of a source: it has a card of its own, if any
    OFFERED = "offered"


class CaptureView(BaseModel):
    id: UUID
    source: Source
    outside: bool
    state: CaptureState
    text: str | None
    # The type of its recording or picture, while Jess keeps it
    media_type: str | None
    read_first: bool
    space_id: UUID | None
    project_id: UUID | None
    priority: Priority | None
    label_ids: list[UUID]
    # The task a typed line became
    item_id: UUID | None
    # What a file you added became, until you delete it
    source_id: UUID | None
    # A code, and the same in words
    failure: str | None
    why: str | None
    # None with a failure: only Try now tries again
    next_try_at: datetime | None
    created_at: datetime


class CaptureNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such capture")


def view(capture: Capture) -> CaptureView:
    return CaptureView.model_validate(capture, from_attributes=True)


async def find_capture(session: AsyncSession, capture_id: UUID, *, lock: bool = False) -> Capture | None:
    query = select(Capture).where(Capture.id == capture_id).execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def get_capture(session: AsyncSession, capture_id: UUID, *, lock: bool = False) -> Capture:
    if (capture := await find_capture(session, capture_id, lock=lock)) is None:
        raise CaptureNotFoundError
    return capture


def undone() -> Any:  # noqa: ANN401 - a condition
    return exists().where(ChangeSet.undoes == Capture.change_set_id)


async def read_capture(session: AsyncSession, capture_id: UUID) -> CaptureView:
    """The capture as it is now, `undone` once what sorting it did was taken back."""
    found = view(await get_capture(session, capture_id))
    taken_back = (await session.execute(select(undone()).where(Capture.id == capture_id))).scalar_one()
    return found.model_copy(update={"state": CaptureState.UNDONE}) if taken_back and _is_sorted(found) else found


async def list_captures(session: AsyncSession) -> list[CaptureView]:
    """Those not sorted, or not any more, the newest first."""
    query = select(Capture, undone()).where((Capture.state != CaptureState.SORTED) | undone())
    query = query.order_by(Capture.created_at.desc(), Capture.id.desc()).limit(MOST_LISTED)
    rows = [(view(capture), taken_back) for capture, taken_back in await session.execute(query)]
    return [
        each.model_copy(update={"state": CaptureState.UNDONE}) if taken_back and _is_sorted(each) else each
        for each, taken_back in rows
    ]


def _is_sorted(capture: CaptureView) -> bool:
    return capture.state is CaptureState.SORTED
