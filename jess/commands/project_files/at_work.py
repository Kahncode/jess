"""
What a run is given of a file it works on, beside its words (features §15).

It is what people wrote about it, and what you changed in it since Jess's last version.
"""

import asyncio
import difflib
import io
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.project_files.choosing import place_for
from jess.commands.project_files.of_runs import file_of_run
from jess.commands.project_files.places import DRIVE, NoSuchProjectFileError, Outside, place_of
from jess.commands.project_files.rows import project, rows_of, settle
from jess.commands.runs.leases import HeldRun
from jess.data_files import OpenFile
from jess.db.project_file_models import ProjectFile

_MOST_COMPARED, _MOST_SHOWN = 300_000, 8_000
_CHANGED = "It changed since your last version, and I can't show how: read it whole"


@dataclass(frozen=True)
class AtWork:
    row: ProjectFile
    # None: it is in no account
    outside: Outside | None
    # As a diff. None: nothing did
    changes: str | None


async def look_again(session: AsyncSession, project_id: UUID) -> None:
    """Record what changed in Drive since. In Jess, nothing does by itself."""
    of_project = await project(session, project_id)
    if DRIVE in {await place_for(session, of_project), *(each.place for each in await rows_of(session, project_id))}:
        await settle(session, project_id, only=DRIVE)


async def file_at_work(session: AsyncSession, held: HeldRun, file_id: UUID) -> AtWork:
    """As it is now."""
    row = await file_of_run(session, held, file_id)
    await look_again(session, row.project_id)
    row = await file_of_run(session, held, file_id)
    outside = await place_of(session, row.place).outside(row.project_id, row.path)
    changes = None if outside is None or row.made_by == "jess" else await _changes(session, row)
    return AtWork(row, outside, changes)


async def _changes(session: AsyncSession, row: ProjectFile) -> str | None:
    place, whole = place_of(session, row.place), (row.project_id, row.path)
    mine = next((each for each in await place.versions(*whole) if each.made.by == "jess"), None)
    if mine is None:
        return None
    try:
        before, now = await place.read(*whole, mine.id), await place.read(*whole, row.version)
    except NoSuchProjectFileError:
        return _CHANGED
    return await asyncio.to_thread(_compared, before, now)


def _compared(before: OpenFile, now: OpenFile) -> str:
    with before.file, now.file:
        if max(before.size, now.size) > _MOST_COMPARED:
            return _CHANGED
        try:
            was, is_now = (io.TextIOWrapper(each.file, encoding="utf-8").read().splitlines() for each in (before, now))
        except UnicodeDecodeError:
            return _CHANGED
    lines = difflib.unified_diff(was, is_now, "your last version", "now", lineterm="", n=1)
    said = "\n".join(lines)
    return said if len(said) <= _MOST_SHOWN else f"{said[:_MOST_SHOWN]}\n…and more"
