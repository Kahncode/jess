"""
For speech, reading aloud and the brain's search, the models that something offers with zero data retention (tech §4.3, D115).

Two lists say it: which models are of the kind, and what is offered with zero data retention, at which price. Any of
those offers may answer, so a model's price is its dearest.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError

from jess.commands.models.listing import EndDate, read_list
from jess.commands.secrets.client import SecretsClient
from jess.db.model_models import MODEL_LENGTH

# What every request to one of these models asks of OpenRouter
PRIVATELY = {"zdr": True, "data_collection": "deny"}

type _Price = Annotated[Decimal, Field(ge=0, lt=1000, allow_inf_nan=False)]


class Pricing(BaseModel):
    prompt: _Price
    completion: _Price = Decimal(0)


type Offers = Mapping[str, list[Pricing]]


class Named(BaseModel):
    id: Annotated[str, StringConstraints(min_length=1, max_length=MODEL_LENGTH, pattern=r"^[\x21-\x7e]+$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _Ending(Named):
    expiration_date: EndDate = None


@dataclass(frozen=True)
class PrivateModel:
    model: str
    name: str
    price: Decimal
    ends_on: date | None


class _Offer(BaseModel):
    model_id: str
    pricing: Pricing


def readable[T: BaseModel](kind: type[T], listed: list[Any]) -> list[T]:
    """The entries that can be read."""
    adapter, found = TypeAdapter(kind), []
    for each in listed:
        try:
            found.append(adapter.validate_python(each))
        except ValidationError:
            continue
    return found


async def private_offers(client: SecretsClient, user: UUID, secret_id: UUID) -> Offers:
    """The prices of each model offered with zero data retention."""
    offers: dict[str, list[Pricing]] = {}
    for offer in readable(_Offer, await read_list(client, user, secret_id, "/endpoints/zdr")):
        offers.setdefault(offer.model_id, []).append(offer.pricing)
    return offers


async def private_models(  # noqa: PLR0913 - where to read, and what
    client: SecretsClient,
    user: UUID,
    secret_id: UUID,
    offers: Offers,
    *,
    kind: str,
    price: Callable[[Pricing], Decimal],
) -> list[PrivateModel]:
    """Each model, at its dearest price, whose output is of this kind and is offered so."""
    listed = readable(_Ending, await read_list(client, user, secret_id, f"/models?output_modalities={kind}"))
    found = {each.id: each for each in listed if each.id in offers}
    return [
        PrivateModel(model, each.name[:200], max(price(offer) for offer in offers[model]), each.expiration_date)
        for model, each in found.items()
    ]
