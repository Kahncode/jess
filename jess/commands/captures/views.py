"""A capture as the API shows it, and reading them."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Priority
from jess.commands.layer import NotFoundError
from jess.db.capture_models import Capture

MOST_LISTED = 500


class Source(StrEnum):
    TYPED = "typed"
    VOICE = "voice"
    PASTED = "pasted"
    PICTURE = "picture"
    SHARED = "shared"


# Your own words. All else is outside material, a new source too until it is declared here (tech §1.3)
OWN_WORDS = frozenset({Source.TYPED, Source.VOICE})


class CaptureState(StrEnum):
    # A recording, to be transcribed
    WAITING = "waiting"
    # It couldn't be, for now: `failure` says why, and `next_try_at` when it goes again by itself
    FAILED = "failed"
    # Its text waits for you, who asked to read it first
    TO_READ = "to_read"
    # Jess has it, and will sort it
    TO_SORT = "to_sort"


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


async def list_captures(session: AsyncSession) -> list[CaptureView]:
    """Those not sorted yet, the newest first."""
    query = select(Capture).order_by(Capture.created_at.desc(), Capture.id.desc()).limit(MOST_LISTED)
    return [view(capture) for capture in (await session.execute(query)).scalars()]
