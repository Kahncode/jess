"""
Which workspace a run has, and what goes in it (tech §1.7).

It is the task's: of the item the run is about, or of the oldest open one linked to its chat. A chat or a run about none
has its own, and a chat's goes to its task once it has one, files and all: it never loses them for having written there.
Two runs of a task may work at once: each takes back only what its program changed.

Its files are someone else's words once a run that wrote in it had read any, or reached a service. Whoever opens it is
recorded to have read what its writers had (`run_sources`), as its files may hold any of that.
"""

import asyncio
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Select, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError, NotFoundError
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
        connection_id, thread_id, source_id, segment_id, file_id, untrusted)
    SELECT DISTINCT ON (kind, item_id, calendar_id, event_id, page, connection_id, thread_id, source_id, segment_id, file_id)
        uuidv7(), user_id, :run, kind, item_id, calendar_id, event_id, page, projects, people,
        connection_id, thread_id, source_id, segment_id, file_id, untrusted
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


class WorkspaceGoneError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("The files of this task were removed meanwhile, as when the task is: nothing was kept")


@dataclass(frozen=True)
class Opened:
    # None: there is none yet, and it was only to be read
    id: UUID | None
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
    if held.about_chat_id is not None:
        return await _of_chat(session, held.about_chat_id)
    if held.item_id is not None:
        return {"item_id": held.item_id}
    return {"run_id": await _first(session, held.id)}


async def _of_chat(session: AsyncSession, chat_id: UUID) -> dict[str, UUID]:
    """
    Its oldest open task's, which takes over what the chat wrote before it had one.

    When that task has files of its own already, the chat goes on with those it wrote.
    """
    await _take_turns(session, chat_id)
    open_ones = select(ChatItem.item_id).join(Item, Item.id == ChatItem.item_id).where(Item.status.not_in(CLOSED))
    first = open_ones.where(ChatItem.chat_id == chat_id).order_by(ChatItem.id).limit(1)
    if (item_id := (await session.execute(first)).scalar_one_or_none()) is None:
        return {"chat_id": chat_id}
    await _take_turns(session, item_id)
    own = (await session.execute(_query(chat_id=chat_id))).scalar_one_or_none()
    if own is None or not own.writers:
        return {"item_id": item_id}
    if (await session.execute(_query(item_id=item_id))).scalar_one_or_none() is not None:
        return {"chat_id": chat_id}
    given = update(Workspace).where(Workspace.id == own.id).values(chat_id=None, item_id=item_id)
    await session.execute(given)
    return {"item_id": item_id}


def _query(**about: UUID) -> Select[Workspace]:
    return select(Workspace).filter_by(**about).execution_options(populate_existing=True)


async def _take_turns(session: AsyncSession, owner: UUID) -> None:
    """Whoever looks for the workspace of a task, a chat or a run, until their transactions end."""
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"workspace:{owner}"})


async def _first(session: AsyncSession, run_id: UUID) -> UUID:
    """Your answer starts another run, which goes on with the files of the one that asked."""
    while before := (await session.execute(select(Run.resumes_run_id).where(Run.id == run_id))).scalar_one_or_none():
        run_id = before
    return run_id


async def open_workspace(session: AsyncSession, held: HeldRun, *, to_read: bool = False) -> Opened:
    """The run's, made when there is none: `AllFullError` when there is no room for it. `to_read`: never made."""
    about = await _about(session, held)
    for owner in about.values():
        await _take_turns(session, owner)
    there = (await session.execute(_query(**about).with_for_update())).scalar_one_or_none()
    if there is None and to_read:
        return Opened(None, about.get("item_id"), Held({}, ()), tainted=False, room_mb=0)
    if there is None:
        if await all_are_full(session):
            raise AllFullError
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), **about}
        there = (await session.execute(insert(Workspace).values(**values).returning(Workspace))).scalar_one()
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
    opened: Opened,
    after: Mapping[str, bytes],
    *,
    outside: bool = False,
) -> PutBack:
    """
    What changed since the run opened it, and nothing else, in that same workspace, whatever its chat is about by now.

    `outside`: someone else's words may be in it, whatever the run read. `FullError`: all of it stays as it was.
    """
    query = select(Workspace).where(Workspace.id == opened.id).execution_options(populate_existing=True)
    if (there := (await session.execute(query.with_for_update())).scalar_one_or_none()) is None:
        raise WorkspaceGoneError
    before = opened.held.digests()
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
