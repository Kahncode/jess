"""
Deleting a dump (tech §4.8): 30 days after its last answer, or at once when you ask. What became of each piece stays.

A job deletes it, and the row says so only once all of it is gone: the worker's loop (`jess.worker.imports`) queues it
again as long as it is due, so one cut short is finished.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.imports.folder import Dumps
from jess.commands.imports.views import ImportState, get_import
from jess.commands.layer import Actor, record_entry
from jess.db.import_models import ImportPiece, ImportRow
from jess.jobs import defer, job
from jess.jobs.repeated import forget_ended, queued_values

KEPT_FOR = timedelta(days=30)
_JOB = "imports.delete"


async def ask_to_delete(session: AsyncSession, import_id: UUID) -> None:
    """At once, whatever is still to answer."""
    row = await get_import(session, import_id, lock=True)
    if row.deleted_at is not None or row.delete_asked:
        return
    values: dict[str, Any] = {"delete_asked": True}
    if row.state != ImportState.READY:
        # Nothing reads it any more
        why = "You deleted it before I had read it"
        values |= {"state": ImportState.FAILED, "failure": "dump_deleted", "why": why}
    await session.execute(update(ImportRow).where(ImportRow.id == import_id).values(**values))
    await record_entry(session, actor=Actor.YOU, summary=f"Deleted the files imported from {row.source}")
    await defer(session, delete_dump, import_id=str(import_id))


def _is_due(now: datetime) -> ColumnElement[bool]:
    piece, before = ImportPiece, now - KEPT_FOR
    of_this = piece.import_id == ImportRow.id
    waits = select(piece.id).where(of_this, piece.decision.is_(None), piece.left_out.is_(False)).exists()
    stopped = ImportRow.going.is_not_distinct_from("stopped")
    last_answer = select(func.max(piece.decided_at)).where(of_this).scalar_subquery()
    return and_(
        ImportRow.deleted_at.is_(None),
        or_(
            ImportRow.delete_asked,
            # It is to be added again
            ImportRow.state == ImportState.FAILED,
            and_(ImportRow.state.in_((ImportState.UPLOADING, ImportState.FETCHING)), ImportRow.created_at < before),
            and_(
                ImportRow.state == ImportState.READY,
                or_(~waits, stopped),
                func.greatest(ImportRow.read_at, last_answer) < before,
            ),
        ),
    )


@job(name=_JOB)
async def delete_dump(session: AsyncSession, import_id: str) -> None:
    this = ImportRow.id == UUID(import_id)
    now = await database_now(session)
    query = select(ImportRow.id).where(this, _is_due(now)).with_for_update()
    if (await session.execute(query)).first() is None:
        return
    await asyncio.to_thread(Dumps.configured().of(UUID(import_id)).delete)
    await session.execute(update(ImportRow).where(this).values(deleted_at=now))


async def queue_deleting(session: AsyncSession, now: datetime) -> list[UUID]:
    """Queue a job for each dump that is due, unless its last one still waits. The imports."""
    await forget_ended(session, _JOB)
    queued = await queued_values(session, _JOB, "import_id")
    found = (await session.execute(select(ImportRow.id).where(_is_due(now)).order_by(ImportRow.id))).scalars()
    due = [each for each in found if str(each) not in queued]
    for import_id in due:
        await defer(session, delete_dump, import_id=str(import_id))
    return due


async def delete_left_behind(session: AsyncSession) -> None:
    """
    The folders no dump needs: what a job wrote as its dump was deleted, and that of an import that went away.

    Going back to a time takes the rows added since, and undoing it brings them back: those wait as long as any.
    """
    there = await asyncio.to_thread(Dumps.configured().all)
    rows = await session.execute(select(ImportRow.id, ImportRow.deleted_at).where(ImportRow.id.in_(there)))
    known = {each.id: each.deleted_at for each in rows}
    for import_id, seconds in there.items():
        gone = known[import_id] is not None if import_id in known else seconds > KEPT_FOR.total_seconds()
        if gone:
            await asyncio.to_thread(Dumps.configured().of(import_id).delete)
