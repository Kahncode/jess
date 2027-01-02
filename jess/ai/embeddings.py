"""
The brain's search by meaning (tech §6.2, D135): the numbers GBrain compares pages and questions by.

GBrain has no key: it asks `jess` (`jess.api.brain_relay`), which makes the call here, as a background one that a limit
stops. How it is sent, paid and refused: `jess.ai.private`.
"""

from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, FiniteFloat
from sqlalchemy.ext.asyncio import AsyncSession

from jess.ai.failures import ModelCallError, UnreadableAnswerError
from jess.ai.private import Answer, PrivateCalls
from jess.commands.costs.ledger import Purpose, limit_reached
from jess.commands.models.embeddings import embedding_model
from jess.commands.models.places import place_key
from jess.commands.models.roles import Role, model_for
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database

_PURPOSE = Purpose(Role.EMBEDDINGS)


class NoEmbeddingModelError(ModelCallError):
    status = 409
    code = "no_embedding_model"

    def __init__(self) -> None:
        super().__init__("No model finds pages by their meaning: pick one in Settings, Tools and models")


class EmbeddingModelChangedError(ModelCallError):
    """The index was built with another model, whose numbers can't be compared with these."""

    status = 409
    code = "embedding_model_changed"

    def __init__(self) -> None:
        super().__init__("Another model finds pages by their meaning now")


class Embedded(BaseModel):
    index: int
    embedding: list[FiniteFloat]


class _Embeddings(Answer):
    data: list[Embedded]


class BrainModel(BaseModel):
    """What GBrain's index is to be built with. `ready`: a call would be made now."""

    model: str | None
    ready: bool


async def brain_model(session: AsyncSession) -> BrainModel:
    pick = await model_for(session, Role.EMBEDDINGS)
    ready = pick is not None and await place_key(session, pick.place) is not None
    return BrainModel(model=pick and pick.model, ready=ready and await limit_reached(session, _PURPOSE) is None)


class EmbeddingCalls:
    def __init__(self, database: Database, secrets: SecretsClient) -> None:
        self._calls = PrivateCalls(database, secrets)

    async def embed(self, user_id: UUID, model: str, texts: Sequence[str]) -> list[Embedded]:
        """Each text's numbers, by `model`, while it is the one picked."""

        async def most(session: AsyncSession, picked: str) -> Decimal:
            if picked != model:
                raise EmbeddingModelChangedError
            # A token is at least one byte
            return (await embedding_model(session, picked)).read_price * sum(len(text.encode()) for text in texts)

        reserved = await self._calls.reserve(user_id, _PURPOSE, most, typed=False, without=NoEmbeddingModelError)
        asked = {"input": list(texts), "encoding_format": "float"}
        data = (await self._calls.ask(reserved, "/embeddings", asked, _Embeddings)).data
        if sorted(each.index for each in data) != list(range(len(texts))):
            raise UnreadableAnswerError
        return data
