"""
Turning speech into text (tech §6.3): one piece of a recording at a time, by a model that keeps nothing of it.

    text = await SpeechCalls(database, client).transcribe(user_id, purpose, piece, turn=turn)

A call is reserved from the length of its sound. How it is sent, paid and refused: `jess.ai.private`.
"""

import base64
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.ai.failures import NoSpeechModelError
from jess.ai.private import Answer, PrivateCalls
from jess.ai.typed import TypedTurn
from jess.commands.costs.ledger import Purpose
from jess.commands.models.speech import speech_model
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database


@dataclass(frozen=True)
class Piece:
    """Sound as a WAV file, and how long it is."""

    wav: bytes
    seconds: float


class _Heard(Answer):
    text: str


class SpeechCalls:
    def __init__(self, database: Database, secrets: SecretsClient) -> None:
        self._calls = PrivateCalls(database, secrets)

    async def transcribe(self, user_id: UUID, purpose: Purpose, piece: Piece, *, turn: TypedTurn | None = None) -> str:
        """What is said in it, by the model the purpose's role uses now. `turn`: you made the recording (D99)."""

        async def most(session: AsyncSession, model: str) -> Decimal:
            return (await speech_model(session, model)).second_price * Decimal(piece.seconds)

        reserved = await self._calls.reserve(user_id, purpose, most, typed=turn is not None, without=NoSpeechModelError)
        sound = {"input_audio": {"data": base64.b64encode(piece.wav).decode(), "format": "wav"}}
        return (await self._calls.ask(reserved, "/audio/transcriptions", sound, _Heard)).text
