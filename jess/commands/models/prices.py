"""
The models of each place and their prices (tech §4.3, §4.7), read through `secrets`: at a key's test, then every day (`daily`).

Only a model whose price is known can be picked or called, as each call is paid for before it is sent. One whose
price depends on what answers, as OpenRouter's own router's does, is left out. OpenAI and Anthropic give no prices:
theirs are those of the same models in OpenRouter's public list (`jess.ai.places`). What doesn't write text is left out
too: the models that transcribe, those that find by meaning and those that read aloud are read with them, and kept apart
(`jess.commands.models.speech`, `embeddings`, `voices`).
"""

from collections.abc import Collection, Sequence
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError, NotFoundError
from jess.commands.models.embeddings import read_embedding_models
from jess.commands.models.listing import EndDate, PricesUnreadError, keep_listed
from jess.commands.models.picks import Pick
from jess.commands.models.places import ABOUT, place_keys
from jess.commands.models.private import private_offers
from jess.commands.models.speech import read_speech_models
from jess.commands.models.voices import read_voice_models
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretNotFoundError
from jess.db.model_models import MODEL_LENGTH, ModelPrice
from jess.db.user import require_user
from shared.models_contract import Place

MILLION = 1_000_000
# PostgreSQL's integers
_MOST_TOKENS = 2_000_000_000
# What the public scores are out of
_MOST_SCORED = 100

type _Price = Annotated[Decimal, Field(ge=0, lt=1000, allow_inf_nan=False)]
type _Tokens = Annotated[int, Field(gt=0, le=_MOST_TOKENS)]


def _score_of(benchmarks: object) -> Decimal | None:
    """The general score of the public benchmarks, out of 100. Anything else than one is none."""
    of = benchmarks.get("artificial_analysis") if isinstance(benchmarks, dict) else None
    score = of.get("intelligence_index") if isinstance(of, dict) else None
    if isinstance(score, bool) or not isinstance(score, int | float) or not 0 < score <= _MOST_SCORED:
        return None
    # As it is kept, where one under half a hundredth is zero
    return round(Decimal(str(score)), 2) or None


class ModelNotListedError(NotFoundError):
    def __init__(self, pick: Pick) -> None:
        super().__init__(f"{ABOUT[pick.place].label} lists no model {pick.model} with a price")


class _Pricing(BaseModel):
    prompt: _Price
    completion: _Price
    request: _Price = Decimal(0)
    # Of a token found in the cache. None: as any other
    input_cache_read: _Price | None = None
    # Dearer ways to bill the same tokens: written to the cache, thought before the answer
    input_cache_write: _Price = Decimal(0)
    internal_reasoning: _Price = Decimal(0)


class _Shape(BaseModel):
    input_modalities: list[str] = []
    output_modalities: list[str] = []


class _Top(BaseModel):
    max_completion_tokens: _Tokens | None = None


