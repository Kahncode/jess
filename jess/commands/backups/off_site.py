"""
Every hour: what changed in the local backups, copied to your bucket (tech §2.8, D63).

`secrets` does the copy, as it alone holds the bucket's key: this asks for it and reads how it went, so a copy that
fails shows in Automations and in the Inbox like any failed routine. The worker turns it on once there is a bucket.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.secrets.client import SecretNotFoundError, SecretsClient
from jess.commands.secrets.inventory import SecretView
from jess.commands.secrets.reconnect import needs_secret, register_test
from jess.db.user import require_user
from jess.settings import get_settings
from shared.secrets_contract import CopyProblem

# The connection of the bucket's key, as `secrets` saves it (`jess_secrets.bucket`)
CONNECTION = "backups"
BUCKET = needs_secret(CONNECTION, "the backup bucket")
_WHY = {
    CopyProblem.REFUSED: "The bucket refuses my key, or what I send",
    CopyProblem.NO_ANSWER: "The bucket doesn't answer",
    CopyProblem.LOCAL: "I can't read the backups on this server: see the log of the secrets container",
}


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
    try:
        bucket = await secrets.copy_to_bucket(await require_user(session))
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=f"The backups could not be copied to your bucket: {error}")
    if bucket.copying:
        return Outcome(result=RunResult.SILENT, output="Still copying the backups to your bucket")
    if bucket.problem is not None:
        return Outcome(result=RunResult.FAILED, output=_WHY[bucket.problem])
    return Outcome(result=RunResult.SILENT, output="Your bucket has every backup")


async def _script(session: AsyncSession) -> Outcome:
    secrets = SecretsClient(get_settings().secrets)
    try:
        return await copy_off_site(session, secrets)
    finally:
        await secrets.close()


ROUTINE = register_routine(
    Routine(
        name="backups.off_site",
        label="the copy of your backups to your bucket",
        script=_script,
        next_time=next_copy,
        needs=(BUCKET,),
    )
)
