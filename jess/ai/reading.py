"""
Reading aloud (tech §6.5, D132, D176): one part of a text at a time, by the voice picked, passed on as it comes.

    spoken = await ReadingCalls(database, client).read(user_id, "Your week is planned.")

A background call, so a spending limit stops it. Nothing of the text or the sound is kept or logged. The answer is sound
alone, with no figure of what it cost: it is settled from the characters read and the sound that came, which is what is
used when it is stopped early. How it is sent, paid and refused: `jess.ai.private`.
"""

from collections.abc import AsyncIterator
from decimal import Decimal
from email.message import Message
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.ai.failures import AnswerCutError, ModelCallError, UnreadableAnswerError
from jess.ai.private import PrivateCalls, Reserved
from jess.commands.costs.ledger import Purpose, Used
from jess.commands.models.roles import Role, voice_picked
from jess.commands.models.voices import FORMAT, voice_model
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import NoAnswerError
from jess.commands.secrets.streaming import OpenedStream
from jess.db.database import Database
from jess.db.model_models import VoiceModel

_PURPOSE = Purpose(Role.TEXT_TO_SPEECH)
_SOUND = "audio/pcm"
# What providers send, unless the answer says otherwise: 16 bits a sample, one channel
_RATE = 24_000
_BYTES_A_SAMPLE = 2
_RATES = range(8_000, 96_001)


class NoVoiceModelError(ModelCallError):
    status = 409
    code = "no_voice_model"

    def __init__(self) -> None:
        super().__init__("No model reads aloud: pick one in Settings, Tools and models")


def _most_seconds(characters: int) -> int:
    """More than the slowest voice takes, in a language of long characters."""
    return 10 + characters // 3


class Spoken:
    """The sound, 16-bit PCM of one channel at `rate`, as it comes. Close it, whatever becomes of it: that settles it."""

    def __init__(self, opened: OpenedStream, reserved: Reserved, listed: VoiceModel, characters: int) -> None:
        self._opened, self._reserved, self._listed, self._characters = opened, reserved, listed, characters
        self._bytes = 0
        self.rate = _rate_of(dict(opened.head.headers).get("content-type", ""))

    async def chunks(self) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._opened.chunks():
                self._bytes += len(chunk)
                yield chunk
        except NoAnswerError:
            raise AnswerCutError from None

    async def aclose(self) -> None:
        try:
            await self._opened.aclose()
        finally:
            seconds = Decimal(self._bytes) / (self.rate * _BYTES_A_SAMPLE)
            await self._reserved.bill.settle(Used(_cost(self._listed, self._characters, seconds), estimated=True))


class ReadingCalls:
    def __init__(self, database: Database, secrets: SecretsClient) -> None:
        self._calls = PrivateCalls(database, secrets)

    async def read(self, user_id: UUID, text: str) -> Spoken:
        """The text said by the voice picked, once it begins."""
        found: list[tuple[VoiceModel, str | None]] = []

        async def most(session: AsyncSession, model: str) -> Decimal:
            listed = await voice_model(session, model)
            found.append((listed, await voice_picked(session)))
            return _cost(listed, len(text), Decimal(_most_seconds(len(text))))

        reserved = await self._calls.reserve(user_id, _PURPOSE, most, typed=False, without=NoVoiceModelError)
        listed, voice = found[0]
        asked = {"input": text, "voice": voice, "response_format": FORMAT}
        opened = await self._calls.open(reserved, "/audio/speech", asked, _SOUND)
        try:
            return Spoken(opened, reserved, listed, len(text))
        except UnreadableAnswerError:
            await opened.aclose()
            await reserved.bill.settle(reserved.most)
            raise


def _cost(listed: VoiceModel, characters: int, seconds: Decimal) -> Decimal:
    return listed.character_price * characters + listed.second_price * seconds


def _rate_of(content_type: str) -> int:
    """How many samples a second, from the answer's type: `audio/pcm;rate=24000;channels=1`."""
    said = Message()
    said["content-type"] = content_type
    rate, channels = said.get_param("rate", str(_RATE)), said.get_param("channels", "1")
    if (
        said.get_content_type() != _SOUND
        or channels != "1"
        or not str(rate).isdecimal()
        or int(str(rate)) not in _RATES
    ):
        raise UnreadableAnswerError
    return int(str(rate))
