"""
The brain's files and the rows that record them, kept together (tech §6.2).

- `settle`: what was changed on the server by hand since, committed as "outside edit" and recorded as yours. Before
  each command on the brain, before an undo of one, and each night.
- `write_page`: one page's change, in its row, its file and its commit. Should the transaction fail, the file goes back.
- `put_back`: the files follow the rows an undo restored.

One transaction at a time changes the brain: each holds its lock until it ends.
"""

import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import FILES_FAILED, BrainFiles, BrainUnavailableError, version_of
from jess.commands.brain.known import UNMARKED, Confidence, Fact, Known
from jess.commands.brain.page import Page
from jess.commands.brain.paths import CORE_FACTS, name_of
from jess.commands.changes import RecordedChange
from jess.commands.layer import ACTOR_SETTING, Actor, ChangeSetRow, CommandError, ReadAgainError, recording
from jess.commands.settings import read_settings
from jess.data_repo import Area, DataRepo
from jess.db.brain_models import BrainPage
from jess.db.database import data_root, in_thread_to_its_end, on_failure
from jess.db.pause import refuse_while_read_only
from jess.db.user import require_user

OUTSIDE_EDIT = "outside edit"
# Characters: about half a page, read in every conversation (features §16b, tech §4.5)
CORE_FACTS_CAP = 3_000
_SETTLED = "jess.brain.settled"
_NAMED_AT_MOST = 3


class CoreFactsFullError(CommandError):
    """The core facts page would hold more than its cap: nothing changed. The caller shortens it and tries again."""

    status = 422
    code = "too_long"

    def __init__(self, length: int) -> None:
        super().__init__(
            f"I read the core facts in every conversation, so they hold {CORE_FACTS_CAP} characters at most, and this"
            f" would make {length}: nothing changed"
        )
        self.length = length

    def details(self) -> dict[str, int]:
        return {"length": self.length, "cap": CORE_FACTS_CAP}


def brain_files(session: AsyncSession) -> BrainFiles:
    return files_in(data_root(session))


def files_in(root: Path | None) -> BrainFiles:
    """The brain of a data folder."""
    if root is None:
        msg = "There is no data folder to keep the brain in"
        raise BrainUnavailableError(msg)
    return BrainFiles(DataRepo(root))


async def in_files[T](work: Callable[[], T]) -> T:
    """Read or write the files, in a thread, to its end. What stops it is said, and refuses the command."""
    try:
        return await in_thread_to_its_end(work)
    except FILES_FAILED as error:
        msg = f"The brain's files can't be read or written: {error}"
        raise BrainUnavailableError(msg) from error


async def today(session: AsyncSession) -> date:
    settings = await read_settings(session)
    return datetime.now(ZoneInfo(settings.home_time_zone or settings.time_zone or "UTC")).date()


async def known_by_writing(session: AsyncSession) -> Callable[[Fact], Known]:
    """
    How Jess knows a fact line that whoever acts now wrote in a page's text.

    Yours is something you said, whatever it says of itself. Jess's says how; one that doesn't was worked out.
    """
    on = await today(session)
    actor = (await session.execute(text("SELECT current_setting(:name, true)"), {"name": ACTOR_SETTING})).scalar()
    if actor == Actor.YOU:
        return lambda _: Known(Confidence.STATED, on=on)
    return lambda fact: Known(Confidence.INFERRED, on=on) if fact.known == UNMARKED else fact.known


async def settle(session: AsyncSession) -> None:
    """Commit and record what changed on the server by hand, as yours. The brain is this transaction's from now on."""
    await refuse_while_read_only(session)
    user_id = await require_user(session)
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"brain:{user_id}"})
    files = brain_files(session)
    on = await today(session)

    def look() -> tuple[dict[str, bytes], dict[str, bytes]]:
        committed, found = files.repo.committed(Area.BRAIN), files.pages()
        edited = {path: content for path, content in found.items() if committed.get(path) != version_of(content)}
        return found, {
            path: _as_yours(content, files.repo.content(committed[path]) if path in committed else b"", on)
            for path, content in edited.items()
        }

    found, edited = await in_files(look)
    versions = {path: version_of(content) or "" for path, content in (found | edited).items()}
    rows = {row.path: row.version for row in (await session.execute(select(BrainPage.path, BrainPage.version))).all()}
    changed = [path for path in sorted(versions.keys() | rows.keys()) if versions.get(path) != rows.get(path)]

    def keep() -> None:
        for path, content in edited.items():
            if content != found[path]:
                files.write(path, content, was=found[path])
        files.repo.commit(Area.BRAIN, OUTSIDE_EDIT)

    if not changed:
        # Still, what isn't a page may have changed
        await in_files(keep)
        return
    row = ChangeSetRow(actor=Actor.YOU, summary=f"Outside edit: {_named(changed)}", of_run=False)
    async with recording(session, row):
        for path in changed:
            await _write_row(session, path, versions.get(path))
        await in_files(keep)
    # A save may still start from a page as it was before its new lines were marked as yours
    session.info[_SETTLED] = {path: version_of(found[path]) for path in edited}


