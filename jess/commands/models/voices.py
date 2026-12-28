"""
The models that read aloud (tech §6.5, D132): those with voices to pick from that are offered with zero data retention.

None is taken until you pick one: without it, there is no Listen. Most are billed by the character they read, some by
the sound they make. The lists don't say which, so `_prices` works it out, to reserve a call and to settle it: an answer
that is sound says nothing of what it cost.
"""

from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.commands.models.listing import keep_listed, read_list
from jess.commands.models.private import Named, Offers, Pricing, readable
from jess.commands.secrets.client import SecretsClient
from jess.db.model_models import MODEL_LENGTH, VoiceModel
from jess.db.user import require_user

# The sound asked of every model: 16-bit PCM, which plays as it comes and joins without a gap
FORMAT = "pcm"
# The sound tokens of a second, for a model billed by tokens
_TOKENS_A_SECOND = 25
# A long text is read in parts of at most this: a model that takes less isn't offered
PART_CHARACTERS = 300
# A morning brief: about its characters, and the seconds they take to say
_BRIEF_CHARACTERS, _BRIEF_SECONDS = 1000, 70


class VoiceNotListedError(NotFoundError):
    def __init__(self, model: str, voice: str | None = None) -> None:
        named = model if voice is None else f"{model} with the voice {voice}"
        super().__init__(f"OpenRouter lists no model {named} that reads aloud and keeps nothing")


class VoiceModelView(BaseModel):
    """A model that reads aloud, with about what a morning brief costs, in dollars, and its voices."""

    model: str
    name: str
    per_brief: float
    voices: list[str]


class _Values(BaseModel):
    values: list[str] = []


class _Takes(BaseModel):
    voice: _Values = _Values()
    response_format: _Values = _Values()


class _Gives(BaseModel):
    type: str
    supported_parameters: _Takes = _Takes()


class _Reads(BaseModel):
    type: str
    max_characters: int | None = None


class _Provider(BaseModel):
    input_modalities: list[_Reads] = []


class _Speaking(Named, _Provider):
    output_modalities: list[_Gives]
    endpoints: list[_Provider] = []


def _prices(price: Pricing) -> tuple[Decimal, Decimal]:
    """Dollars for a character read, and for a second of sound: a price for the sound alone is for the second."""
    return price.prompt, price.completion * _TOKENS_A_SECOND if price.prompt else price.completion


def _row(listed: _Speaking, offers: list[Pricing]) -> dict[str, Any] | None:
    """As `VoiceModel` keeps it; None: no voice to pick, not the sound Jess plays, or parts too short."""
    takes = next((each.supported_parameters for each in listed.output_modalities if each.type == "speech"), _Takes())
    voices = [each for each in dict.fromkeys(takes.voice.values) if 0 < len(each) <= MODEL_LENGTH]
    # Any of its providers may answer, so the least they take
    limits = [reads.max_characters for each in (listed, *listed.endpoints) for reads in each.input_modalities]
    short = any(each is not None and each < PART_CHARACTERS for each in limits)
    if not voices or short or FORMAT not in takes.response_format.values:
        return None
    prices = [_prices(each) for each in offers]
    return {
        "model": listed.id,
        "name": listed.name[:200],
        "character_price": max(character for character, _ in prices),
        "second_price": max(second for _, second in prices),
        "voices": voices,
    }


async def read_voice_models(session: AsyncSession, client: SecretsClient, secret_id: UUID, offers: Offers) -> int:
    """Read the list and keep it in place of the last one. How many models there are."""
    user = await require_user(session)
    listed = readable(_Speaking, await read_list(client, user, secret_id, "/audio/speech/models"))
    found = {each.id: _row(each, offers[each.id]) for each in listed if each.id in offers}
    rows = [row for row in found.values() if row is not None]
    await keep_listed(session, VoiceModel, rows)
    return len(rows)


async def voice_model(session: AsyncSession, model: str) -> VoiceModel:
    row = (await session.execute(select(VoiceModel).where(VoiceModel.model == model))).scalar_one_or_none()
    if row is None:
        raise VoiceNotListedError(model)
    return row


async def voice_of(session: AsyncSession, model: str, voice: str | None) -> str:
    """The voice, once the model has it; its first when none is named."""
    voices = (await voice_model(session, model)).voices
    if voice is not None and voice not in voices:
        raise VoiceNotListedError(model, voice)
    return voice or voices[0]


async def list_voice_models(session: AsyncSession) -> list[VoiceModelView]:
    """The cheapest first."""
    rows = (await session.execute(select(VoiceModel))).scalars()
    views = [
        VoiceModelView(
            model=row.model,
            name=row.name,
            per_brief=float(row.character_price * _BRIEF_CHARACTERS + row.second_price * _BRIEF_SECONDS),
            voices=row.voices,
        )
        for row in rows
    ]
    return sorted(views, key=lambda view: (view.per_brief, view.model))
