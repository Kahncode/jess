"""The provider's lists of models: read whole or not at all, and kept in place of the last one."""

import uuid
from datetime import date
from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ValidationError
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError
from jess.commands.models.key import ask_place
from jess.commands.models.places import ABOUT
from jess.commands.secrets.client import SecretsClient
from jess.db.model_models import EmbeddingModel, ModelPrice, SpeechModel, VoiceModel
from jess.db.user import require_user
from shared.models_contract import Place


def _day_of(value: object) -> date | None:
    try:
        return date.fromisoformat(value[:10]) if isinstance(value, str) else None
    except ValueError:
        return None


# As the list gives it: anything else is no date, never a reason to leave the model out
type EndDate = Annotated[date | None, BeforeValidator(_day_of)]


class PricesUnreadError(CommandError):
    status = 502
    code = "prices_unread"

    def __init__(self, place: Place = Place.OPENROUTER) -> None:
        super().__init__(f"{ABOUT[place].label} didn't give its models with their prices, so the last ones stay")


class _List(BaseModel):
    data: list[Any]


def listed_in(body: bytes, place: Place = Place.OPENROUTER) -> list[Any]:
    try:
        return _List.model_validate_json(body).data
    except ValidationError:
        raise PricesUnreadError(place) from None


async def read_list(
    client: SecretsClient, user: UUID, secret_id: UUID, path: str, place: Place = Place.OPENROUTER
) -> list[Any]:
    answer = await ask_place(client, user, place, secret_id, path)
    if answer.status != HTTPStatus.OK:
        raise PricesUnreadError(place)
    return listed_in(answer.body, place)


async def keep_listed(
    session: AsyncSession,
    table: type[ModelPrice | SpeechModel | EmbeddingModel | VoiceModel],
    listed: list[dict[str, Any]],
    place: Place | None = None,
) -> None:
    """The rows of a list, by their `model`: the ones it no longer has go. `place`: whose, in a table of several."""
    user_id, now = await require_user(session), await database_now(session)
    rows = [{"id": uuid.uuid7(), "user_id": user_id, "read_at": now, **row} for row in listed]
    gone, same = table.model.not_in([row["model"] for row in rows]), ["user_id", "model"]
    if place is not None:
        gone, same = gone & (ModelPrice.place == place.value), ["user_id", "place", "model"]
    if rows:
        statement = upsert(table)
        changed = {name: statement.excluded[name] for name in rows[0] if name not in {"id", *same}}
        # In one order, so two reads at once never wait for each other
        rows.sort(key=lambda row: row["model"])
        await session.execute(statement.on_conflict_do_update(index_elements=same, set_=changed), rows)
    await session.execute(delete(table).where(gone))
