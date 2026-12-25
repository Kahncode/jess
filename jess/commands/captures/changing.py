"""What you do with a capture before it is sorted: send the text you read first, try now, delete."""

from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.transcribing import tidy, transcribe
from jess.commands.captures.views import CaptureState, CaptureView, get_capture, view
from jess.commands.layer import Actor, CommandError, record_entry
from jess.db.capture_models import Capture
from jess.jobs import defer


class NotToReadError(CommandError):
    code = "not_to_read"

    def __init__(self) -> None:
        super().__init__("Its text isn't waiting for you to read it")


class NothingToTryError(CommandError):
    code = "nothing_to_try"

    def __init__(self) -> None:
        super().__init__("This isn't a recording that waits for its text")


class BecameItemError(CommandError):
    code = "became_item"

    def __init__(self) -> None:
        super().__init__("This is a task already: undo it, or drop the task")


async def send_text(session: AsyncSession, capture_id: UUID, corrected: str) -> CaptureView:
    """The text as you corrected it: Jess sorts it now."""
    capture = await get_capture(session, capture_id, lock=True)
    if capture.state != CaptureState.TO_READ:
        raise NotToReadError
    await session.execute(
        update(Capture).where(Capture.id == capture_id).values(text=corrected, state=CaptureState.TO_SORT)
    )
    return view(await get_capture(session, capture_id))


async def try_now(session: AsyncSession, capture_id: UUID) -> CaptureView:
    """Transcribe a recording that failed now, rather than at its next time."""
    capture = await get_capture(session, capture_id, lock=True)
    if capture.state not in {CaptureState.FAILED, CaptureState.WAITING}:
        raise NothingToTryError
    values = {"state": CaptureState.WAITING, "failure": None, "why": None, "tries": 0, "next_try_at": None}
    await session.execute(update(Capture).where(Capture.id == capture_id).values(**values))
    await defer(session, transcribe, capture_id=str(capture_id))
    return view(await get_capture(session, capture_id))


async def delete_capture(session: AsyncSession, capture_id: UUID) -> None:
    """Delete it with its file, for good."""
    capture = await get_capture(session, capture_id, lock=True)
    if capture.item_id is not None:
        raise BecameItemError
    await session.execute(delete(Capture).where(Capture.id == capture_id))
    await defer(session, tidy, capture_id=str(capture_id))
    await record_entry(session, actor=Actor.YOU, summary="Deleted something you had added", space_id=capture.space_id)
