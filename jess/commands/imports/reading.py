"""
Reading a dump (tech §4.8): unpacked, then what is in each file, beside what the earlier dumps of its source held.

One job at a time, which holds a lease it renews as it goes. One cut short, as by an update, leaves it to run out: the
worker's loop (`jess.worker.imports`) then has it read again, from the start. Nothing of it is written before it is all
read, in one transaction. No model is called.
"""

import asyncio
import hashlib
import time
import uuid
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import insert, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.imports.comparing import NewPiece, compare
from jess.commands.imports.content import is_csv
from jess.commands.imports.folder import Dump, Dumps
from jess.commands.imports.views import MISSING, SAY_MISSING, ImportState
from jess.db.import_models import ImportFile, ImportPiece, ImportRow
from jess.db.user import require_user
from jess.jobs import Work, defer, long_job
from jess.jobs.repeated import forget_ended, queued_values
from jess.parsing.archives import Sifting, Unpacked, Unpacking
from jess.parsing.keys import find_secrets, without_keys
from jess.parsing.model import Asked, ParseError, Problem, Sifted, Thing
from shared.core.logging import get_logger

LEASE = timedelta(minutes=10)
_RENEW_SECONDS = 60.0
# A dump that stops the worker itself isn't read for ever
_TRIES = 3
MOST_PIECES = 100_000
_LONGEST_PATH = 1000
_JOB = "imports.read"


class _LostError(Exception):
    """It was deleted, or another job reads it."""


@dataclass
class _Lease:
    work: Work
    import_id: UUID
    lease: UUID
    renewed: float

    async def beat(self) -> None:
        if time.monotonic() - self.renewed < _RENEW_SECONDS:
            return
        async with self.work.transaction() as session:
            await self.hold(session)
        self.renewed = time.monotonic()

    async def hold(self, session: AsyncSession) -> None:
        """Still ours, for another while: until the transaction ends, nobody takes it."""
        until = await database_now(session) + LEASE
        ours = (ImportRow.id == self.import_id, ImportRow.lease == self.lease, ImportRow.delete_asked.is_(False))
        held = await session.execute(update(ImportRow).where(*ours).values(lease_until=until).returning(ImportRow.id))
        if held.first() is None:
            raise _LostError


@long_job(name=_JOB)
async def read_dump(work: Work, import_id: str) -> None:
    this = UUID(import_id)
    async with work.transaction() as session:
        if (lease := await _take(session, this)) is None:
            return
        files = (
            await session.execute(
                select(ImportFile.number, ImportFile.name, ImportFile.size_bytes)
                .where(ImportFile.import_id == this)
                .order_by(ImportFile.number)
            )
        ).all()
    held = _Lease(work, this, lease, time.monotonic())
    dump = Dumps.configured().of(this)
    try:
        if not await asyncio.to_thread(lambda: all(dump.received(number) == size for number, _, size in files)):
            # Gone since, as after going back to a time
            await _fail(held, MISSING, SAY_MISSING)
            return
        pieces = await _sift(dump, await _unpack(dump, [(number, name) for number, name, _ in files], held), held)
        await _write(held, pieces)
    except ParseError as error:
        await _fail(held, error.code, str(error))
    except _LostError:
        get_logger().info("An import was left to another, or deleted, while it was read")
        return
    await asyncio.to_thread(dump.end_unpacking)


async def queue_reading(session: AsyncSession, import_id: UUID) -> None:
    await defer(session, read_dump, import_id=str(import_id))


async def _take(session: AsyncSession, import_id: UUID) -> UUID | None:
    now = await database_now(session)
    query = select(ImportRow).where(ImportRow.id == import_id).with_for_update()
    row = (await session.execute(query)).scalar_one_or_none()
    if row is None or row.state != ImportState.READING or row.delete_asked:
        return None
    if row.lease_until is not None and row.lease_until > now:
        return None
    if row.tries >= _TRIES:
        error = ParseError(Problem.STOPPED)
        values = {"state": ImportState.FAILED, "failure": error.code, "why": str(error)}
        await session.execute(update(ImportRow).where(ImportRow.id == import_id).values(**values))
        return None
    lease = uuid.uuid7()
    values = {"lease": lease, "lease_until": now + LEASE, "tries": row.tries + 1}
    await session.execute(update(ImportRow).where(ImportRow.id == import_id).values(**values))
    return lease


