"""
A search of the web by OpenRouter, the models' provider, paid and limited as a model's call is (tech §4.7).

OpenRouter only searches for a model that answers, so one is asked for next to nothing, and what it writes is never
read: the results are those OpenRouter attaches to its answer. The search's fee and what the model reads of the
results are in what is reserved (`jess.ai.metering`). Nothing is retried here.
"""

from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx2
from pydantic import BaseModel, ValidationError

from jess.ai.failures import NoModelKeyError, NoModelPickedError, UnreadableAnswerError
from jess.ai.metering import WEB_SEARCH
from jess.ai.transport import Caller, PaidTransport
from jess.commands.costs.ledger import Purpose
from jess.commands.models.places import ABOUT, place_key
from jess.commands.models.roles import models_for
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from shared.models_contract import Place

# The fewest that every provider takes
_WRITTEN_TOKENS = 16
_ORDER = "Only the web search matters. Reply with OK and nothing else."


@dataclass(frozen=True)
class ProviderResult:
    """A page found. `text`: its excerpt, empty when there is none."""

    address: str
    title: str
    text: str


class _Citation(BaseModel):
    url: str
    title: str | None = None
    content: str | None = None


class _Annotation(BaseModel):
    type: Literal["url_citation"]
    url_citation: _Citation


class _Message(BaseModel):
    annotations: list[Any] | None = None


class _Choice(BaseModel):
    message: _Message


class _Answer(BaseModel):
    choices: list[_Choice]


async def provider_search(
    database: Database, secrets: SecretsClient, user_id: UUID, purpose: Purpose, query: str
) -> list[ProviderResult]:
    """
    What OpenRouter finds for these words, by its first model of those the purpose's role uses, as a background call.

    OverLimitError: there is no room for it, and nothing was sent. Any other failure is a `ModelCallError` too, but a
    stopped run's `RunStoppedError`.
    """
    async with database.transaction(user_id=user_id) as session:
        picks, key = await models_for(session, purpose.role), await place_key(session, Place.OPENROUTER)
    # The one place that searches: what it writes is never read, so any of its models will do
    model = next((each.model for each in picks if each.place is Place.OPENROUTER), None)
    if model is None:
        raise NoModelPickedError
    if key is None:
        raise NoModelKeyError
    transport = PaidTransport(database, secrets, Caller(user_id, Place.OPENROUTER, key, purpose))
    async with httpx2.AsyncClient(transport=transport, trust_env=False) as client:
        answer = await client.post(f"{ABOUT[Place.OPENROUTER].api}/chat/completions", json=_asked(model, query))
    return _results(answer.content)


def _asked(model: str, query: str) -> dict[str, Any]:
    return {
        "model": model,
        # The words alone in your message: it is what OpenRouter searches for
        "messages": [{"role": "system", "content": _ORDER}, {"role": "user", "content": query}],
        "plugins": [WEB_SEARCH],
        "max_tokens": _WRITTEN_TOKENS,
        "stream": False,
        "usage": {"include": True},
    }


def _results(content: bytes) -> list[ProviderResult]:
    """The pages attached to the answer, each once. UnreadableAnswerError: it isn't an answer."""
    try:
        choices = _Answer.model_validate_json(content).choices
    except ValidationError:
        raise UnreadableAnswerError from None
    if not choices:
        raise UnreadableAnswerError
    found: dict[str, ProviderResult] = {}
    for each in choices[0].message.annotations or []:
        try:
            page = _Annotation.model_validate(each).url_citation
        except ValidationError:
            continue
        if _is_web(page.url):
            found.setdefault(page.url, ProviderResult(page.url, page.title or "", page.content or ""))
    return list(found.values())


def _is_web(address: str) -> bool:
    try:
        parts = urlsplit(address)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.hostname)
