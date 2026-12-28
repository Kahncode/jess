"""
Every hour: what changed in the local backups, copied to your bucket (tech §2.8, D63).

The database's last changes are saved first, so each copy has everything up to its start (`saving`).

`secrets` does the copy, as it alone holds the bucket's key: this asks for it and reads how it went, so a copy that
fails shows in Automations, and in the Inbox as one card, whatever stops it. The worker turns it on once there is a
bucket. After each copy that worked, the size there is watched (`size_watch`).
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.saving import ChangesNotSavedError, save_changes
from jess.commands.backups.size_watch import watch_size
from jess.commands.decisions.templates import ChoosePayload, Option
from jess.commands.layer import CommandError
from jess.commands.runs.cards import TRY_NOW, as_markdown, day, when
from jess.commands.runs.failing import last_worked
from jess.commands.runs.registry import Failing, Outcome, Routine, RunResult, register_routine
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView
from jess.commands.secrets.reconnect import needs_secret, register_test
from jess.commands.secrets.refusals import SecretNotFoundError
from jess.db.user import require_user
from jess.settings import get_settings
from shared.core.logging import get_logger
from shared.secrets_contract import BucketView, CopyProblem

# The connection of the bucket's key, as `secrets` saves it (`jess_secrets.bucket`)
CONNECTION = "backups"
NAME = "backups.off_site"
# The answer that opens the bucket's setup, for a new key (web/src/routes/inbox/backup-cards.tsx)
REPLACE_KEY = "replace_key"
BUCKET = needs_secret(CONNECTION, "the backup bucket")
_WHY = {
    CopyProblem.REFUSED: "The bucket refuses my key",
    CopyProblem.NO_ANSWER: "The bucket doesn't answer",
    CopyProblem.LOCAL: "I can't read the backups on this server",
}
_NOT_SAVED = "I can't save my last changes on this server"
_ON_THIS_SERVER = {_WHY[CopyProblem.LOCAL], _NOT_SAVED}


def next_copy(after: datetime) -> datetime:
    """The next round time: every hour on the hour, unless the server's settings say otherwise."""
    every = timedelta(minutes=get_settings().backups.off_site_every_minutes)
    midnight = after.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + ((after - midnight) // every + 1) * every


async def bucket_works(client: SecretsClient, user: UUID, secret: SecretView) -> bool:
    """The key's test call: `secrets` saves a bucket only once it passed the setup's test, so one it holds works."""
    try:
        return (await client.bucket(user)).secret_id == secret.id
    except SecretNotFoundError:
        return False


register_test(CONNECTION, bucket_works)


async def copy_off_site(session: AsyncSession, secrets: SecretsClient) -> Outcome:
    saved_to, not_saved = None, None
    if get_settings().backups.database is not None:
        try:
            saved_to = await save_changes(session)
        except ChangesNotSavedError as error:  # what is saved already goes all the same
            not_saved = str(error)
    try:
        bucket = await secrets.copy_to_bucket(await require_user(session), saved_to)
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=f"My vault doesn't answer\n{error}")
    # Even while it tries again: until something reaches the bucket, what stopped the last copy still does
    if bucket.problem is not None:
        return Outcome(result=RunResult.FAILED, output=f"{_WHY[bucket.problem]}\n{bucket.problem_detail or ''}".strip())
    if not_saved is not None:
        return Outcome(result=RunResult.FAILED, output=f"{_NOT_SAVED}\n{not_saved}")
    if bucket.copying:
        return Outcome(result=RunResult.PROGRESS, output="Still copying the backups to your bucket")
    await _watch_size(session, secrets, bucket)
    return Outcome(result=RunResult.SILENT, output="Your bucket has every backup")


async def _watch_size(session: AsyncSession, secrets: SecretsClient, bucket: BucketView) -> None:
    """The copy worked whatever becomes of this: it is tried again after the next one."""
    try:
        async with session.begin_nested():
            await watch_size(session, secrets, bucket)
    except CommandError as error:
        get_logger().warning("The size of the backups could not be watched", error=str(error))


async def failure_card(session: AsyncSession, failing: Failing) -> ChoosePayload:
    """What stops the copies, and what would be lost with the server. Replace the key opens the bucket's setup."""
    title = "Backups to your bucket "
    if failing.how == "lasting":
        title += f"have failed since {await day(session, failing.since)}"
    else:
        title += f"failed {failing.how}"
    why = failing.output.partition("\n")[0]
    copied_at = await last_worked(session, NAME)
    lost = f"what changed since {await when(session, copied_at)}" if copied_at else "everything on it"
    here = "" if why in _ON_THIS_SERVER else "Backups on this server go on. "
    since = await when(session, failing.since)
    line = f"{why} since {since}. {here}If the server were lost now, you'd lose {lost}."
    options = [Option(key=TRY_NOW, label="Try it now"), Option(key=REPLACE_KEY, label="Replace the key")]
    return ChoosePayload(title=title, line=as_markdown(line), options=options)


async def _script(session: AsyncSession) -> Outcome:
    secrets = SecretsClient(get_settings().secrets)
    try:
        return await copy_off_site(session, secrets)
    finally:
        await secrets.close()


ROUTINE = register_routine(
    Routine(
        name=NAME,
        label="the copy of your backups to your bucket",
        script=_script,
        next_time=next_copy,
        needs=(BUCKET,),
        failure_card=failure_card,
    )
)
