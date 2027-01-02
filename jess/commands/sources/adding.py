"""Adding a file of any kind (features §5, §5b, tech §2.9): kept as it is, once, then read by the worker."""

import asyncio
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, StringConstraints
from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.files import MEGABYTE, TYPES, FileTooLargeError
from jess.commands.layer import Actor, record_entry
from jess.commands.sources.files import SourceFiles, digest_of
from jess.commands.sources.queueing import LOST, start_reading, try_now
from jess.commands.sources.views import SourceKind, SourceState, get_source, lock_file
from jess.db.source_models import KeptFile, SourceRow
from jess.db.user import require_user
from jess.jobs import defer
from jess.settings import get_settings

_HEAD = 16
UNKNOWN_TYPE = "application/octet-stream"


def _plain(name: str) -> str:
    """Its last part, without what no name has: some devices send a whole path."""
    return re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", re.split(r"[/\\]", name)[-1]).strip() or "File"


FileName = Annotated[str, StringConstraints(max_length=255), AfterValidator(_plain)]


def kind_of(content: bytes) -> tuple[SourceKind, str]:
    """Told by its first bytes, never by its name. What is neither a picture nor a recording, reading it tells."""
    found = next((each for each in TYPES if each.is_it(content[:_HEAD])), None)
    if found is None:
        return SourceKind.DOCUMENT, UNKNOWN_TYPE
    return SourceKind.RECORDING if found.reader else SourceKind.PHOTO, found.media_type


def check_size(content: bytes) -> None:
    if len(content) > (limit := get_settings().sources.max_file_mb * MEGABYTE):
        raise FileTooLargeError(limit)


@dataclass(frozen=True)
class OfMeeting:
    """What Jess knows of notes it copies: the meeting's start, and the connection that had them."""

    starts_at: datetime
    connection_id: UUID


async def add_source(  # noqa: PLR0913 - what is kept, and where it came from
    session: AsyncSession,
    name: str,
    content: bytes,
    space_id: UUID | None,
    *,
    item_id: UUID | None = None,
    meeting: OfMeeting | None = None,
) -> SourceRow:
    """
    The source of this content: the one there is when it was added before, whatever its name.

    `item_id`: the task a run keeps it with, beside those it is kept with already. `meeting`: it is the notes of one.
    """
    check_size(content)
    files = SourceFiles.configured()
    sha256 = await asyncio.to_thread(digest_of, content)
    await lock_file(session, sha256)
    query = select(SourceRow).where(SourceRow.sha256 == sha256).with_for_update()
    if (there := (await session.execute(query)).scalar_one_or_none()) is not None:
        # Nothing to do unless it was lost
        await asyncio.to_thread(files.save, sha256, content)
        if there.failure == LOST.code:
            await try_now(session, there.id)
        if item_id is not None:
            await _keep_with(session, there.id, there.name, item_id, space_id)
        return there
    source_id, (kind, media_type) = uuid.uuid7(), kind_of(content)
    values = {
        "id": source_id,
        "user_id": await require_user(session),
        "kind": kind,
        "sha256": sha256,
        "name": name,
        "media_type": media_type,
        "size_bytes": len(content),
        "space_id": space_id,
        "state": SourceState.WAITING,
    }
    if meeting is not None:
        of_it = {"occurred_at": meeting.starts_at, "connection_id": meeting.connection_id}
        values |= {"kind": SourceKind.MEETING} | of_it
    await session.execute(insert(SourceRow).values(**values))
    await defer(session, start_reading, source_id=str(source_id))
    if meeting is not None:
        await record_entry(session, actor=Actor.JESS, summary=f'Kept the notes of "{name}"', space_id=space_id)
    elif item_id is None:
        await record_entry(session, actor=Actor.YOU, summary=f'Added the file "{name}"', space_id=space_id)
    else:
        await _keep_with(session, source_id, name, item_id, space_id)
    # Last: one whose source is then lost is deleted by the nightly backup
    await asyncio.to_thread(files.save, sha256, content)
    return await get_source(session, source_id)


async def _keep_with(session: AsyncSession, source_id: UUID, name: str, item_id: UUID, space_id: UUID | None) -> None:
    """Once: a file kept again with the same task changes nothing."""
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "source_id": source_id, "item_id": item_id}
    kept = upsert(KeptFile).values(**values).on_conflict_do_nothing().returning(KeptFile.id)
    if (await session.execute(kept)).first() is not None:
        await record_entry(session, actor=Actor.JESS, summary=f'Kept the file "{name}"', space_id=space_id)
