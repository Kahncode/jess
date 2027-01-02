"""
Calls of a model that keeps nothing of what it is sent: speech, the brain's search and reading aloud.

A call is reserved at the most it can cost before it leaves. One that answers whole (`ask`) is settled from what
OpenRouter says it cost; one passed on as it comes (`open`), by who reads it. Each
request asks for zero data retention. Every way it can fail is a `ModelCallError` (`jess.ai.failures`). Nothing is
retried here.
"""

import base64
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from http import HTTPStatus
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.ai.billing import FAILED, NOT_SENT, Bill
from jess.ai.failures import (
    AnswerCutError,
    ModelCallError,
    ModelUnlistedError,
    NoModelKeyError,
    OverLimitError,
    UnreadableAnswerError,
    VaultUnreachableError,
    of_status,
)
from jess.ai.metering import cost_of
from jess.commands.costs.ledger import NOTHING, OverLimit, Purpose, Used, reserve
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.models.places import ABOUT, place_key
from jess.commands.models.private import PRIVATELY
from jess.commands.models.roles import model_for
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import NoAnswerError
from jess.commands.secrets.streaming import OpenedStream
from jess.db.database import Database
from shared.forward_contract import ForwardRequest
from shared.models_contract import Place

_ABOUT = ABOUT[Place.OPENROUTER]


class Answer(BaseModel):
    """What every answer has beside its own."""

    usage: dict[str, Any] = {}


@dataclass(frozen=True)
class Reserved:
    user_id: UUID
    model: str
    key: UUID
    bill: Bill
    # What it costs at most, and unless the provider says otherwise
    most: Used


class PrivateCalls:
    def __init__(self, database: Database, secrets: SecretsClient) -> None:
        self._database, self._secrets = database, secrets

    async def reserve(
        self,
        user_id: UUID,
        purpose: Purpose,
        most: Callable[[AsyncSession, str], Awaitable[Decimal]],
        *,
        typed: bool,
        without: type[ModelCallError],
    ) -> Reserved:
        """
        Room for one call of the model the purpose's role uses now.

        `most`: what it costs at most, by the model; not listed any more, it is gone. `without`: what no model raises.
        """
        async with self._database.transaction(user_id=user_id) as session:
            if (key := await place_key(session, Place.OPENROUTER)) is None:
                raise NoModelKeyError
            if (pick := await model_for(session, purpose.role)) is None:
                raise without
            try:
                used = Used(await most(session, pick.model), estimated=True)
            except NotFoundError:
                raise ModelUnlistedError(_ABOUT.label) from None
            entry = await reserve(session, purpose, pick, used.cost, typed=typed)
        # Once the transaction is over, so the limit's card stays
        if isinstance(entry, OverLimit):
            raise OverLimitError(entry.limit)
        return Reserved(user_id, pick.model, key, Bill(self._database, user_id, entry.entry_id), used)

    async def ask[T: Answer](self, reserved: Reserved, path: str, asked: dict[str, Any], kind: type[T]) -> T:
        """Send it, settle it, and read the answer."""
        bill, most = reserved.bill, reserved.most
        opened = await self.open(reserved, path, asked)
        try:
            content = b"".join([chunk async for chunk in opened.chunks()])
            answer = kind.model_validate_json(content)
        except NoAnswerError:
            raise AnswerCutError from None
        except ValidationError:
            raise UnreadableAnswerError from None
        else:
            cost = cost_of(answer.usage)
            await bill.settle(most if cost is None else Used(cost))
            return answer
        finally:
            await opened.aclose()
            # Unless it was: cut, unreadable or stopped, it may be billed
            await bill.settle(most)

    async def open(
        self, reserved: Reserved, path: str, asked: dict[str, Any], accept: str = "application/json"
    ) -> OpenedStream:
        """Send it, and give the answer as it begins: whoever reads it settles it. One that fails is settled here."""
        bill, most = reserved.bill, reserved.most
        try:
            opened = await self._send(reserved, path, asked, accept)
        except CommandError as error:
            await bill.settle(NOTHING if type(error) in NOT_SENT else most)
            raise FAILED.get(type(error), VaultUnreachableError) from None
        except BaseException:
            # Stopped while it was away: it may be billed
            await bill.settle(most)
            raise
        if opened.head.status >= HTTPStatus.BAD_REQUEST:
            await opened.aclose()
            await bill.settle(NOTHING)
            raise of_status(opened.head.status, _ABOUT.label)
        return opened

    async def _send(self, reserved: Reserved, path: str, asked: dict[str, Any], accept: str) -> OpenedStream:
        request = ForwardRequest(
            user=reserved.user_id,
            connection=Place.OPENROUTER.value,
            secret_id=reserved.key,
            method="POST",
            url=f"{_ABOUT.api}{path}",
            headers={"accept": accept, "content-type": "application/json"},
            # Encoded: the contract's type decodes it
            body=base64.b64encode(json.dumps({"model": reserved.model, **asked, "provider": PRIVATELY}).encode()),
        )
        return await self._secrets.stream(request)