def _as_yours(content: bytes, before: bytes, on: date) -> bytes:
    said = Known(Confidence.STATED, on=on)
    return Page.read(content).with_new_facts_known(Page.read(before), lambda _: said).content()


def _named(paths: Sequence[str]) -> str:
    names = ", ".join(f'"{name_of(path)}"' for path in paths[:_NAMED_AT_MOST])
    more = len(paths) - _NAMED_AT_MOST
    return f"{names} and {more} more" if more > 0 else names


def is_current(session: AsyncSession, path: str, base: str | None, content: bytes | None) -> bool:
    """Whether what a save started from is the page as it is now."""
    settled: Mapping[str, str | None] = session.info.get(_SETTLED, {})
    return base == version_of(content) or (base is not None and base == settled.get(path))


async def _write_row(session: AsyncSession, path: str, version: str | None) -> None:
    if version is None:
        await session.execute(delete(BrainPage).where(BrainPage.path == path))
        return
    there = await session.execute(
        update(BrainPage).where(BrainPage.path == path).values(version=version).returning(BrainPage.id)
    )
    if there.first() is None:
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "path": path, "version": version}
        await session.execute(insert(BrainPage).values(values))


def refuse_over_cap(path: str, page: Page) -> None:
    if path == CORE_FACTS and len(page.text) > CORE_FACTS_CAP:
        raise CoreFactsFullError(len(page.text))


async def write_page(session: AsyncSession, path: str, was: bytes | None, now: Page | None, summary: str) -> None:
    """The page as it is from now on, None once deleted: its row, its file and one commit. Nothing when it is the same."""
    content = None if now is None else now.content()
    if content == was:
        return
    if now is not None:
        refuse_over_cap(path, now)
    await _write_row(session, path, version_of(content))
    await _change_file(session, path, content, was=was, summary=summary)


async def _change_file(
    session: AsyncSession, path: str, content: bytes | None, *, was: bytes | None, summary: str
) -> None:
    files = brain_files(session)

    def take_back() -> None:
        # Changed since: it is someone else's now
        with suppress(ReadAgainError):
            files.change(path, was, was=content, summary="take back what was not kept")

    def change() -> None:
        files.change(path, content, was=was, summary=summary)
        # Here, not after the wait: a cancellation meanwhile is raised by it, and the file has changed
        on_failure(session, take_back)

    await in_files(change)


def wrote_pages(changes: Sequence[RecordedChange]) -> bool:
    return any(change.table_name == BrainPage.__tablename__ for change in changes)


async def put_back(session: AsyncSession, changes: Sequence[RecordedChange], summary: str) -> None:
    """After an undo restored the rows: each page's file is again the version its row names, in one commit."""
    ids = [change.row_id for change in changes if change.table_name == BrainPage.__tablename__]
    added = [
        str(change.after["path"])
        for change in changes
        if change.row_id in ids and change.before is None and change.after is not None
    ]
    query = select(BrainPage.path, BrainPage.version).where(BrainPage.id.in_(ids))
    versions: dict[str, str | None] = dict.fromkeys(added)
    versions |= {row.path: row.version for row in (await session.execute(query)).all()}
    files = brain_files(session)
    written: dict[str, tuple[bytes | None, bytes | None]] = {}

    def restore() -> None:
        for path, version in versions.items():
            was, content = files.read(path), None if version is None else files.repo.content(version)
            files.write(path, content, was=was)
            written[path] = was, content
        files.repo.commit(Area.BRAIN, summary, within=tuple(versions))

    def take_back() -> None:
        for path, (was, content) in written.items():
            with suppress(ReadAgainError):
                files.write(path, was, was=content)
        files.repo.commit(Area.BRAIN, "take back what was not kept", within=tuple(versions))

    on_failure(session, take_back)
    await in_files(restore)