class Listed(BaseModel):
    id: Annotated[str, StringConstraints(min_length=1, max_length=MODEL_LENGTH, pattern=r"^[\x21-\x7e]+$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    context_length: _Tokens
    pricing: _Pricing
    architecture: _Shape = _Shape()
    top_provider: _Top = _Top()
    supported_parameters: list[str] = []
    score: Annotated[Decimal | None, BeforeValidator(_score_of), Field(alias="benchmarks")] = None
    expiration_date: EndDate = None


class ModelView(BaseModel):
    """A model to pick, with its price in dollars for a million tokens, read and written."""

    place: Place
    model: str
    name: str
    read_per_million: float
    written_per_million: float
    context_tokens: int
    # It takes tools, which conversations and planning need, and pictures
    tools: bool
    sees: bool


_ENTRY = TypeAdapter(Listed)


def entries_of(listed: list[Any]) -> list[Listed]:
    """The models of a list, but those it can't be sure of the price of."""
    found: dict[str, Listed] = {}
    for each in listed:
        try:
            entry = _ENTRY.validate_python(each)
        except ValidationError:
            continue
        if "text" in entry.architecture.output_modalities:
            found[entry.id] = entry
    if not found:
        raise PricesUnreadError
    return list(found.values())


async def read_prices(session: AsyncSession, client: SecretsClient, places: Collection[Place] = tuple(Place)) -> int:
    """
    Read the lists of these places and keep them in place of the last ones. How many models there are.

    Without the whole of a place's lists, none of its own change, and the error comes once the others are read.
    """
    from jess.ai.places import PLACES  # noqa: PLC0415 - `jess.ai` uses the commands

    keys = {place: key for place, key in (await place_keys(session)).items() if place in places}
    if not keys:
        raise SecretNotFoundError
    user, count, failed = await require_user(session), 0, None
    for place, key in keys.items():
        try:
            async with session.begin_nested():
                entries = await PLACES[place].listed(client, user, key)
                await save_prices(session, entries, place)
                count += len(entries)
                if place is Place.OPENROUTER:
                    count += await _read_other_kinds(session, client, user, key)
        except CommandError as error:
            failed = error
    if failed is not None:
        raise failed
    return count


async def _read_other_kinds(session: AsyncSession, client: SecretsClient, user: UUID, key: UUID) -> int:
    offers = await private_offers(client, user, key)
    count = await read_speech_models(session, client, key, offers)
    count += await read_embedding_models(session, client, key, offers)
    return count + await read_voice_models(session, client, key, offers)


async def save_prices(session: AsyncSession, entries: Sequence[Listed], place: Place = Place.OPENROUTER) -> None:
    await keep_listed(session, ModelPrice, [{"place": place.value, **row_of(each)} for each in entries], place)


def row_of(entry: Listed) -> dict[str, Any]:
    """As `ModelPrice` keeps it, at the dearest way to bill each token."""
    price = entry.pricing
    return {
        "model": entry.id,
        "name": entry.name[:200],
        "read_price": max(price.prompt, price.input_cache_write),
        "written_price": max(price.completion, price.internal_reasoning),
        "call_price": price.request,
        "plain_price": price.prompt,
        "cached_price": price.prompt if price.input_cache_read is None else price.input_cache_read,
        "context_tokens": entry.context_length,
        "max_written_tokens": min(
            entry.top_provider.max_completion_tokens or entry.context_length, entry.context_length
        ),
        "tools": "tools" in entry.supported_parameters,
        "sees": "image" in entry.architecture.input_modalities,
        "score": entry.score,
        "ends_on": entry.expiration_date,
    }


async def list_models(session: AsyncSession) -> list[ModelView]:
    """The models to pick from, by name."""
    rows = (
        await session.execute(select(ModelPrice).order_by(ModelPrice.name, ModelPrice.place, ModelPrice.model))
    ).scalars()
    return [_view(row) for row in rows]


def _view(row: ModelPrice) -> ModelView:
    return ModelView(
        place=Place(row.place),
        model=row.model,
        name=row.name,
        read_per_million=float(row.read_price * MILLION),
        written_per_million=float(row.written_price * MILLION),
        context_tokens=row.context_tokens,
        tools=row.tools,
        sees=row.sees,
    )


def pick_of(row: ModelPrice) -> Pick:
    return Pick(place=Place(row.place), model=row.model)


async def price_of(session: AsyncSession, pick: Pick) -> ModelPrice:
    its = select(ModelPrice).where(ModelPrice.place == pick.place.value, ModelPrice.model == pick.model)
    if (row := (await session.execute(its)).scalar_one_or_none()) is None:
        raise ModelNotListedError(pick)
    return row


async def examples(session: AsyncSession) -> tuple[Pick, Pick]:
    """A main and a cheap model of invented names, for the commands' examples."""
    listed = [
        Listed(
            id=f"example/{name}",
            name=name,
            context_length=100_000,
            pricing=_Pricing(prompt=Decimal(price) / MILLION, completion=Decimal(price * 5) / MILLION),
        )
        for name, price in (("large", 4), ("small", 1))
    ]
    await save_prices(session, listed)
    main, cheap = (Pick(place=Place.OPENROUTER, model=each.id) for each in listed)
    return main, cheap
