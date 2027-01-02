"""
The places' lists, read every day: the prices calls are paid at, and whether a model of yours is ending (D160).

Its first run turns on the monthly look at models too.
"""

from datetime import UTC, datetime, time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.layer import CommandError
from jess.commands.models.look import ROUTINE as MONTHLY_LOOK
from jess.commands.models.look import tell_endings
from jess.commands.models.places import NEEDS_PLACE
from jess.commands.models.prices import read_prices
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.secrets.client import SecretsClient
from jess.settings import get_settings

_READ_AGAIN_AT = time(4)


async def _script(session: AsyncSession) -> Outcome:
    client = SecretsClient(get_settings().secrets)
    try:
        count = await read_prices(session, client)
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    finally:
        await client.close()
    await tell_endings(session)
    await try_first(session, MONTHLY_LOOK, datetime.now(UTC))
    return Outcome(result=RunResult.SILENT, output=f"Read the prices of {count} models")


def _next_read(after: datetime) -> datetime:
    today = datetime.combine(after.date(), _READ_AGAIN_AT, after.tzinfo)
    return today if today > after else today + timedelta(days=1)


ROUTINE = register_routine(
    Routine(
        name="models.prices",
        label="the reading of the models' prices",
        script=_script,
        next_time=_next_read,
        needs=(NEEDS_PLACE,),
    )
)
