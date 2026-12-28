"""Where each fact a run wrote comes from (`fact_sources`): the run, and your message when you said it."""

import hashlib
import uuid
from collections.abc import Collection, Mapping
from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import RunAtWork
from jess.commands.brain.known import one_line
from jess.db.brain_models import FactSource
from jess.db.user import require_user


def digest_of(text: str) -> str:
    return hashlib.sha256(one_line(text).casefold().encode("utf-8", "replace")).hexdigest()


async def note_source(session: AsyncSession, path: str, text: str, by: tuple[RunAtWork, UUID | None] | None) -> None:
    """`by`: the run, and your message. None: you wrote it yourself, so it has no other source."""
    if by is None:
        await drop_source(session, path, text)
        return
    run, message_id = by
    key = {"user_id": await require_user(session), "path": path, "digest": digest_of(text)}
    values = {"run_id": run.id, "message_id": message_id}
    new = insert(FactSource).values(id=uuid.uuid7(), **key, **values)
    await session.execute(new.on_conflict_do_update(index_elements=list(key), set_=values))


async def drop_source(session: AsyncSession, path: str, text: str) -> None:
    gone = delete(FactSource).where(FactSource.path == path, FactSource.digest == digest_of(text))
    await session.execute(gone)


async def move_sources(session: AsyncSession, path: str, to: str) -> None:
    """The facts of a page that is renamed, in the place of those of a page that had the name before it."""
    await session.execute(delete(FactSource).where(FactSource.path == to))
    await session.execute(update(FactSource).where(FactSource.path == path).values(path=to))


async def join_sources(session: AsyncSession, path: str, into: str, facts: Collection[str]) -> None:
    """These facts of a page that becomes part of another, by the hash of each: their source is now the one it had there."""
    row = FactSource
    await session.execute(delete(row).where(row.path == into, row.digest.in_(facts)))
    await session.execute(update(row).where(row.path == path, row.digest.in_(facts)).values(path=into))
    await session.execute(delete(row).where(row.path == path))


async def reword_sources(session: AsyncSession, path: str, now: Mapping[str, str]) -> None:
    """The facts whose words changed with a link alone: by the hash of each, the one it has now."""
    for was, digest in now.items():
        await session.execute(delete(FactSource).where(FactSource.path == path, FactSource.digest == digest))
        changed = update(FactSource).where(FactSource.path == path, FactSource.digest == was)
        await session.execute(changed.values(digest=digest))
