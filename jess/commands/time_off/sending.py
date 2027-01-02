"""
Nothing of a space that is off is sent without your yes (features §7b): what a trust rule allows asks first.

A run that answers a message of yours isn't held: you are there.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.deciding import Wanted, register_check
from jess.commands.series import clock
from jess.commands.time_off.away import off_now


@register_check
async def asks_while_off(session: AsyncSession, wanted: Wanted) -> str | None:
    if not wanted.declared.reaches_others or wanted.asker.message_at is not None:
        return None
    if wanted.declared.space_id not in await off_now(session, clock.now()):
        return None
    return "You were off when I wanted to send this, so I ask, whatever you let me do by myself"
