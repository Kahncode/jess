"""
OpenAI, with your key. It bills by the tokens it says it used, at the prices of OpenRouter's public list.

Its answers are asked not to be stored: what it keeps then, it keeps to look for abuse. It thinks without showing it.
"""

from collections.abc import Iterator, Mapping
from datetime import datetime
from http import HTTPStatus
from typing import Any, override
from uuid import UUID

import httpx2
from openai import AsyncOpenAI
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIResponsesModel, OpenAIResponsesModelSettings
from pydantic_ai.providers.openai import OpenAIProvider

from jess.ai.failures import ModelBusyError, ModelCallError, ModelDownError, ModelKeyRefusedError, NoCreditError
from jess.ai.metering import Price, count
from jess.ai.places.base import NO_KEY, ModelPlace, in_a_while, named, with_prices
from jess.commands.costs.ledger import Used
from jess.commands.models.listing import read_list
from jess.commands.models.places import ABOUT
from jess.commands.models.prices import Listed
from jess.commands.secrets.client import SecretsClient
from shared.models_contract import Place

_NO_CREDIT = "insufficient_quota"
_LIMITS = ("requests", "tokens")


class _Reader:
    hides = True

    def usage(self, said: dict[str, Any]) -> dict[str, Any] | None:
        """In the whole answer, which the last event of a streamed one holds too."""
        whole = said.get("response", said)
        return usage if isinstance(whole, dict) and isinstance(usage := whole.get("usage"), dict) else None

    def written(self, said: dict[str, Any]) -> Iterator[str]:
        if isinstance(words := said.get("delta"), str):
            yield words

    def used(self, usage: dict[str, Any], price: Price) -> Used | None:
        read, written = count(usage.get("input_tokens")), count(usage.get("output_tokens"))
        if read is None or written is None:
            return None
        details = usage.get("input_tokens_details")
        details = details if isinstance(details, dict) else {}
        found, kept = count(details.get("cached_tokens")) or 0, count(details.get("cache_write_tokens")) or 0
        plain = max(read - found - kept, 0)
        cost = price.plain * plain + price.cached * found + price.read * kept + price.written * written + price.call
        return Used(cost, read, written)


class OpenAIPlace(ModelPlace):
    about = ABOUT[Place.OPENAI]
    reader = _Reader()

    @override
    async def listed(self, client: SecretsClient, user: UUID, key: UUID) -> list[Listed]:
        """Under the very name OpenRouter has: a dated version may have another price than the one that moves."""
        theirs = await read_list(client, user, key, "/models", Place.OPENAI)
        prices = await with_prices(client, "openai")
        names = [each.get("id") for each in theirs if isinstance(each, dict)]
        return [named(prices[name], name) for name in names if name in prices]

    @override
    def model(self, name: str, http: httpx2.AsyncClient, most_written: int) -> Model:
        client = AsyncOpenAI(api_key=NO_KEY, base_url=self.about.api, max_retries=0, http_client=http)
        settings = OpenAIResponsesModelSettings(max_tokens=most_written, openai_store=False)
        return OpenAIResponsesModel(name, provider=OpenAIProvider(openai_client=client), settings=settings)

    @override
    def failure(self, status: int, headers: Mapping[str, str], said: dict[str, Any]) -> ModelCallError:
        error = said.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        if code == _NO_CREDIT:
            return NoCreditError(self.about.label)
        if status == HTTPStatus.FORBIDDEN:
            return ModelKeyRefusedError(self.about.label)
        return super().failure(status, headers, said)

    @override
    def broken(self, said: dict[str, Any]) -> ModelCallError | None:
        whole = said.get("response")
        error = whole.get("error") if said.get("type") == "response.failed" and isinstance(whole, dict) else None
        error = said.get("error", said) if said.get("type") == "error" else error
        if not isinstance(error, dict):
            return None
        match error.get("code"):
            case "rate_limit_exceeded":
                return ModelBusyError()
            case "insufficient_quota":
                return NoCreditError(self.about.label)
            case "server_error" | "server_is_overloaded":
                return ModelDownError()
            case _:
                return None

    @override
    def reset(self, headers: Mapping[str, str]) -> datetime | None:
        """Of its two limits, the one that is used up."""
        if (said := super().reset(headers)) is not None:
            return said
        used_up = [of for of in _LIMITS if headers.get(f"x-ratelimit-remaining-{of}") == "0"]
        resets = [in_a_while(headers.get(f"x-ratelimit-reset-{of}", "")) for of in used_up]
        return max((each for each in resets if each is not None), default=None)
