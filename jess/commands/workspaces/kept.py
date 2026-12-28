"""
Which workspace a run has, and what goes in it (tech §1.7).

It is the task's: of the item the run is about, or of the one its chat is about. A chat or a run about none has its own.
Two runs of a task may work at once: each takes back only what its program changed.

Its files are someone else's words once a run that wrote in it had read any, or reached a service. Whoever opens it is
recorded to have read what its writers had (`run_sources`), as its files may hold any of that.
"""

import asyncio
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun
from jess.commands.workspaces.folder import Folder, Held, digest
from jess.commands.workspaces.room import MEGABYTE, all_are_full, room_mb
from jess.db.chat_models import ChatItem
from jess.db.models import Item
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.db.workspace_models import Workspace

CLOSED = ("done", "dropped")
# What the writers had read, as read by this run too
_READ_TOO = """
    INSERT INTO run_sources (id, user_id, run_id, kind, item_id, calendar_id, event_id, page, projects, people,
        connection_id, thread_id, source_id, segment_id, untrusted)
    SELECT DISTINCT ON (kind, item_id, calendar_id, event_id, page, connection_id, thread_id, source_id, segment_id)
        uuidv7(), user_id, :run, kind, item_id, calendar_id, event_id, page, projects, people,
        connection_id, thread_id, source_id, segment_id, untrusted
    FROM run_sources WHERE run_id = ANY(:writers) AND run_id <> :run
    ON CONFLICT DO NOTHING
"""


class AllFullError(CommandError):
    """No new workspace until you say so: the caller raises the card (`jess.commands.proposals.workspaces`)."""

    code = "workspaces_full"

    def __init__(self) -> None:
        super().__init__("The working files of all tasks take all the room they have")


class FullError(CommandError):
    code = "workspace_full"

    def __init__(self, workspace_id: UUID) -> None:
        super().__init__("This is more than the working files of a task may take: nothing was kept")
        self.workspace_id = workspace_id


@dataclass(frozen=True)
class Opened:
    id: UUID
    # The task it is of; None: a chat's or a run's own
    item_id: UUID | None
    held: Held
    # Its files may hold someone else's words
    tainted: bool
    room_mb: int


@dataclass(frozen=True)
class PutBack:
    changed: list[str]
    # Names no file can have here
    refused: list[str]
    tainted: bool


async def _about(session: AsyncSession, held: HeldRun) -> dict[str, UUID]:
    item_id = held.item_id
    if item_id is None and held.chat_id is not None:
        open_ones = select(ChatItem.item_id).join(Item, Item.id == ChatItem.item_id).where(Item.status.not_in(CLOSED))
        first = open_ones.where(ChatItem.chat_id == held.chat_id).order_by(ChatItem.id).limit(1)
        item_id = (await session.execute(first)).scalar_one_or_none()
    if item_id is not None:
        return {"item_id": item_id}
    return {"chat_id": held.chat_id} if held.chat_id is not None else {"run_id": await _first(session, held.id)}


async def _first(session: AsyncSession, run_id: UUID) -> UUID:
    """Your answer starts another run, which goes on with the files of the one that asked."""
    while before := (await session.execute(select(Run.resumes_run_id).where(Run.id == run_id))).scalar_one_or_none():
        run_id = before
    return run_id


async def _locked(session: AsyncSession, held: HeldRun) -> Workspace:
    """The run's, made when there is none, and nobody else's until the transaction ends."""
    about = await _about(session, held)
    (column, value), *_ = about.items()
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"workspace:{value}"})
    query = select(Workspace).where(getattr(Workspace, column) == value).execution_options(populate_existing=True)
    if (there := (await session.execute(query)).scalar_one_or_none()) is not None:
        return there
    if await all_are_full(session):
        raise AllFullError
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), **about}
    return (await session.execute(insert(Workspace).values(**values).returning(Workspace))).scalar_one()


async def open_workspace(session: AsyncSession, held: HeldRun) -> Opened:
    there = await _locked(session, held)
    files = await asyncio.to_thread(Folder(there.id).read)
    if there.writers:
        await session.execute(text(_READ_TOO), {"run": held.id, "writers": there.writers})
    used = update(Workspace).where(Workspace.id == there.id).values(used_at=func.clock_timestamp())
    await session.execute(used)
    return Opened(there.id, there.item_id, files, there.tainted, await room_mb(session, there.id))


async def is_tainted(session: AsyncSession, held: HeldRun) -> bool:
    return (await session.execute(select(Run.tainted).where(Run.id == held.id))).scalar_one()


async def put_back(
    session: AsyncSession,
    held: HeldRun,
    before: Mapping[str, str],
    after: Mapping[str, bytes],
    *,
    outside: bool = False,
) -> PutBack:
    """
    What changed between the two, and nothing else. `before`: the digest of each file as the run got it.

    `outside`: someone else's words may be in it, whatever the run read. `FullError`: all of it stays as it was.
    """
    there = await _locked(session, held)
    changed = {name: content for name, content in after.items() if before.get(name) != digest(content)}
    gone = before.keys() - after.keys()
    folder = Folder(there.id)
    sizes = await asyncio.to_thread(folder.sizes)
    sizes = {name: size for name, size in sizes.items() if name not in gone}
    sizes |= {name: len(content) for name, content in changed.items()}
    if changed and sum(sizes.values()) > await room_mb(session, there.id) * MEGABYTE:
        raise FullError(there.id)
    tainted = outside or await is_tainted(session, held)
    refused = await asyncio.to_thread(folder.change, changed, gone)
    values = {"size_bytes": sum(sizes.values()), "used_at": func.clock_timestamp()}
    if changed or gone:
        writers = Workspace.writers if held.id in there.writers else func.array_append(Workspace.writers, held.id)
        values |= {"writers": writers, "tainted": there.tainted or tainted}
    await session.execute(update(Workspace).where(Workspace.id == there.id).values(**values))
    return PutBack(sorted({*changed, *gone} - {*refused}), refused, there.tainted or tainted)
