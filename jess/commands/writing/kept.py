"""
The page's file, `writing/How you write.md` of the data repository, and the row that records its version.

Kept together as the brain's pages are (`jess.commands.brain.recorded`): what you changed in the file by hand is
committed and recorded as yours first, a change is one commit, a transaction that fails takes the file back, and an
undo puts back the version its row names. No run writes it, whatever command it finds.
"""

from collections.abc import Callable, Sequence
from contextlib import suppress
from uuid import uuid7

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import FILES_FAILED, BrainFiles, BrainUnavailableError, version_of
from jess.commands.changes import RecordedChange
from jess.commands.layer import Actor, ChangeSetRow, CommandError, NotForRunsError, ReadAgainError, recording
from jess.commands.writing.page import WritingPage, read_content
from jess.data_repo import Area, Commit, DataRepo
from jess.db.database import data_root, in_thread_to_its_end, on_failure
from jess.db.fencing import fence_of
from jess.db.pause import refuse_while_read_only
from jess.db.user import require_user
from jess.db.writing_models import WritingPageRow

FILE = "How you write.md"
_HISTORY = 200


class WritingUnavailableError(CommandError):
    """The page can't be read or written as it is: nothing changed."""

    status = 503
    code = "writing_unavailable"


def _files(session: AsyncSession) -> BrainFiles:
    if (root := data_root(session)) is None:
        msg = "There is no data folder to keep how you write in"
        raise WritingUnavailableError(msg)
    return BrainFiles(DataRepo(root), Area.WRITING)


async def _in_files[T](work: Callable[[], T]) -> T:
    try:
        return await in_thread_to_its_end(work)
    except (*FILES_FAILED, BrainUnavailableError) as error:
        msg = f"The page How you write can't be read or written: {error}"
        raise WritingUnavailableError(msg) from error


async def read_file(session: AsyncSession) -> bytes | None:
    files = _files(session)
    return await _in_files(lambda: files.read(FILE))


async def read_page(session: AsyncSession) -> WritingPage:
    return read_content(await read_file(session))


async def read_history(session: AsyncSession) -> list[Commit]:
    """The commits that changed the page, newest first."""
    files = _files(session)
    return await _in_files(lambda: files.repo.history(Area.WRITING, FILE, _HISTORY))


async def _version(session: AsyncSession) -> str | None:
    return (await session.execute(select(WritingPageRow.version))).scalar_one_or_none()


async def _write_row(session: AsyncSession, version: str | None) -> None:
    if version is None:
        await session.execute(delete(WritingPageRow))
    elif await _version(session) is None:
        values = {"id": uuid7(), "user_id": await require_user(session), "version": version}
        await session.execute(insert(WritingPageRow).values(values))
    else:
        await session.execute(update(WritingPageRow).values(version=version))


async def settle(session: AsyncSession) -> None:
    """Commit and record what changed in the file by hand, as yours. The page is this transaction's from now on."""
    await refuse_while_read_only(session)
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"writing:{await require_user(session)}"})
    files, version = _files(session), version_of(await read_file(session))
    if version == await _version(session):
        return
    async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Outside edit: How you write", of_run=False)):
        await _write_row(session, version)
        await _in_files(lambda: files.repo.commit(Area.WRITING, "outside edit"))


async def write_page(session: AsyncSession, was: bytes | None, now: WritingPage, summary: str) -> None:
    """The page as it is from now on: its row, its file and one commit. `was`: the file as the command read it."""
    if fence_of(session) is not None:
        raise NotForRunsError(None)
    if (content := now.content()) != was:
        await _write_row(session, version_of(content))
        await _change_file(session, was, content, summary)


async def _change_file(session: AsyncSession, was: bytes | None, content: bytes | None, summary: str) -> None:
    files = _files(session)

    def take_back() -> None:
        # Changed since: it is someone else's now
        with suppress(ReadAgainError):
            files.write(FILE, was, was=content)
        files.repo.commit(Area.WRITING, "take back what was not kept")

    def change() -> None:
        files.change({FILE: (was, content)}, summary)
        # Here, not after the wait: a cancellation meanwhile is raised by it, and the file has changed
        on_failure(session, take_back)

    await _in_files(change)


def wrote(changes: Sequence[RecordedChange]) -> bool:
    return any(change.table_name == WritingPageRow.__tablename__ for change in changes)


async def put_back(session: AsyncSession, summary: str) -> None:
    """After an undo restored the row: the file is again the version it names."""
    files, version = _files(session), await _version(session)
    content = None if version is None else await _in_files(lambda: files.repo.content(version))
    if (was := await read_file(session)) != content:
        await _change_file(session, was, content, summary)
