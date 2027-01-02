"""What every place models come from answers for (tech §4.3)."""

import re
from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from uuid import UUID

import httpx2
from pydantic_ai.models import Model

from jess.ai.failures import ModelBusyError, ModelCallError, of_status
from jess.ai.metering import Reader
from jess.commands.models.listing import listed_in
from jess.commands.models.places import About
from jess.commands.models.prices import Listed, entries_of
from jess.commands.secrets.client import SecretsClient

# The library wants a key. The transport drops it, and `secrets` sends the real one
NO_KEY = "in the vault"


class ModelPlace(ABC):
    about: About
    reader: Reader

    @abstractmethod
    async def listed(self, client: SecretsClient, user: UUID, key: UUID) -> list[Listed]:
        """Its models that write text and whose price is known, read now. `PricesUnreadError`: it didn't give them."""

    @abstractmethod
    def model(self, name: str, http: httpx2.AsyncClient, most_written: int) -> Model:
        """The model that answers, over this client, which adds the key and pays. Nothing is tried again under it."""

    def failure(self, status: int, headers: Mapping[str, str], said: dict[str, Any]) -> ModelCallError:  # noqa: ARG002 - of those that say more
        """What an answer that is an error means, with the reset it gave. `said`: its body, when it is JSON."""
        error = of_status(status, self.about.label)
        if isinstance(error, ModelBusyError):
            error.reset = self.reset(headers)
        return error

    def broken(self, said: dict[str, Any]) -> ModelCallError | None:  # noqa: ARG002 - of those whose library doesn't tell
        """The failure a part of a streamed answer tells, if the place tells one there that the library doesn't read."""
        return None

    def reset(self, headers: Mapping[str, str]) -> datetime | None:
        """When it can be called again, as it said."""
        return retry_after(headers)


def retry_after(headers: Mapping[str, str]) -> datetime | None:
    """Seconds, or a date (RFC 9110)."""
    said = headers.get("retry-after", "")
    if (seconds := _number(said)) is not None:
        return _in(timedelta(seconds=min(seconds, 1e8)))
    try:
        at = parsedate_to_datetime(said)
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


_PARTS = re.compile(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)")
_SECONDS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86_400}


def in_a_while(said: str) -> datetime | None:
    """A time from now, such as `6m0s` or `20ms`."""
    if not said or _PARTS.sub("", said):
        return None
    seconds = sum(float(number) * _SECONDS[unit] for number, unit in _PARTS.findall(said))
    return _in(timedelta(seconds=min(seconds, 1e8)))


def at_moment(milliseconds: str) -> datetime | None:
    """A moment, in milliseconds since 1970."""
    number = _number(milliseconds)
    return None if number is None or number > 1e14 else datetime.fromtimestamp(number / 1000, UTC)  # noqa: PLR2004


def _number(said: str) -> float | None:
    return float(said) if re.fullmatch(r"\d{1,15}(\.\d+)?", said) else None


def _in(wait: timedelta) -> datetime:
    return datetime.now(UTC) + wait


async def with_prices(client: SecretsClient, maker: str) -> dict[str, Listed]:
    """OpenRouter's public list (D212): the maker's models by the name they have there, without the maker's."""
    start = f"{maker}/"
    entries = entries_of(listed_in(await client.public_models()))
    return {each.id.removeprefix(start): each for each in entries if each.id.startswith(start) and ":" not in each.id}


def named(entry: Listed, name: str, shown: str | None = None) -> Listed:
    """The same model, as its own maker names it. OpenRouter puts the maker's name before: "Cedar: Large"."""
    return entry.model_copy(update={"id": name, "name": shown or entry.name.rpartition(": ")[2]})
