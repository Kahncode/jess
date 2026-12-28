"""
Confirming something with a passkey you have, while signed in (tech §1.9, D175): adding another, or going back to a time.

An open session isn't enough for these: whoever finds Jess open has one. Any passkey that signs in confirms.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.access.passkeys import Challenge, Purpose, RelyingParty, check_answer, take_challenge
from jess.commands import CommandError
from jess.db.database import Database


class PasskeyRefusedError(CommandError):
    status = HTTPStatus.FORBIDDEN
    code = "passkey_refused"

    def __init__(self) -> None:
        super().__init__("The passkey's answer was refused, so nothing changed: try again")


async def confirmed(  # noqa: PLR0913 - the question, its answer, and what checks it
    database: Database,
    session: AsyncSession,
    rp: RelyingParty,
    purpose: Purpose,
    *,
    challenge_id: UUID,
    credential: dict[str, Any],
) -> Challenge:
    """
    The question this answers, once one of Jess's passkeys answered it. PasskeyRefusedError otherwise.

    A question takes one answer, right or wrong: it is taken in a transaction of its own, since a refusal rolls the
    write's back.
    """
    async with database.transaction() as taking:
        challenge = await take_challenge(taking, challenge_id, purpose)
    if challenge is None or await check_answer(session, rp, challenge.value, credential) is None:
        raise PasskeyRefusedError
    return challenge
