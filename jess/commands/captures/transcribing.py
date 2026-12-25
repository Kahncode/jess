"""
The job that turns a recording into text (tech §6.3), and the one that deletes the files no longer needed.

A recording goes piece by piece. The text of each is stored as it comes, so a try that was cut short is paid for once.
Once all of it is there, the capture has its text and the file goes. When it can't be done, the capture says why, the
file stays, and it is tried again by itself with the backoff of the time engine's runs, then every hour.
"""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import ARRAY, Text, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.files import CaptureFiles, NoFolderError, reader_of
from jess.commands.captures.queueing import queue_sorting
from jess.commands.captures.sound import UnreadableRecordingError, pieces
from jess.commands.captures.views import CaptureState, Source, find_capture
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, CommandError, record_entry
from jess.commands.models.roles import Role
from jess.commands.runs.policy import BACKOFF
from jess.commands.secrets.client import SecretsClient
from jess.db.capture_models import Capture
from jess.db.pause import JessIsUpdatingError
from jess.db.user import require_user
from jess.jobs import Priority, Work, defer, defer_at, job, long_job
from jess.settings import get_settings
from shared.core.logging import get_logger

# Longer than a piece takes. A job cut short, as by a restart, is taken over after it
HELD_FOR = timedelta(minutes=5)


@dataclass(frozen=True)
class _Failure:
    code: str
    why: str
    # Trying again by itself may help
    again: bool = True


_LOST = _Failure("recording_lost", "The recording is gone", again=False)
_UNREADABLE = _Failure("unreadable_recording", "I can't read this recording", again=False)
_SILENT = _Failure("nothing_heard", "I hear nothing said in this recording", again=False)
_UNEXPECTED = _Failure("unexpected", "Something went wrong on my side")


@dataclass(frozen=True)
class _Taken:
    id: UUID
    user: UUID
    # You recorded it, so it counts as typed (D99)
    yours: bool
    purpose: Purpose
    reader: str
    heard: int


@long_job(name="captures.transcribe", priority=Priority.CHAT)
async def transcribe(work: Work, capture_id: str) -> None:
    """Does nothing for a capture that is gone, has its text, isn't due yet or is being worked on."""
    async with work.transaction() as session:
        taken = await _take(session, UUID(capture_id))
    if taken is None:
        return
    client = SecretsClient(get_settings().secrets)
    try:
        failure = await _hear(work, client, taken)
    except CommandError as error:
        failure = _Failure(error.code, str(error))
    except JessIsUpdatingError:
        raise
    except Exception:  # noqa: BLE001 - whatever stops it, the capture says so and is tried again
        get_logger().exception("A recording could not be transcribed", capture=capture_id)
        failure = _UNEXPECTED
    finally:
        await client.close()
    if failure is not None:
        async with work.transaction() as session:
            await _fail(session, taken.id, failure)


async def _take(session: AsyncSession, capture_id: UUID) -> _Taken | None:
    capture = await find_capture(session, capture_id, lock=True)
    if capture is None or capture.state not in {CaptureState.WAITING, CaptureState.FAILED}:
        return None
    now = await database_now(session)
    if capture.working_until is not None and capture.working_until > now:
        # Someone is on it: look again once they should be done
        await defer_at(session, capture.working_until, transcribe, capture_id=str(capture_id))
        return None
    if capture.state == CaptureState.FAILED and (capture.next_try_at is None or capture.next_try_at > now):
        return None
    until = now + HELD_FOR
    await session.execute(update(Capture).where(Capture.id == capture_id).values(working_until=until))
    await defer_at(session, until, transcribe, capture_id=str(capture_id))
    return _Taken(
        id=capture_id,
        user=await require_user(session),
        yours=capture.source == Source.VOICE,
        purpose=Purpose(Role.SPEECH_TO_TEXT, space_id=capture.space_id, project_id=capture.project_id),
        reader=reader_of(capture.media_type or "") or "",
        heard=len(capture.heard),
    )