async def _fail(held: _Lease, code: str, why: str) -> None:
    async with held.work.transaction() as session:
        await held.hold(session)
        values = {"state": ImportState.FAILED, "failure": code, "why": why, "lease": None, "lease_until": None}
        await session.execute(update(ImportRow).where(ImportRow.id == held.import_id).values(**values))


async def _unpack(dump: Dump, files: list[tuple[int, str]], held: _Lease) -> list[Unpacked]:
    await asyncio.to_thread(dump.start_unpacking)
    unpacking = Unpacking(dump.files, held.beat)
    for number, name in files:
        await unpacking.add(await asyncio.to_thread(_copy_of, dump, number), name)
    return unpacking.found


def _copy_of(dump: Dump, number: int) -> Path:
    """Another name of the same file: what was added stays until all is read, for a job that starts again."""
    added, link = dump.added / str(number), dump.files / f"added-{number}"
    if not added.exists():
        # Nothing was sent of an empty one
        dump.added.mkdir(parents=True, exist_ok=True)
        added.touch()
    link.hardlink_to(added)
    return link


async def _sift(dump: Dump, files: list[Unpacked], held: _Lease) -> list[NewPiece]:
    pieces: list[NewPiece] = []
    async with Sifting() as sifting:
        for each in files:
            await held.beat()
            path = dump.file(each.number)
            try:
                sifted = await sifting.ask(path, Asked(is_csv=is_csv(each.path)))
            except ParseError as error:
                if error.code == Problem.CANT_CONFINE:
                    raise
                # One that can't be read is still one of the things there
                sha256 = await asyncio.to_thread(_digest, path)
                sifted = Sifted(media_type="application/octet-stream", readable=False, things=[Thing(sha256=sha256)])
            pieces += [_piece(each, sifted, thing) for thing in sifted.things]
            if len(pieces) > MOST_PIECES:
                raise ParseError(Problem.TOO_MUCH_INSIDE)
    return pieces


def _piece(file: Unpacked, sifted: Sifted, thing: Thing) -> NewPiece:
    path = without_keys(file.path, find_secrets(file.path))
    path = "".join(each if each.isprintable() else "�" for each in path)[:_LONGEST_PATH]
    return NewPiece(file=file.number, path=path, media_type=sifted.media_type, readable=sifted.readable, thing=thing)


def _digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


async def _write(held: _Lease, pieces: list[NewPiece]) -> None:
    async with held.work.transaction() as session:
        await held.hold(session)
        source = (await session.execute(select(ImportRow.source).where(ImportRow.id == held.import_id))).scalar_one()
        # Two dumps of one source are compared one after the other
        lock = {"lock": f"import:{await require_user(session)}:{source.casefold()}"}
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:lock, 0))"), lock)
        shared = {"user_id": await require_user(session), "import_id": held.import_id}
        rows = [shared | each for each in await compare(session, source, pieces)]
        if rows:
            await session.execute(insert(ImportPiece), rows)
        values = {"state": ImportState.READY, "read_at": await database_now(session), "lease": None}
        await session.execute(
            update(ImportRow).where(ImportRow.id == held.import_id).values(**values, lease_until=None)
        )


async def queue_interrupted(session: AsyncSession) -> list[UUID]:
    """Queue again each dump whose job was cut short, unless one waits already. The imports."""
    await forget_ended(session, _JOB)
    queued = await queued_values(session, _JOB, "import_id")
    now = await database_now(session)
    query = select(ImportRow.id).where(
        ImportRow.state == ImportState.READING,
        or_(ImportRow.lease_until.is_(None), ImportRow.lease_until < now),
    )
    cut = [each for each in (await session.execute(query)).scalars() if str(each) not in queued]
    for import_id in cut:
        await queue_reading(session, import_id)
    return cut
