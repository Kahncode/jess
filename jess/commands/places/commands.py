"""
Set where an item happens. A place already known is used again, so what is attached to it is said once.

To use one of your places by its id, or to remove an item's, change its `place_id` (`jess.commands.items.change`).
"""

import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import ItemDroppedError, ItemView, Status, get_item, quoted, view
from jess.commands.items.create import example_item
from jess.commands.layer import Command, Done
from jess.commands.places.views import PlaceSource
from jess.db.models import Item, Place
from jess.db.user import require_user
from jess.providers.contacts import ADDRESS_LENGTH, CONTACT_NAME_LENGTH

# No control character: PostgreSQL stores no NUL
NO_CONTROLS = r"^[^\x00-\x1f\x7f-\x9f]*$"
Address = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=ADDRESS_LENGTH, pattern=NO_CONTROLS)
]
PlaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CONTACT_NAME_LENGTH, pattern=NO_CONTROLS)
]
SourceRef = Annotated[str, StringConstraints(min_length=1, max_length=1024, pattern=r"^[A-Za-z0-9_/-]+$")]
_FOUND = frozenset({PlaceSource.CONTACT, PlaceSource.GOOGLE})


class NewPlace(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    source: PlaceSource
    address: Address
    # A contact's or Google's: their name and their id there
    name: PlaceName | None = None
    source_ref: SourceRef | None = None
    latitude: Annotated[float, Field(ge=-90, le=90)] | None = None
    longitude: Annotated[float, Field(ge=-180, le=180)] | None = None

    @model_validator(mode="after")
    def _whole(self) -> Self:
        named = self.source in _FOUND
        if (self.name is not None, self.source_ref is not None) != (named, named):
            msg = "A place found has a name and an id there; home and a typed address have neither"
            raise ValueError(msg)
        if (self.latitude is None) != (self.longitude is None):
            msg = "A position is a latitude and a longitude"
            raise ValueError(msg)
        return self


class SetPlace(Command[ItemView]):
    command = "items.set_place"
    item_id: UUID
    place: NewPlace

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id, lock=True)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item.title)
        place_id = await self._known(session) or await self._add(session)
        await session.execute(update(Item).where(Item.id == item.id).values(place_id=place_id))
        item = await get_item(session, item.id)
        # Not the place's name: it may be someone else's words
        return Done(f"Changed {quoted(item.title)}: place", view(item), space_id=item.space_id)

    async def _known(self, session: AsyncSession) -> UUID | None:
        place = self.place
        query = select(Place.id).where(Place.source == place.source)
        match place.source:
            case PlaceSource.TYPED:
                query = query.where(func.lower(Place.address) == place.address.lower())
            case PlaceSource.CONTACT:
                query = query.where(Place.source_ref == place.source_ref, Place.address == place.address)
            case PlaceSource.GOOGLE:
                query = query.where(Place.source_ref == place.source_ref)
            case PlaceSource.HOME:
                pass  # there is one
        place_id = (await session.execute(query.order_by(Place.id).limit(1))).scalar_one_or_none()
        if place_id is not None and place.latitude is not None:
            unknown = update(Place).where(Place.id == place_id, Place.latitude.is_(None))
            await session.execute(unknown.values(latitude=place.latitude, longitude=place.longitude))
        return place_id

    async def _add(self, session: AsyncSession) -> UUID:
        place_id, user_id = uuid.uuid7(), await require_user(session)
        values = self.place.model_dump() | {"untrusted": self.place.source in _FOUND}
        await session.execute(insert(Place).values(id=place_id, user_id=user_id, **values))
        return place_id

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Pick up the car")
        place = NewPlace(
            source=PlaceSource.GOOGLE,
            name="Garage Example",
            address="Rue Haute 12, 1000 Exampleton",
            source_ref="ChIJexample",
            latitude=50.84,
            longitude=4.35,
        )
        return cls(item_id=item.id, place=place)