async def _hear(work: Work, client: SecretsClient, taken: _Taken) -> _Failure | None:
    """Transcribe the pieces not heard yet, then store the text. Why it can't be done, None when it is."""
    from jess.ai.speech import Piece, SpeechCalls  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.ai.typed import TypedTurn  # noqa: PLC0415

    calls, turn = SpeechCalls(work.database, client), TypedTurn() if taken.yours else None
    sound, number = pieces(CaptureFiles.configured().path(taken.id), taken.reader), 0
    try:
        while (piece := await asyncio.to_thread(next, sound, None)) is not None:
            if number >= taken.heard:
                text = await calls.transcribe(taken.user, taken.purpose, Piece(*piece), turn=turn)
                if not await _keep(work, taken.id, number, text):
                    return None  # deleted, or taken over by another job
            number += 1
    except FileNotFoundError:
        return _LOST
    except UnreadableRecordingError:
        return _UNREADABLE
    finally:
        await asyncio.to_thread(sound.close)
    async with work.transaction() as session:
        return await _finish(session, taken.id, number)


async def _keep(work: Work, capture_id: UUID, number: int, text: str) -> bool:
    """Store a piece's text, unless this job no longer has the capture."""
    async with work.transaction() as session:
        until = await database_now(session) + HELD_FOR
        heard = func.array_append(Capture.heard, cast(text.replace("\0", "").strip(), Text), type_=ARRAY(Text))
        mine = (Capture.id == capture_id) & (func.cardinality(Capture.heard) == number)
        statement = update(Capture).where(mine).values(heard=heard, working_until=until).returning(Capture.id)
        return (await session.execute(statement)).first() is not None


async def _finish(session: AsyncSession, capture_id: UUID, count: int) -> _Failure | None:
    capture = await find_capture(session, capture_id, lock=True)
    if capture is None or capture.media_type is None or len(capture.heard) != count:
        return None
    if not (text := " ".join(each for each in capture.heard if each)):
        return _SILENT
    state = CaptureState.TO_READ if capture.read_first else CaptureState.TO_SORT
    done = {"state": state, "text": text, "media_type": None, "heard": [], "working_until": None}
    forgotten = {"failure": None, "why": None, "next_try_at": None, "tries": 0}
    await session.execute(update(Capture).where(Capture.id == capture_id).values(**done, **forgotten))
    await defer(session, tidy, capture_id=str(capture_id))
    if state is CaptureState.TO_SORT:
        await queue_sorting(session, capture_id)
    await record_entry(session, actor=Actor.JESS, summary="Wrote down your recording", space_id=capture.space_id)
    return None


async def _fail(session: AsyncSession, capture_id: UUID, failure: _Failure) -> None:
    capture = await find_capture(session, capture_id, lock=True)
    if capture is None or capture.media_type is None:
        return
    next_try = None
    if failure.again:
        next_try = await database_now(session) + BACKOFF[min(capture.tries, len(BACKOFF) - 1)]
        await defer_at(session, next_try, transcribe, capture_id=str(capture_id))
    values = {
        "state": CaptureState.FAILED,
        "failure": failure.code,
        "why": failure.why,
        "tries": capture.tries + 1,
        "next_try_at": next_try,
        "working_until": None,
        # Silence is heard again from the start, by another model maybe
        "heard": [] if failure is _SILENT else capture.heard,
    }
    await session.execute(update(Capture).where(Capture.id == capture_id).values(**values))


@job(name="captures.tidy", priority=Priority.CHAT)
async def tidy(session: AsyncSession, capture_id: str) -> None:
    """Delete the file of a capture that no longer needs it: queued with the change that ended the need."""
    kept = set((await session.execute(select(Capture.id).where(Capture.media_type.is_not(None)))).scalars())
    try:
        files = CaptureFiles.configured()
    except NoFolderError:
        return
    await asyncio.to_thread(files.sweep, kept, UUID(capture_id))
