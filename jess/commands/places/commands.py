"""
Set where an item happens. A place already known is used again, so what is attached to it is said once.

To use one of your places by its id, or to remove an item's, change its `place_id` (`jess.commands.items.change`).
"""

import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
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
    # For a place of Google Maps, the words you typed to find it, never Google's (D103)
    address: Address
    # A contact's
    name: PlaceName | None = None
    # A contact's or Google's id there
    source_ref: SourceRef | None = None

    @model_validator(mode="after")
    def _whole(self) -> Self:
        if (self.name is not None) != (self.source is PlaceSource.CONTACT):
            msg = "Only a contact's place has a name"
            raise ValueError(msg)
        if (self.source_ref is not None) != (self.source in _FOUND):
            msg = "A place found has an id there; home and a typed address have none"
            raise ValueError(msg)
        return self


class SetPlace(Command[ItemView]):
    command = "items.set_place"
    item_id: UUID
    place: NewPlace

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id, lock=True)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item)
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
        return (await session.execute(query.order_by(Place.id).limit(1))).scalar_one_or_none()

    async def _add(self, session: AsyncSession) -> UUID:
        place_id, user_id = uuid.uuid7(), await require_user(session)
        values = self.place.model_dump() | {"untrusted": self.place.source is PlaceSource.CONTACT}
        await session.execute(insert(Place).values(id=place_id, user_id=user_id, **values))
        return place_id

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Pick up the car")
        place = NewPlace(source=PlaceSource.GOOGLE, address="garage example", source_ref="ChIJexample")
        return cls(item_id=item.id, place=place)
