"""
The models that transcribe (tech §6.3, D107): those of the live list that something offers with zero data retention.

Two lists say it: which models transcribe, and what is offered with zero data retention, at which price. Any of those
offers may answer, so a model's price is its dearest. The lists don't say what a price is for, so the one for a second
of sound is worked out from it (`a_second`): to compare the models, and to reserve a call. OpenRouter's own figure
settles it.
"""

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.commands.models.listing import keep_listed, read_list
from jess.commands.secrets.client import SecretsClient
from jess.db.model_models import MODEL_LENGTH, SpeechModel
from jess.db.user import require_user

SECONDS_AN_HOUR = 3600
# Nobody asks $36 for an hour of sound: a price from here on is for the hour
_FOR_AN_HOUR = Decimal("0.01")
# More tokens than models read in a second of sound, and write for it
_READ_A_SECOND, _WRITTEN_A_SECOND = 50, 25

type _Price = Annotated[Decimal, Field(ge=0, lt=1000, allow_inf_nan=False)]


class SpeechNotListedError(NotFoundError):
    def __init__(self, model: str) -> None:
        super().__init__(f"OpenRouter lists no model {model} that transcribes and keeps nothing")


class _Pricing(BaseModel):
    prompt: _Price
    completion: _Price = Decimal(0)


class _Named(BaseModel):
    id: Annotated[str, StringConstraints(min_length=1, max_length=MODEL_LENGTH, pattern=r"^[\x21-\x7e]+$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _Offer(BaseModel):
    model_id: str
    pricing: _Pricing


class SpeechModelView(BaseModel):
    """A model that transcribes, with about what an hour of sound costs, in dollars."""

    model: str
    name: str
    per_hour: float


def a_second(price: _Pricing) -> Decimal:
    """Dollars for a second of sound: priced by tokens when what is written has a price, else by time."""
    if price.completion:
        return price.prompt * _READ_A_SECOND + price.completion * _WRITTEN_A_SECOND
    return price.prompt / SECONDS_AN_HOUR if price.prompt >= _FOR_AN_HOUR else price.prompt


def _read[T: BaseModel](kind: type[T], listed: list[Any]) -> list[T]:
    """The entries that can be read."""
    adapter, found = TypeAdapter(kind), []
    for each in listed:
        try:
            found.append(adapter.validate_python(each))
        except ValidationError:
            continue
    return found


async def read_speech_models(session: AsyncSession, client: SecretsClient, secret_id: UUID) -> int:
    """Read the lists and keep them in place of the last ones. How many models there are."""
    user = await require_user(session)
    transcribing = await read_list(client, user, secret_id, "/models?output_modalities=transcription")
    names = {each.id: each.name for each in _read(_Named, transcribing)}
    prices: dict[str, Decimal] = {}
    for offer in _read(_Offer, await read_list(client, user, secret_id, "/endpoints/zdr")):
        if offer.model_id in names:
            prices[offer.model_id] = max(prices.get(offer.model_id, Decimal(0)), a_second(offer.pricing))
    rows = [{"model": model, "name": names[model][:200], "second_price": price} for model, price in prices.items()]
    await keep_listed(session, SpeechModel, rows)
    return len(rows)


_CHEAPEST_FIRST = select(SpeechModel).order_by(SpeechModel.second_price, SpeechModel.model)


async def cheapest_speech(session: AsyncSession) -> str | None:
    cheapest = (await session.execute(_CHEAPEST_FIRST.limit(1))).scalar_one_or_none()
    return cheapest.model if cheapest else None


async def speech_model(session: AsyncSession, model: str) -> SpeechModel:
    row = (await session.execute(select(SpeechModel).where(SpeechModel.model == model))).scalar_one_or_none()
    if row is None:
        raise SpeechNotListedError(model)
    return row


async def list_speech_models(session: AsyncSession) -> list[SpeechModelView]:
    rows = (await session.execute(_CHEAPEST_FIRST)).scalars()
    return [
        SpeechModelView(model=row.model, name=row.name, per_hour=float(row.second_price * SECONDS_AN_HOUR))
        for row in rows
    ]
