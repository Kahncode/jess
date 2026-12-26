"""
A model for Pydantic AI (tech §4.1, §4.3), for a role and a purpose: its calls go through `secrets` and the ledger.

    calls = ModelCalls(database, held.client)  # a run's, which carries its lease; else the process's client
    model = await calls.model(user_id, Purpose(Role.CLASSIFIER, item_id=item_id, run_id=run_id))
    answer = await Agent(model, output_type=Sorted).run(text)

A call is a background run's unless `turn` says that you typed it: a limit then stops it before anything is sent
(`OverLimitError`). Every other way it can fail is a `ModelCallError` too (`jess.ai.failures`),
but a stopped run's `RunStoppedError`. Nothing is retried here.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, override
from uuid import UUID

import httpx2
from openai import AsyncOpenAI
from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelAPIError, UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.models.openrouter import OpenRouterModel, OpenRouterModelSettings
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.providers.openrouter import OpenRouterProvider
from pydantic_ai.settings import ModelSettings

from jess.ai.failures import NoModelKeyError, NoModelPickedError, failure_of
from jess.ai.transport import Caller, PaidTransport
from jess.ai.typed import TypedTurn
from jess.commands.costs.ledger import Purpose
from jess.commands.models.key import API, models_key
from jess.commands.models.roles import model_for
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database

# What one call may write unless its agent says otherwise: it bounds what is reserved for it
MAX_WRITTEN_TOKENS = 16_000
# The library wants a key. The transport drops it, and `secrets` sends the real one
_NO_KEY = "in the vault"


class ModelCalls:
    def __init__(self, database: Database, secrets: SecretsClient) -> None:
        self._database, self._secrets = database, secrets

    async def model(
        self, user_id: UUID, purpose: Purpose, *, turn: TypedTurn | None = None, name: str | None = None
    ) -> Model:
        """The model the purpose's role uses now, or `name`. Each of its calls is charged to the purpose."""
        async with self._database.transaction(user_id=user_id) as session:
            name, key = name or await model_for(session, purpose.role), await models_key(session)
        if name is None:
            raise NoModelPickedError
        if key is None:
            raise NoModelKeyError
        caller = Caller(user_id, key, purpose, typed=turn is not None)
        return model_over(PaidTransport(self._database, self._secrets, caller), name)


def model_over(transport: httpx2.AsyncBaseTransport, name: str) -> Model:
    """The model by its name, set as Jess sets every one. The transport adds the key, and pays: in Jess, `PaidTransport`."""
    client = AsyncOpenAI(
        api_key=_NO_KEY,
        base_url=API,
        # One request, one reservation: whoever calls decides whether to try again
        max_retries=0,
        http_client=httpx2.AsyncClient(transport=transport, trust_env=False),
    )
    settings = OpenRouterModelSettings(max_tokens=MAX_WRITTEN_TOKENS, openrouter_usage={"include": True})
    return JessModel(OpenRouterModel(name, provider=OpenRouterProvider(openai_client=client), settings=settings))


class JessModel(WrapperModel):
    """The provider's model, whose failures are Jess's own."""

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
            raise failure_of(error) from None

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
            raise failure_of(error) from None
