"""Adding a file of any kind (features §5, §5b, tech §2.9): kept as it is, once, then read by the worker."""

import asyncio
import re
import uuid
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, StringConstraints
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.files import MEGABYTE, TYPES, FileTooLargeError
from jess.commands.layer import Actor, record_entry
from jess.commands.sources.files import SourceFiles, digest_of
from jess.commands.sources.queueing import LOST, start_reading, try_now
from jess.commands.sources.views import SourceKind, SourceState, get_source, lock_file
from jess.db.source_models import SourceRow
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


async def add_source(
    session: AsyncSession, name: str, content: bytes, space_id: UUID | None, item_id: UUID | None = None
) -> SourceRow:
    """
    The source of this content: the one there is when it was added before, whatever its name.

    `item_id`: the task a run made it for, and keeps it with.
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
        "item_id": item_id,
        "state": SourceState.WAITING,
    }
    await session.execute(insert(SourceRow).values(**values))
    await defer(session, start_reading, source_id=str(source_id))
    actor, did = (Actor.YOU, "Added") if item_id is None else (Actor.JESS, "Kept")
    await record_entry(session, actor=actor, summary=f'{did} the file "{name}"', space_id=space_id)
    # Last: one whose source is then lost is deleted by the nightly backup
    await asyncio.to_thread(files.save, sha256, content)
    return await get_source(session, source_id)
