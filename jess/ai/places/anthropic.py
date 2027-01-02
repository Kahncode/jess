"""Anthropic, with your key. It bills by the tokens it says it used, at the prices of OpenRouter's public list."""

import re
from collections.abc import Iterator, Mapping
from http import HTTPStatus
from typing import Any, override
from uuid import UUID

import httpx2
from anthropic import AsyncAnthropic
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.providers.anthropic import AnthropicProvider

from jess.ai.failures import ModelBusyError, ModelCallError, ModelDownError, ModelKeyRefusedError, NoCreditError
from jess.ai.metering import Price, count
from jess.ai.places.base import NO_KEY, ModelPlace, named, with_prices
from jess.commands.costs.ledger import Used
from jess.commands.models.listing import read_list
from jess.commands.models.places import ABOUT
from jess.commands.models.prices import Listed
from jess.commands.secrets.client import SecretsClient
from shared.models_contract import Place

# It names its versions with a dash, and some with their date; OpenRouter with a dot, and none
_DATE = re.compile(r"-20\d{6}$")
_READ = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
_WRITTEN = ("text", "thinking", "partial_json")
# An account with no credit is refused as a bad request, which only its words tell
_NO_CREDIT = "credit balance is too low"


class _Reader:
    hides = True

    def usage(self, said: dict[str, Any]) -> dict[str, Any] | None:
        """What was read comes first, and what was written last: the first event's count of that is no count yet."""
        begins = said.get("message") if said.get("type") == "message_start" else None
        usage = begins.get("usage") if isinstance(begins, dict) else said.get("usage")
        if not isinstance(usage, dict):
            return None
        found = {name: number for name, number in usage.items() if count(number) is not None}
        return {name: number for name, number in found.items() if begins is None or name in _READ}

    def written(self, said: dict[str, Any]) -> Iterator[str]:
        delta = said.get("delta")
        if isinstance(delta, dict):
            yield from (text for name in _WRITTEN if isinstance(text := delta.get(name), str))

    def used(self, usage: dict[str, Any], price: Price) -> Used | None:
        if "input_tokens" not in usage or "output_tokens" not in usage:
            return None
        plain, found, kept = (usage.get(name, 0) for name in _READ)
        written = usage["output_tokens"]
        cost = price.plain * plain + price.cached * found + price.read * kept + price.written * written + price.call
        return Used(cost, plain + found + kept, written)


class AnthropicPlace(ModelPlace):
    about = ABOUT[Place.ANTHROPIC]
    reader = _Reader()

    @override
    async def listed(self, client: SecretsClient, user: UUID, key: UUID) -> list[Listed]:
        theirs = await read_list(client, user, key, "/v1/models?limit=1000", Place.ANTHROPIC)
        prices = {name.replace(".", "-"): each for name, each in (await with_prices(client, "anthropic")).items()}
        found = []
        for each in theirs:
            name = each.get("id") if isinstance(each, dict) else None
            if isinstance(name, str) and (entry := prices.get(name) or prices.get(_DATE.sub("", name))) is not None:
                shown = each.get("display_name")
                found.append(named(entry, name, shown if isinstance(shown, str) else None))
        return found

    @override
    def model(self, name: str, http: httpx2.AsyncClient, most_written: int) -> Model:
        client = AsyncAnthropic(api_key=NO_KEY, base_url=self.about.api, max_retries=0, http_client=http)
        settings = AnthropicModelSettings(max_tokens=most_written)
        return AnthropicModel(name, provider=AnthropicProvider(anthropic_client=client), settings=settings)

    @override
    def failure(self, status: int, headers: Mapping[str, str], said: dict[str, Any]) -> ModelCallError:
        error = said.get("error")
        words = error.get("message") if isinstance(error, dict) else None
        if status == HTTPStatus.BAD_REQUEST and isinstance(words, str) and _NO_CREDIT in words:
            return NoCreditError(self.about.label)
        if status == HTTPStatus.FORBIDDEN:
            return ModelKeyRefusedError(self.about.label)
        return super().failure(status, headers, said)

    @override
    def broken(self, said: dict[str, Any]) -> ModelCallError | None:
        error = said.get("error") if said.get("type") == "error" else None
        match error.get("type") if isinstance(error, dict) else None:
            case "rate_limit_error":
                return ModelBusyError()
            case "overloaded_error" | "api_error" | "timeout_error":
                return ModelDownError()
            case _:
                return None
