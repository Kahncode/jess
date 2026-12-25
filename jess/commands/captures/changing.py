"""What you do with a capture that isn't sorted, or not any more: send the text you read first, try now, delete."""

from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.queueing import queue_sorting
from jess.commands.captures.transcribing import tidy, transcribe
from jess.commands.captures.views import CaptureState, CaptureView, get_capture, read_capture, view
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
        super().__init__("There is nothing to try again: I'm on it, or it is done")


class BecameItemError(CommandError):
    code = "became_item"

    def __init__(self) -> None:
        super().__init__("This is sorted already: undo it, or drop the task")


async def send_text(session: AsyncSession, capture_id: UUID, corrected: str) -> CaptureView:
    """The text as you corrected it: Jess sorts it now."""
    capture = await get_capture(session, capture_id, lock=True)
    if capture.state != CaptureState.TO_READ:
        raise NotToReadError
    await session.execute(
        update(Capture).where(Capture.id == capture_id).values(text=corrected, state=CaptureState.TO_SORT)
    )
    await queue_sorting(session, capture_id)
    return view(await get_capture(session, capture_id))


async def try_now(session: AsyncSession, capture_id: UUID) -> CaptureView:
    """Transcribe or sort now what failed to be, rather than at its next time; or sort again what you undid."""
    capture = await get_capture(session, capture_id, lock=True)
    unheard = capture.state in {CaptureState.FAILED, CaptureState.WAITING}
    unsorted = capture.state == CaptureState.TO_SORT and capture.failure is not None
    if not (unheard or unsorted or (await read_capture(session, capture_id)).state is CaptureState.UNDONE):
        raise NothingToTryError
    state = CaptureState.WAITING if unheard else CaptureState.TO_SORT
    values = {"state": state, "failure": None, "why": None, "tries": 0, "next_try_at": None, "run_id": None}
    await session.execute(update(Capture).where(Capture.id == capture_id).values(**values, change_set_id=None))
    if unheard:
        await defer(session, transcribe, capture_id=str(capture_id))
    else:
        await queue_sorting(session, capture_id)
    return view(await get_capture(session, capture_id))


async def delete_capture(session: AsyncSession, capture_id: UUID) -> None:
    """Delete it with its file, for good."""
    capture = await get_capture(session, capture_id, lock=True)
    if capture.item_id is not None or (await read_capture(session, capture_id)).state is CaptureState.SORTED:
        raise BecameItemError
    await session.execute(delete(Capture).where(Capture.id == capture_id))
    await defer(session, tidy, capture_id=str(capture_id))
    await record_entry(session, actor=Actor.YOU, summary="Deleted something you had added", space_id=capture.space_id)
