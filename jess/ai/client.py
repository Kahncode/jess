"""
A model for Pydantic AI (tech §4.1, §4.3), for a role and a purpose: its calls go through `secrets` and the ledger.

    calls = ModelCalls(database, held.client)  # a run's, which carries its lease; else the process's client
    model = await calls.model(user_id, Purpose(Role.CLASSIFIER, item_id=item_id, run_id=run_id))
    answer = await Agent(model, output_type=Sorted).run(text)

It is the whole list of the role: when one of its models can't answer, the next one does (`jess.ai.listed`). A call is a
background run's unless `turn` says that you typed it: a limit then stops it before anything is sent (`OverLimitError`).
Every other way it can fail is a `ModelCallError` too (`jess.ai.failures`), but a stopped run's `RunStoppedError`.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any, override
from uuid import UUID

import httpx2
from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelAPIError, UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings
from sqlalchemy.ext.asyncio import AsyncSession

from jess.ai.failures import NoModelKeyError, NoModelPickedError, failure_of
from jess.ai.listed import Listed, ListedModel
from jess.ai.places import PLACES
from jess.ai.transport import Caller, PaidTransport
from jess.ai.typed import TypedTurn
from jess.commands.costs.ledger import Purpose
from jess.commands.models.picks import Pick
from jess.commands.models.places import place_keys
from jess.commands.models.roles import known_price, models_for
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database

# What one call may write unless its agent says otherwise: it bounds what is reserved for it
MAX_WRITTEN_TOKENS = 16_000


class ModelCalls:
    def __init__(self, database: Database, secrets: SecretsClient) -> None:
        self._database, self._secrets = database, secrets

    async def model(
        self, user_id: UUID, purpose: Purpose, *, turn: TypedTurn | None = None, first: Pick | None = None
    ) -> Model:
        """
        The models the purpose's role uses now, as one. Each of its calls is charged to the purpose.

        `first`: tried before them, as a chat's own model is.
        """
        async with self._database.transaction(user_id=user_id) as session:
            picks = await models_for(session, purpose.role, first=first)
            listed = await self._reachable(session, user_id, purpose, picks, typed=turn is not None)
        if not picks:
            raise NoModelPickedError
        if not listed:
            raise NoModelKeyError
        return ListedModel(self._database, user_id, listed)

    async def _reachable(
        self, session: AsyncSession, user_id: UUID, purpose: Purpose, picks: Sequence[Pick], *, typed: bool
    ) -> list[Listed]:
        """Those whose place has a key."""
        keys, listed = await place_keys(session), []
        for number, pick in enumerate(picks):
            if (key := keys.get(pick.place)) is None:
                continue
            row = await known_price(session, pick)
            caller = Caller(user_id, pick.place, key, purpose, typed=typed, instead=number > 0)
            most = MAX_WRITTEN_TOKENS if row is None else min(MAX_WRITTEN_TOKENS, row.max_written_tokens)
            model = model_over(PaidTransport(self._database, self._secrets, caller), pick, most)
            listed.append(Listed(pick, model, sees=row is None or row.sees))
        return listed


def model_over(transport: httpx2.AsyncBaseTransport, pick: Pick, most_written: int = MAX_WRITTEN_TOKENS) -> Model:
    """One model, set as Jess sets every one. The transport adds the key, and pays: in Jess, `PaidTransport`."""
    place = PLACES[pick.place]
    # One request, one reservation: the place's model tries nothing again
    http = httpx2.AsyncClient(transport=transport, trust_env=False)
    return JessModel(place.model(pick.model, http, most_written), place.about.label)


class JessModel(WrapperModel):
    """A place's model, whose failures are Jess's own."""

    def __init__(self, wrapped: Model, label: str) -> None:
        super().__init__(wrapped)
        self._label = label

    @override
    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        try:
            return await super().request(messages, model_settings, model_request_parameters)
        except (ModelAPIError, UnexpectedModelBehavior) as error:
            raise failure_of(error, self._label) from None

    @override
    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncIterator[StreamedResponse]:
        try:
            async with super().request_stream(
                messages, model_settings, model_request_parameters, run_context
            ) as streamed:
                yield streamed
        except (ModelAPIError, UnexpectedModelBehavior) as error:
            raise failure_of(error, self._label) from None
