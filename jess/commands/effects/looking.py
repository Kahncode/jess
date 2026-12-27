"""
An effect cut short whose service can tell what became of it (tech §1.5): it is looked for there before anything is said.

`Effect.was_made` looks. Found, the effect is done, as if its answer had come. Not found, nobody can tell: it may still
arrive, so a card asks you, and nothing is ever made again.
"""

import asyncio
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from jess.commands.effects.actions import EFFECTS, Doing, Effect, EffectRef
from jess.commands.effects.journal import read_effect
from jess.commands.secrets.client import SecretsClient
from jess.db.effect_models import EffectRow
from jess.jobs import Work, long_job
from jess.settings import get_settings
from shared.core.logging import get_logger

# The service's clock and ours needn't agree
_MARGIN = timedelta(minutes=2)
# What was just made may take a moment to be there
_TRIES, _BETWEEN_SECONDS = 3, 2


def can_look(action: str) -> bool:
    return action in EFFECTS and EFFECTS[action].can_look


async def is_there(effect: Effect, doing: Doing, since: datetime) -> bool:
    """Whether it was made after all. False also when the service can't say."""
    if not effect.can_look:
        return False
    for left in range(_TRIES - 1, -1, -1):
        try:
            if await effect.was_made(doing, since - _MARGIN):
                return True
        except Exception as error:  # noqa: BLE001 - whatever stops it, the card says that nobody knows
            get_logger().warning("What became of an effect can't be read", action=effect.action, error=repr(error))
            return False
        if left:
            await asyncio.sleep(_BETWEEN_SECONDS)
    return False


@long_job(name="effects.look_for")
async def look_for(work: Work, effect_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await settle_one(work, client, UUID(effect_id))
    finally:
        await client.close()


async def settle_one(work: Work, client: SecretsClient, effect_id: UUID) -> None:
    """End one left running by a run or a process that was stopped."""
    from jess.commands.effects.doing import end  # noqa: PLC0415 - which looks with this module

    async with work.transaction() as session:
        row = await read_effect(session, effect_id)
        if row is None or row.state != "running" or row.started_at is None:
            return
        effect = EffectRef(action=row.action, arguments=row.arguments).build()
        since, user_id = row.started_at, row.user_id
    found = await is_there(effect, Doing(work, client, user_id, str(effect_id)), since)
    async with work.transaction() as session:
        # You, or another try, may have ended it meanwhile
        still = select(EffectRow.id).where(EffectRow.id == effect_id, EffectRow.state == "running").with_for_update()
        if (await session.execute(still)).first() is not None:
            await end(session, effect_id, "done" if found else "uncertain", None if found else "I was cut off")
