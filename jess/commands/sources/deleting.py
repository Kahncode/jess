"""Deleting a source for good: its row, its text, its links, then its file. The copies in the backups go later."""

import asyncio
import uuid
from typing import Self
from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, ChangeSetRow, Command, Done, recording
from jess.commands.sources.files import NoSourcesFolderError, SourceFiles
from jess.commands.sources.views import SourceState, get_source, lock_file
from jess.db.source_models import SourceLink, SourceRow, SourceSegment
from jess.db.user import require_user
from jess.jobs import Priority, defer, job


class DeleteSource(Command[None]):
    """Never undone: its file is gone."""

    command = "sources.delete"
    final = True
    only_yours = True
    source_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        source = await get_source(session, self.source_id, lock=True)
        await session.execute(delete(SourceRow).where(SourceRow.id == source.id))
        if source.sha256 is not None:
            await defer(session, tidy_file, sha256=source.sha256)
        return Done(f'Deleted the file "{source.name}"', None, space_id=source.space_id, entry=True)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        source_id, segment_id, user_id = uuid.uuid7(), uuid.uuid7(), await require_user(session)
        values = {"name": "offer.pdf", "media_type": "application/pdf", "size_bytes": 1, "state": SourceState.READY}
        row = insert(SourceRow).values(id=source_id, user_id=user_id, sha256=uuid.uuid4().hex * 2, **values)
        await session.execute(row)
        segment = {"position": 0, "label": "", "start": 0, "end": 14, "text": "The rate is 3%"}
        await session.execute(
            insert(SourceSegment).values(id=segment_id, user_id=user_id, source_id=source_id, **segment)
        )
        async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Linked")):
            link = {"page": "facts/Rates.md", "relation": "evidence", "excerpt": "The rate is 3%"}
            await session.execute(
                insert(SourceLink).values(id=uuid.uuid7(), user_id=user_id, segment_id=segment_id, **link)
            )
        return cls(source_id=source_id)


async def has_source(session: AsyncSession, sha256: str) -> bool:
    return (await session.execute(select(SourceRow.id).where(SourceRow.sha256 == sha256))).first() is not None


@job(name="sources.tidy", priority=Priority.CHAT)
async def tidy_file(session: AsyncSession, sha256: str) -> None:
    """Delete the file of a deleted source, unless the same one was added again meanwhile."""
    await lock_file(session, sha256)
    if await has_source(session, sha256):
        return
    try:
        files = SourceFiles.configured()
    except NoSourcesFolderError:
        return
    await asyncio.to_thread(files.delete, sha256)
