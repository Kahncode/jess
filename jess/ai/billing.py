"""What every call of a model shares, whatever it sends (tech §4.7): its reservation, settled once, and its failures."""

import asyncio
from dataclasses import dataclass, field, replace
from decimal import Decimal
from uuid import UUID

from jess.ai.failures import ModelCallError, ModelDownError, NoModelKeyError, PlaceDownError, RequestRefusedError
from jess.commands.costs.ledger import Used, settle
from jess.commands.layer import CommandError
from jess.commands.secrets.refusals import (
    AddressNotAllowedError,
    NoAnswerError,
    NotSentError,
    SecretNotFoundError,
    SecretsUnavailableError,
    VaultCannotOpenError,
)
from jess.db.database import Database
from shared.core.logging import get_logger

# What a failure of `secrets` is to the caller; any other is VaultUnreachableError
FAILED: dict[type[CommandError], type[ModelCallError]] = {
    NoAnswerError: ModelDownError,
    NotSentError: PlaceDownError,
    SecretNotFoundError: NoModelKeyError,
    AddressNotAllowedError: RequestRefusedError,
}
# Exactly these: nothing left, so nothing is billed. After any other failure, the model may have got the request
NOT_SENT = frozenset(
    {NotSentError, SecretNotFoundError, AddressNotAllowedError, VaultCannotOpenError, SecretsUnavailableError}
)


@dataclass
class Bill:
    """One reservation, settled once, even when what waits for it is cancelled meanwhile."""

    database: Database
    user: UUID
    entry_id: UUID
    # Of a place whose calls cost nothing: what it used is noted all the same
    free: bool = False
    _settling: asyncio.Task[None] | None = field(default=None, init=False)

    async def settle(self, used: Used) -> None:
        used = replace(used, cost=Decimal(0)) if self.free else used
        if self._settling is None:
            self._settling = asyncio.create_task(self._write(used))
        await asyncio.shield(self._settling)

    async def _write(self, used: Used) -> None:
        try:
            async with self.database.transaction(user_id=self.user) as session:
                await settle(session, self.entry_id, used)
        except Exception as error:  # noqa: BLE001 - it keeps counting at its most, and the answer stands
            get_logger().warning("A call could not be settled", entry=str(self.entry_id), error=type(error).__name__)
