"""
The notes of a meeting as a source (tech §2.9): the fullest there are, copied or linked, then gone through as any.

The same notes again, for another meeting or from another place, are the source already there, so its one card.
"""

import uuid
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.going_through.starting import find_review, go_through
from jess.commands.sources.adding import OfMeeting, add_source
from jess.commands.sources.views import SourceKind, SourceState
from jess.db.notes_search_models import FoundNotesRow, NotesSearch
from jess.db.source_models import SourceRow
from jess.db.user import require_user


async def keep(session: AsyncSession, search: NotesSearch, found: Sequence[FoundNotesRow]) -> UUID:
    notes = max(found, key=lambda each: each.characters)
    if notes.text is None:
        source = await _linked(session, search, notes)
        await go_through(session, source.id)
        return source.id
    meeting = OfMeeting(search.starts_at, notes.connection_id)
    source = await add_source(session, notes.name, notes.text.encode(), notes.space_id, meeting=meeting)
    # A new one is gone through once it is read
    if source.state == SourceState.READY and await find_review(session, source.id) is None:
        await go_through(session, source.id)
    return source.id


async def _linked(session: AsyncSession, search: NotesSearch, notes: FoundNotesRow) -> SourceRow:
    values = {
        "id": uuid.uuid7(),
        "user_id": await require_user(session),
        "kind": SourceKind.MEETING,
        "storage": "reference",
        "connection_id": notes.connection_id,
        "external_id": notes.external_id,
        "name": notes.name,
        "link": notes.link,
        "occurred_at": search.starts_at,
        "media_type": "text/plain",
        "size_bytes": 0,
        "space_id": notes.space_id,
        "state": SourceState.READY,
    }
    await session.execute(insert(SourceRow).values(**values).on_conflict_do_nothing())
    query = select(SourceRow).where(
        SourceRow.connection_id == notes.connection_id, SourceRow.external_id == notes.external_id
    )
    return (await session.execute(query)).scalar_one()
