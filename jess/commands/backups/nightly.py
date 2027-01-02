"""
Every night: what you changed by hand in the brain and in how you write committed, the data folder's bundle with the large files beside it, the files you added, the vault's snapshot, and a check that the database's backups go on (tech §2.8).

The database's own full backup is made an hour before by the `backups` container, which Jess can't ask anything: this
only reads that it happened, so a backup that stops shows in Automations and in the Inbox like any failed routine. Each
part is tried whatever became of the others. The worker turns the routine on by itself (`jess.worker.first_backup`).
"""

import asyncio
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.read import database_backups
from jess.commands.brain.recorded import settle
from jess.commands.layer import CommandError
from jess.commands.library import recorded as library
from jess.commands.project_files import rows as project_files
from jess.commands.runs.registry import Need, Outcome, Routine, RunResult, register_routine
from jess.commands.secrets.client import SecretsClient
from jess.commands.skills import recorded as skills
from jess.commands.writing import kept as writing
from jess.data_repo import DataRepo, DataRepoError
from jess.settings import JessSettings, get_settings
from shared.backups import OBJECTS, DamagedObjectError, keep_object, nightly_file

AT = time(3, tzinfo=UTC)
# A night's full backup, and time to make up for one missed while the server was off
FULL_BACKUP_WITHIN = timedelta(hours=36)


def next_night(after: datetime) -> datetime:
    tonight = datetime.combine(after.astimezone(UTC).date(), AT)
    return tonight if tonight > after else tonight + timedelta(days=1)


async def back_up(session: AsyncSession, settings: JessSettings, secrets: SecretsClient, now: datetime) -> Outcome:
    from jess.commands.sources.keeping import back_up_files  # noqa: PLC0415 - sources use what uses the backups

    problems = [
        await _commit_outside_edits(session),
        await _back_up_data(settings, now),
        await back_up_files(session),
        await _back_up_vault(secrets),
        await _check_database(session, settings.backups.database, now),
    ]
    if failed := [problem for problem in problems if problem]:
        return Outcome(result=RunResult.FAILED, output=". ".join(failed))
    return Outcome(result=RunResult.SILENT, output="Backed up: the database, the vault and your files")


async def _commit_outside_edits(session: AsyncSession) -> str | None:
    """Before the bundle, which holds what is committed only."""
    try:
        await settle(session)
        await writing.settle(session)
        if await library.is_started(session):
            await library.settle(session)
        await skills.settle(session)
        await project_files.settle_all(session)
    except CommandError as error:
        return f"What you changed by hand in your files could not be committed: {error}"
    return None


async def _back_up_data(settings: JessSettings, now: datetime) -> str | None:
    root, folder = settings.data.root, settings.backups.data
    if root is None or folder is None:
        return "There is no folder for the backups of your files"

    def write() -> int:
        """How many of the large files are damaged, and so in no backup."""
        repo, damaged = DataRepo(root), 0
        with nightly_file(folder, "data.bundle", now) as bundle:
            repo.write_bundle(bundle)
            # After it, so that those of a save made meanwhile are there too, and before it takes its name: one in the
            # backups finds all it points at
            for sha256, path in repo.objects().items():
                try:
                    keep_object(path, folder / OBJECTS, sha256)
                except DamagedObjectError:
                    damaged += 1
        return damaged

    try:
        damaged = await asyncio.to_thread(write)
    except (OSError, DataRepoError) as error:
        return f"Your files could not be backed up: {error}"
    return f"{damaged} of the files of your projects are damaged, and in no backup on this server" if damaged else None


async def _back_up_vault(secrets: SecretsClient) -> str | None:
    try:
        await secrets.back_up()
    except CommandError as error:
        return f"The vault could not be backed up: {error}"
    return None


async def _check_database(session: AsyncSession, folder: Path | None, now: datetime) -> str | None:
    if folder is None:
        return "There is no folder for the database's backups"
    found = await database_backups(session, folder)
    if found.failing:
        return "The database's changes are not being saved: see the log of the postgres container"
    if found.full_at is None or found.full_at < now - FULL_BACKUP_WITHIN:
        return "The database has no full backup of last night: see the log of the backups container"
    return None


async def _script(session: AsyncSession) -> Outcome:
    settings = get_settings()
    secrets = SecretsClient(settings.secrets)
    try:
        return await back_up(session, settings, secrets, datetime.now(UTC))
    finally:
        await secrets.close()


async def _has_folders(session: AsyncSession) -> bool:  # noqa: ARG001
    return get_settings().backups.data is not None


ROUTINE = register_routine(
    Routine(
        name="backups.nightly",
        label="the nightly backup",
        script=_script,
        next_time=next_night,
        needs=(Need(what="the backups folder", present=_has_folders),),
    )
)
