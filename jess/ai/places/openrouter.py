"""OpenRouter: the models of many makers behind one key. It says what it charged."""

from collections.abc import Mapping
from datetime import datetime
from typing import override
from uuid import UUID

import httpx2
from openai import AsyncOpenAI
from pydantic_ai.models import Model
from pydantic_ai.models.openrouter import OpenRouterModel, OpenRouterModelSettings
from pydantic_ai.providers.openrouter import OpenRouterProvider

from jess.ai.metering import ByCharge
from jess.ai.places.base import NO_KEY, ModelPlace, at_moment
from jess.commands.models.listing import read_list
from jess.commands.models.places import ABOUT
from jess.commands.models.prices import Listed, entries_of
from jess.commands.secrets.client import SecretsClient
from shared.models_contract import Place


class OpenRouterPlace(ModelPlace):
    about = ABOUT[Place.OPENROUTER]
    reader = ByCharge()

    @override
    async def listed(self, client: SecretsClient, user: UUID, key: UUID) -> list[Listed]:
        return entries_of(await read_list(client, user, key, "/models"))

    @override
    def model(self, name: str, http: httpx2.AsyncClient, most_written: int) -> Model:
        client = AsyncOpenAI(api_key=NO_KEY, base_url=self.about.api, max_retries=0, http_client=http)
        settings = OpenRouterModelSettings(max_tokens=most_written, openrouter_usage={"include": True})
        return OpenRouterModel(name, provider=OpenRouterProvider(openai_client=client), settings=settings)

    @override
    def reset(self, headers: Mapping[str, str]) -> datetime | None:
        return super().reset(headers) or at_moment(headers.get("x-ratelimit-reset", ""))
