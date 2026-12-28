"""
The models that find pages of the brain by their meaning (tech §4.3, D135): those offered with zero data retention.

None is taken until you pick one: without it, the brain is searched by its words. They are billed by what they read.
"""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.commands.models.listing import keep_listed
from jess.commands.models.private import Offers, private_models
from jess.commands.secrets.client import SecretsClient
from jess.db.model_models import EmbeddingModel
from jess.db.user import require_user

_MILLION = 1_000_000


class EmbeddingNotListedError(NotFoundError):
    def __init__(self, model: str) -> None:
        super().__init__(f"OpenRouter lists no model {model} that finds by meaning and keeps nothing")


class EmbeddingModelView(BaseModel):
    """A model that finds by meaning, with its price in dollars for a million tokens read."""

    model: str
    name: str
    read_per_million: float


async def read_embedding_models(session: AsyncSession, client: SecretsClient, secret_id: UUID, offers: Offers) -> int:
    """Read the list and keep it in place of the last one. How many models there are."""
    user = await require_user(session)
    found = await private_models(client, user, secret_id, offers, kind="embeddings", price=lambda each: each.prompt)
    rows = [
        {"model": each.model, "name": each.name, "read_price": each.price, "ends_on": each.ends_on} for each in found
    ]
    await keep_listed(session, EmbeddingModel, rows)
    return len(found)


async def embedding_model(session: AsyncSession, model: str) -> EmbeddingModel:
    row = (await session.execute(select(EmbeddingModel).where(EmbeddingModel.model == model))).scalar_one_or_none()
    if row is None:
        raise EmbeddingNotListedError(model)
    return row


async def list_embedding_models(session: AsyncSession) -> list[EmbeddingModelView]:
    cheapest_first = select(EmbeddingModel).order_by(EmbeddingModel.read_price, EmbeddingModel.model)
    rows = (await session.execute(cheapest_first)).scalars()
    return [
        EmbeddingModelView(model=row.model, name=row.name, read_per_million=float(row.read_price * _MILLION))
        for row in rows
    ]
