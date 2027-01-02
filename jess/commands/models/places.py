"""
Where models come from (tech §4.3, D212): what Jess says of each place, and the key it is reached with.

None is required, and several can be used at once. What a place answers, and how it is called, is `jess.ai.places`'.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import Need
from jess.db.secret_models import SecretRow
from shared.models_contract import PLACE_HOSTS, Place
from shared.secrets_contract import Kind, SecretDetails


@dataclass(frozen=True)
class About:
    place: Place
    # What you know it by
    label: str
    # Where its API begins, at its one host
    api: str
    # How you get its key again
    get_again: str
    # What it keeps of what it is sent, in a line, when it doesn't promise to keep nothing. None: that is for your
    # settings there
    keeps: str | None = None
    # The header its key goes in, and what is before it
    header: str = "Authorization"
    prefix: str = "Bearer "
    # Sent with every request, and those the model library may set
    headers: Mapping[str, str] | None = None
    passes: tuple[str, ...] = ()
    # Each call costs money. Otherwise it is recorded with its tokens, and no limit stops it
    paid: bool = True

    @property
    def details(self) -> SecretDetails:
        return SecretDetails(
            name=f"{self.label} key",
            purpose="For my models",
            kind=Kind.API_KEY,
            connection=self.place.value,
            standalone=True,
            allowed_hosts=[PLACE_HOSTS[self.place]],
            get_again=self.get_again,
        )


def _at(place: Place, path: str) -> str:
    return f"https://{PLACE_HOSTS[place]}{path}"


ABOUT: dict[Place, About] = {
    each.place: each
    for each in (
        About(Place.OPENROUTER, "OpenRouter", _at(Place.OPENROUTER, "/api/v1"), "OpenRouter, Keys, Create key"),
        About(
            Place.OPENAI,
            "OpenAI",
            _at(Place.OPENAI, "/v1"),
            "OpenAI Platform, API keys, Create new secret key",
            keeps="OpenAI keeps what it is sent for up to 30 days, to look for abuse",
        ),
        About(
            Place.ANTHROPIC,
            "Anthropic",
            _at(Place.ANTHROPIC, ""),
            "Claude Console, API keys, Create key",
            keeps="Anthropic keeps what it is sent for up to 30 days, and longer what breaks its rules",
            header="x-api-key",
            prefix="",
            headers={"anthropic-version": "2023-06-01"},
            passes=("anthropic-version", "anthropic-beta"),
        ),
    )
}


def paid_by_use(place: Place) -> bool:
    return ABOUT[place].paid


_OURS = SecretRow.connection.in_(list(PLACE_HOSTS)) & (SecretRow.kind == Kind.API_KEY)
_HELD = SecretRow.missing_since.is_(None) | SecretRow.back_at.is_not(None)


async def place_keys(session: AsyncSession) -> dict[Place, UUID]:
    """The places that can be used now, each with its key: not one the vault has lost."""
    query = select(SecretRow.connection, SecretRow.id).where(_OURS, _HELD).order_by(SecretRow.id)
    return {Place(connection): secret_id for connection, secret_id in (await session.execute(query)).all()}


async def place_key(session: AsyncSession, place: Place) -> UUID | None:
    return (await place_keys(session)).get(place)


class ModelPlaceView(BaseModel):
    place: Place
    label: str
    # It has a key, which the vault holds
    ready: bool
    # How to get one
    get_key: str
    # What it keeps of what it is sent, when it doesn't promise to keep nothing. None: that is set there
    keeps: str | None


async def read_places(session: AsyncSession) -> list[ModelPlaceView]:
    keys = await place_keys(session)
    return [
        ModelPlaceView(
            place=each.place, label=each.label, ready=each.place in keys, get_key=each.get_again, keeps=each.keeps
        )
        for each in ABOUT.values()
    ]


async def _has_a_place(session: AsyncSession) -> bool:
    return bool(await place_keys(session))


NEEDS_PLACE = Need(what="a place my models come from", present=_has_a_place)
