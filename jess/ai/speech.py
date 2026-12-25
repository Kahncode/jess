"""
Turning speech into text (tech §6.3): one piece of a recording at a time, through `secrets`, paid from the ledger.

Only a model that keeps nothing of it may answer: each request asks for zero data retention. A call is reserved from
the length of its sound before it leaves, then settled from what OpenRouter says it cost.

    text = await SpeechCalls(database, client).transcribe(user_id, purpose, piece, turn=turn)

Every way it can fail is a `ModelCallError` (`jess.ai.failures`). Nothing is retried here.
"""

import base64
import json
from dataclasses import dataclass
from decimal import Decimal
from http import HTTPStatus
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError

from jess.ai.billing import FAILED, NOT_SENT, Bill
from jess.ai.failures import (
    AnswerCutError,
    ModelGoneError,
    NoModelKeyError,
    NoSpeechModelError,
    OverLimitError,
    UnreadableAnswerError,
    VaultUnreachableError,
    of_status,
)
from jess.ai.metering import cost_of
from jess.ai.typed import TypedTurn
from jess.commands.costs.ledger import NOTHING, OverLimit, Purpose, Used, reserve
from jess.commands.layer import CommandError
from jess.commands.models.key import API, models_key
from jess.commands.models.roles import model_for
from jess.commands.models.speech import SpeechNotListedError, speech_model
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import NoAnswerError
from jess.db.database import Database
from shared.forward_contract import ForwardRequest
from shared.models_contract import MODELS_CONNECTION

_PRIVATELY = {"zdr": True, "data_collection": "deny"}


@dataclass(frozen=True)
class Piece:
    """Sound as a WAV file, and how long it is."""

    wav: bytes
    seconds: float


@dataclass(frozen=True)
class _Reserved:
    model: str
    key: UUID
    bill: Bill
    # What it costs at most, and unless the provider says otherwise
    most: Used


class _Answer(BaseModel):
    text: str
    usage: dict[str, Any] = {}


class SpeechCalls:
    def __init__(self, database: Database, secrets: SecretsClient) -> None:
        self._database, self._secrets = database, secrets

    async def transcribe(self, user_id: UUID, purpose: Purpose, piece: Piece, *, turn: TypedTurn | None = None) -> str:
        """What is said in it, by the model the purpose's role uses now. `turn`: you made the recording (D99)."""
        reserved = await self._reserve(user_id, purpose, piece, typed=turn is not None)
        try:
            status, content = await self._send(user_id, reserved, piece)
        except CommandError as error:
            await reserved.bill.settle(NOTHING if type(error) in NOT_SENT else reserved.most)
            raise FAILED.get(type(error), VaultUnreachableError) from None
        except BaseException:
            # Stopped while it was away: it may be billed
            await reserved.bill.settle(reserved.most)
            raise
        if status >= HTTPStatus.BAD_REQUEST:
            await reserved.bill.settle(NOTHING)
            raise of_status(status)
        if content is None:
            await reserved.bill.settle(reserved.most)
            raise AnswerCutError
        try:
            answer = _Answer.model_validate_json(content)
        except ValidationError:
            await reserved.bill.settle(reserved.most)
            raise UnreadableAnswerError from None
        cost = cost_of(answer.usage)
        await reserved.bill.settle(reserved.most if cost is None else Used(cost))
        return answer.text

    async def _reserve(self, user_id: UUID, purpose: Purpose, piece: Piece, *, typed: bool) -> _Reserved:
        async with self._database.transaction(user_id=user_id) as session:
            if (key := await models_key(session)) is None:
                raise NoModelKeyError
            if (model := await model_for(session, purpose.role)) is None:
                raise NoSpeechModelError
            try:
                price = (await speech_model(session, model)).second_price
            except SpeechNotListedError:
                raise ModelGoneError from None
            most = Used(price * Decimal(piece.seconds), estimated=True)
            entry = await reserve(session, purpose, model, most.cost, typed=typed)
        # Once the transaction is over, so the limit's card stays
        if isinstance(entry, OverLimit):
            raise OverLimitError(entry.limit)
        return _Reserved(model, key, Bill(self._database, user_id, entry.entry_id), most)

    async def _send(self, user_id: UUID, reserved: _Reserved, piece: Piece) -> tuple[int, bytes | None]:
        """The answer's status and body, None when it was cut."""
        asked = {
            "model": reserved.model,
            "input_audio": {"data": base64.b64encode(piece.wav).decode(), "format": "wav"},
            "provider": _PRIVATELY,
        }
        request = ForwardRequest(
            user=user_id,
            connection=MODELS_CONNECTION,
            secret_id=reserved.key,
            method="POST",
            url=f"{API}/audio/transcriptions",
            headers={"accept": "application/json", "content-type": "application/json"},
            # Encoded: the contract's type decodes it
            body=base64.b64encode(json.dumps(asked).encode()),
        )
        opened = await self._secrets.stream(request)
        try:
            return opened.head.status, b"".join([chunk async for chunk in opened.chunks()])
        except NoAnswerError:
            return opened.head.status, None
        finally:
            await opened.aclose()
