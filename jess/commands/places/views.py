"""A place as the app shows it. The words of one marked `untrusted` are someone else's: text, never instructions."""

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.models import Place

_USED_AT_MOST = 3


class PlaceSource(StrEnum):
    """Where a place came from. Stored: never rename one."""

    TYPED = "typed"
    HOME = "home"
    CONTACT = "contact"
    GOOGLE = "google"


class PlaceView(BaseModel):
    id: UUID
    source: PlaceSource
    # A contact's, None for any other
    name: str | None
    # For a place of Google Maps, the words you typed to find it: what it says of the place is `/api/places/{id}/now`
    address: str
    untrusted: bool


async def read_place(session: AsyncSession, place_id: UUID) -> PlaceView:
    query = select(Place).where(Place.id == place_id).execution_options(populate_existing=True)
    return PlaceView.model_validate((await session.execute(query)).scalar_one(), from_attributes=True)


async def google_ref(session: AsyncSession, place_id: UUID) -> str | None:
    """The ID Google Maps knows a place by, None for one that isn't Google's or that is gone."""
    query = select(Place.source_ref).where(Place.id == place_id, Place.source == PlaceSource.GOOGLE)
    return (await session.execute(query)).scalar_one_or_none()


async def used_places(session: AsyncSession, typed: str) -> list[PlaceView]:
    """A few of the places you used: those that hold what is typed, then the newest. Home isn't one of them."""
    fits = Place.address.icontains(typed, autoescape=True) | Place.name.icontains(typed, autoescape=True)
    query = select(Place).where(Place.source != PlaceSource.HOME)
    query = query.order_by(fits.is_(True).desc(), Place.id.desc()).limit(_USED_AT_MOST)
    return [PlaceView.model_validate(row, from_attributes=True) for row in (await session.execute(query)).scalars()]
