"""A row in each table of sources, for the tests that go through every table."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor
from jess.commands.layer import ChangeSetRow, recording

_SOURCE = (
    "INSERT INTO sources (id, user_id, sha256, name, media_type, size_bytes, state)"
    " VALUES (uuidv7(), jess_user_id(), repeat('a', 64), 'offer.pdf', 'application/pdf', 1, 'ready')"
)
_SEGMENT = (
    'INSERT INTO source_segments (id, user_id, source_id, position, label, "start", "end", text)'
    " SELECT uuidv7(), user_id, id, 0, 'Page 1', 0, 14, 'The rate is 3%' FROM sources WHERE name = 'offer.pdf'"
)
_REVIEW = (
    "INSERT INTO source_reviews (source_id, user_id, state) SELECT id, user_id, 'done' FROM sources"
    " WHERE name = 'offer.pdf'"
)
_LINK = (
    "INSERT INTO source_links (id, user_id, segment_id, item_id, relation, excerpt)"
    " SELECT uuidv7(), user_id, id, :item, 'evidence', 'The rate is 3%' FROM source_segments"
)

_KEPT = (
    "INSERT INTO kept_files (id, user_id, source_id, item_id) SELECT uuidv7(), user_id, id, :item FROM sources"
    " WHERE name = 'offer.pdf'"
)

_SEARCH = (
    "INSERT INTO notes_searches (id, user_id, key, title, starts_at, ends_at, servers, state, next_look_at)"
    " VALUES (uuidv7(), jess_user_id(), 'meeting:1', 'Kick-off', now(), now(), '{}', 'looking', now())"
)
_FOUND = (
    "INSERT INTO found_notes (id, user_id, search_id, connection_id, external_id, name, space_id, characters, text)"
    " SELECT uuidv7(), user_id, id, uuidv7(), 'notes', 'Notes', uuidv7(), 3, 'Yes' FROM notes_searches"
)
_WAIT = (
    "INSERT INTO notes_waits (id, user_id, search_id, server_id, until)"
    " SELECT uuidv7(), user_id, id, uuidv7(), now() FROM notes_searches"
)


async def fill_workspace(session: AsyncSession, item_id: UUID) -> None:
    added = "INSERT INTO workspaces (id, user_id, item_id) VALUES (uuidv7(), jess_user_id(), :item)"
    await session.execute(text(added), {"item": item_id})


async def fill_sources(session: AsyncSession, item_id: UUID) -> None:
    for row in (_SOURCE, _SEGMENT, _REVIEW, _SEARCH, _FOUND, _WAIT):
        await session.execute(text(row))
    await session.execute(text(_KEPT), {"item": item_id})
    async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Linked")):
        await session.execute(text(_LINK), {"item": item_id})
