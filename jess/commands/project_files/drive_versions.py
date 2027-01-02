"""
The versions of files in Drive as Jess names them, and who made each (`drive_versions`).

A name is the file's id and Google's revision: `<file>:<revision>`, with `.1` after a rename, which Google counts as no
revision. One that Jess didn't make is yours, and may hold anyone's words, unless it holds the very same as one it did.
"""

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.project_files.places import Kept, Made, Version
from jess.db.project_drive_models import DriveVersion
from jess.db.user import require_user
from jess.providers.files import WrittenFile
from jess.providers.project_files import FileInFolder, FileVersion

OUTSIDE = Made("you", untrusted=True)


def file_of(version: str) -> str:
    return version.partition(":")[0]


def revision_of(version: str) -> str:
    """As Google names it."""
    return version.partition(":")[2].partition(".")[0]


def first_name(file: FileInFolder | WrittenFile) -> str:
    return f"{file.external_id}:{file.version}"


async def known_versions(session: AsyncSession, file_ids: Iterable[str]) -> dict[str, list[DriveVersion]]:
    """Those Jess made of each file, the oldest first."""
    query = select(DriveVersion).where(DriveVersion.file_id.in_(list(file_ids))).order_by(DriveVersion.id)
    found: dict[str, list[DriveVersion]] = {}
    for row in (await session.execute(query)).scalars():
        found.setdefault(row.file_id, []).append(row)
    return found


def version_now(file: FileInFolder, rows: Sequence[DriveVersion], known: str | None) -> str:
    """`known`: the one the caller has, which it still is while it holds the same."""
    if known is not None and any(row.version == known and row.md5 == file.md5 for row in rows):
        return known
    now = first_name(file)
    return next((row.version for row in reversed(rows) if row.version.partition(".")[0] == now), now)


def kept_now(path: str, file: FileInFolder, rows: Sequence[DriveVersion], known: str | None) -> Kept:
    version = version_now(file, rows, known)
    return Kept(path, version, file.size, next((_made(row) for row in rows if row.version == version), None))


async def keep_version(
    session: AsyncSession, file: FileInFolder | WrittenFile, made: Made, summary: str, name: str = ""
) -> str:
    version = name or first_name(file)
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "file_id": file.external_id}
    values |= {"version": version, "md5": file.md5 or "", "summary": summary}
    values |= {"made_by": made.by, "untrusted": made.untrusted}
    await session.execute(insert(DriveVersion).values(**values).on_conflict_do_nothing())
    return version


async def name_after_rename(session: AsyncSession, file: FileInFolder) -> str:
    first = first_name(file)
    same = DriveVersion.file_id == file.external_id, func.split_part(DriveVersion.version, ".", 1) == first
    count = (await session.execute(select(func.count()).where(*same, DriveVersion.version != first))).scalar_one()
    return f"{first}.{count + 1}"


def all_versions(file_id: str, there: Sequence[FileVersion], rows: Sequence[DriveVersion]) -> list[Version]:
    """Those Google still has, the newest first."""
    listed: list[Version] = []
    for each in reversed(there):
        first = f"{file_id}:{each.id}"
        mine = [row for row in reversed(rows) if row.version.partition(".")[0] == first]
        listed += [Version(row.version, row.created_at, _made(row), row.summary) for row in mine]
        if not any(row.version == first for row in mine):
            same = next((_made(row) for row in rows if row.md5 and row.md5 == each.md5), OUTSIDE)
            listed.append(Version(first, each.at, same, "saved in Drive"))
    return listed


def _made(row: DriveVersion) -> Made:
    return Made(row.made_by, row.untrusted)
