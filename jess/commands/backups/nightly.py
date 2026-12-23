"""
Every night: the data folder's bundle, the vault's snapshot, and a check that the database's backups go on (tech §2.8).

The database's own full backup is made an hour before by the `backups` container, which Jess can't ask anything: this
only reads that it happened, so a backup that stops shows in Automations and in the Inbox like any failed routine. Each
part is tried whatever became of the others. The worker turns the routine on by itself (`jess.worker.first_backup`).
"""

import asyncio
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.read import database_backups
from jess.commands.layer import CommandError
from jess.commands.runs.registry import Need, Outcome, Routine, RunResult, register_routine
from jess.commands.runs.starting import try_routine
from jess.commands.secrets.client import SecretsClient
from jess.data_repo import DataRepo, DataRepoError
from jess.db.time_models import Run
from jess.settings import JessSettings, get_settings
from shared.backups import nightly_file

AT = time(3, tzinfo=UTC)
# A night's full backup, and time to make up for one missed while the server was off
FULL_BACKUP_WITHIN = timedelta(hours=36)
# Between two first tries, while none worked
TRY_AGAIN = timedelta(minutes=5)


def next_night(after: datetime) -> datetime:
    tonight = datetime.combine(after.astimezone(UTC).date(), AT)
    return tonight if tonight > after else tonight + timedelta(days=1)


async def back_up(session: AsyncSession, settings: JessSettings, secrets: SecretsClient, now: datetime) -> Outcome:
    problems = [
        await _back_up_data(settings, now),
        await _back_up_vault(secrets),
        await _check_database(session, settings.backups.database, now),
    ]
    if failed := [problem for problem in problems if problem]:
        return Outcome(result=RunResult.FAILED, output=". ".join(failed))
    return Outcome(result=RunResult.SILENT, output="Backed up: the database, the vault and your files")


async def _back_up_data(settings: JessSettings, now: datetime) -> str | None:
    root, folder = settings.data.root, settings.backups.data
    if root is None or folder is None:
        return "There is no folder for the backups of your files"

    def bundle() -> None:
        with nightly_file(folder, "data.bundle", now) as path:
            DataRepo(root).write_bundle(path)

    try:
        await asyncio.to_thread(bundle)
    except (OSError, DataRepoError) as error:
        return f"Your files could not be backed up: {error}"
    return None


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


async def try_first_backup(session: AsyncSession, now: datetime) -> bool:
    """
    Try the routine if it never worked, which turns it on once it does. Return whether it worked already.

    Turned off afterwards, it stays off: only a routine that never worked is tried.
    """
    tries = select(
        func.count().filter(Run.result.is_not(None), Run.result != RunResult.FAILED.value),
        func.count().filter(Run.status == "running"),
        func.max(Run.started_at),
    ).where(Run.routine == ROUTINE.name)
    worked, running, last = (await session.execute(tries)).one()
    if worked:
        return True
    if not running and (last is None or last <= now - TRY_AGAIN):
        await try_routine(session, ROUTINE.name)
    return False
