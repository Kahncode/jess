"""
The files of sources in the backups (tech §2.8, §2.9), and back from them.

A file never changes, so each is copied once: when it is added, and each night for one that was missed. Going back to a
time or a restore brings back the rows alone: whichever file a row then lacks comes back from its copy, when the worker
starts. A file no row has any more leaves `sources/`, once it is copied: going back may be undone.
"""

import asyncio
from contextlib import suppress

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.sources.deleting import has_source
from jess.commands.sources.files import Copies, DamagedCopyError, SourceFiles
from jess.commands.sources.views import lock_file, used_files
from shared.core.logging import get_logger


async def bring_back_missing(session: AsyncSession) -> int:
    """How many files a source has that are nowhere: their sources say so when they are opened."""
    if (copies := Copies.configured()) is None:
        return 0
    lost = 0
    for sha256 in await used_files(session):
        try:
            lost += not await asyncio.to_thread(copies.bring_back, sha256)
        except DamagedCopyError:
            lost += 1
    if lost:
        get_logger().error("Some files of sources are missing, and in no backup here", files=lost)
    return lost


async def back_up_files(session: AsyncSession) -> str | None:
    """Each night: what is wrong, in words, None when every file is copied."""
    try:
        if (copies := Copies.configured()) is None:
            return "There is no folder for the backups of the files you added"
        lost = await bring_back_missing(session)
        used, damaged = await used_files(session), 0
        for sha256 in used:
            try:
                await asyncio.to_thread(copies.keep, sha256)
            except FileNotFoundError:
                continue  # counted among the lost
            except DamagedCopyError:
                damaged += 1
        await _leave_out(session, copies, used)
    except (OSError, CommandError) as error:
        return f"The files you added could not be backed up: {error}"
    problems = [
        f"{count} of the files you added are {what}, and in no backup on this server"
        for count, what in ((lost, "missing"), (damaged, "damaged"))
        if count
    ]
    return ". ".join(problems) or None


async def _leave_out(session: AsyncSession, copies: Copies, used: set[str]) -> None:
    files = SourceFiles.configured()
    for sha256 in await asyncio.to_thread(files.left_behind, used):
        # One added again right now waits for this, then is saved anew
        await lock_file(session, sha256)
        if not await has_source(session, sha256):
            # One damaged was no whole upload: nothing to keep
            with suppress(DamagedCopyError):
                await asyncio.to_thread(copies.keep, sha256)
            await asyncio.to_thread(files.delete, sha256)
    await asyncio.to_thread(copies.tidy, used)
