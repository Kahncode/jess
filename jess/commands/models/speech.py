"""
The models that transcribe (tech §6.3, D107): those of the live list that something offers with zero data retention.

The lists don't say what a price is for, so the one for a second of sound is worked out from it (`a_second`): to
compare the models, and to reserve a call. OpenRouter's own figure settles it.
"""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.commands.models.listing import keep_listed
from jess.commands.models.private import Offers, Pricing, private_models
from jess.commands.secrets.client import SecretsClient
from jess.db.model_models import SpeechModel
from jess.db.user import require_user

SECONDS_AN_HOUR = 3600
# Nobody asks $36 for an hour of sound: a price from here on is for the hour
_FOR_AN_HOUR = Decimal("0.01")
# More tokens than models read in a second of sound, and write for it
_READ_A_SECOND, _WRITTEN_A_SECOND = 50, 25


class SpeechNotListedError(NotFoundError):
    def __init__(self, model: str) -> None:
        super().__init__(f"OpenRouter lists no model {model} that transcribes and keeps nothing")


class SpeechModelView(BaseModel):
    """A model that transcribes, with about what an hour of sound costs, in dollars."""

    model: str
    name: str
    per_hour: float


def a_second(price: Pricing) -> Decimal:
    """Dollars for a second of sound: priced by tokens when what is written has a price, else by time."""
    if price.completion:
        return price.prompt * _READ_A_SECOND + price.completion * _WRITTEN_A_SECOND
    return price.prompt / SECONDS_AN_HOUR if price.prompt >= _FOR_AN_HOUR else price.prompt


async def read_speech_models(session: AsyncSession, client: SecretsClient, secret_id: UUID, offers: Offers) -> int:
    """Read the list and keep it in place of the last one. How many models there are."""
    user = await require_user(session)
    found = await private_models(client, user, secret_id, offers, kind="transcription", price=a_second)
    rows = [
        {"model": each.model, "name": each.name, "second_price": each.price, "ends_on": each.ends_on} for each in found
    ]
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
