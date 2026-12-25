"""
The provider's models and their prices (tech §4.3, §4.7), read through the broker: at the key's test, then every day.

Only a model whose price is known can be picked or called, as each call is paid for before it is sent. One whose
price depends on what answers, as OpenRouter's own router's does, is left out. So is what doesn't write text.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, time, timedelta
from decimal import Decimal
from http import HTTPStatus
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.models.key import NEEDS_KEY, ask_provider, models_key
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretNotFoundError
from jess.db.model_models import MODEL_LENGTH, ModelPrice
from jess.db.user import require_user
from jess.settings import get_settings

MILLION = 1_000_000
# PostgreSQL's integers
_MOST_TOKENS = 2_000_000_000
_READ_AGAIN_AT = time(4)

type _Price = Annotated[Decimal, Field(ge=0, lt=1000, allow_inf_nan=False)]
type _Tokens = Annotated[int, Field(gt=0, le=_MOST_TOKENS)]


class PricesUnreadError(CommandError):
    status = 502
    code = "prices_unread"

    def __init__(self) -> None:
        super().__init__("OpenRouter didn't give its models with their prices, so the last ones stay")


class ModelNotListedError(NotFoundError):
    def __init__(self, model: str) -> None:
        super().__init__(f"OpenRouter lists no model {model} with a price")


class _Pricing(BaseModel):
    prompt: _Price
    completion: _Price
    request: _Price = Decimal(0)
    # Dearer ways to bill the same tokens: written to the cache, thought before the answer
    input_cache_write: _Price = Decimal(0)
    internal_reasoning: _Price = Decimal(0)


class _Shape(BaseModel):
    input_modalities: list[str] = []
    output_modalities: list[str] = []


class _Top(BaseModel):
    max_completion_tokens: _Tokens | None = None


class _Listed(BaseModel):
    id: Annotated[str, StringConstraints(min_length=1, max_length=MODEL_LENGTH, pattern=r"^[\x21-\x7e]+$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    context_length: _Tokens
    pricing: _Pricing
    architecture: _Shape = _Shape()
    top_provider: _Top = _Top()
    supported_parameters: list[str] = []


class _List(BaseModel):
    data: list[Any]


class ModelView(BaseModel):
    """A model to pick, with its price in dollars for a million tokens, read and written."""

    model: str
    name: str
    read_per_million: float
    written_per_million: float
    context_tokens: int
    # It takes tools, which conversations and planning need, and pictures
    tools: bool
    sees: bool


_ENTRY = TypeAdapter(_Listed)


def _entries(body: bytes) -> list[_Listed]:
    """The models of a list, but those it can't be sure of the price of."""
    try:
        listed = _List.model_validate_json(body).data
    except ValidationError:
        raise PricesUnreadError from None
    found: dict[str, _Listed] = {}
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


async def read_prices(session: AsyncSession, client: SecretsClient) -> int:
    """Read the list and keep it in place of the last one. How many models it has; without a whole list, none change."""
    if (secret_id := await models_key(session)) is None:
        raise SecretNotFoundError
    answer = await ask_provider(client, await require_user(session), secret_id, "/models")
    if answer.status != HTTPStatus.OK:
        raise PricesUnreadError
    entries = _entries(answer.body)
    await save_prices(session, entries)
    return len(entries)


async def save_prices(session: AsyncSession, entries: Sequence[_Listed]) -> None:
    user_id, now = await require_user(session), await database_now(session)
    rows = [{"id": uuid.uuid7(), "user_id": user_id, "read_at": now, **_row(entry)} for entry in entries]
    statement = upsert(ModelPrice)
    changed = {name: statement.excluded[name] for name in rows[0] if name not in {"id", "user_id", "model"}}
    # In one order, so two reads at once never wait for each other
    rows.sort(key=lambda row: row["model"])
    await session.execute(statement.on_conflict_do_update(index_elements=["user_id", "model"], set_=changed), rows)
    await session.execute(delete(ModelPrice).where(ModelPrice.model.not_in([entry.id for entry in entries])))


def _row(entry: _Listed) -> dict[str, Any]:
    price = entry.pricing
    return {
        "model": entry.id,
        "name": entry.name[:200],
        "read_price": max(price.prompt, price.input_cache_write),
        "written_price": max(price.completion, price.internal_reasoning),
        "call_price": price.request,
        "context_tokens": entry.context_length,
        "max_written_tokens": min(
            entry.top_provider.max_completion_tokens or entry.context_length, entry.context_length
        ),
        "tools": "tools" in entry.supported_parameters,
        "sees": "image" in entry.architecture.input_modalities,
    }


async def list_models(session: AsyncSession) -> list[ModelView]:
    """The models to pick from, by name."""
    rows = (await session.execute(select(ModelPrice).order_by(ModelPrice.name, ModelPrice.model))).scalars()
    return [_view(row) for row in rows]


def _view(row: ModelPrice) -> ModelView:
    return ModelView(
        model=row.model,
        name=row.name,
        read_per_million=float(row.read_price * MILLION),
        written_per_million=float(row.written_price * MILLION),
        context_tokens=row.context_tokens,
        tools=row.tools,
        sees=row.sees,
    )


async def price_of(session: AsyncSession, model: str) -> ModelPrice:
    row = (await session.execute(select(ModelPrice).where(ModelPrice.model == model))).scalar_one_or_none()
    if row is None:
        raise ModelNotListedError(model)
    return row


async def examples(session: AsyncSession) -> tuple[str, str]:
    """A main and a cheap model of invented names, for the commands' examples."""
    listed = [
        _Listed(
            id=f"example/{name}",
            name=name,
            context_length=100_000,
            pricing=_Pricing(prompt=Decimal(price) / MILLION, completion=Decimal(price * 5) / MILLION),
        )
        for name, price in (("large", 4), ("small", 1))
    ]
    await save_prices(session, listed)
    return listed[0].id, listed[1].id


async def _script(session: AsyncSession) -> Outcome:
    client = SecretsClient(get_settings().secrets)
    try:
        count = await read_prices(session, client)
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    finally:
        await client.close()
    return Outcome(result=RunResult.SILENT, output=f"Read the prices of {count} models")


def _next_read(after: datetime) -> datetime:
    today = datetime.combine(after.date(), _READ_AGAIN_AT, after.tzinfo)
    return today if today > after else today + timedelta(days=1)


ROUTINE = register_routine(
    Routine(
        name="models.prices",
        label="the reading of the models' prices",
        script=_script,
        next_time=_next_read,
        needs=(NEEDS_KEY,),
    )
)
