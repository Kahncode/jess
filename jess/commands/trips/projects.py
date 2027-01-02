"""
The project a trip is kept under (features §7b): what you prepare for it, and its bookings, go there.

The one you have for it already, or else a new one with the place and its days. One you had is never changed.
"""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, OriginKind, Preset
from jess.commands.items.create import CreateItem
from jess.commands.zones import zone_or_utc
from jess.db.models import Item, Space
from jess.db.trip_models import Trip


async def is_open_project(session: AsyncSession, item_id: UUID) -> bool:
    query = select(Item.id).where(Item.id == item_id, Item.preset == Preset.PROJECT, Item.status.in_(OPEN_STATUSES))
    return (await session.execute(query)).first() is not None


async def project_for(session: AsyncSession, place: str) -> tuple[UUID, str] | None:
    """An open project of yours with the place in its title, when there is one alone that no trip has."""
    query = select(Item.id, Item.title).where(Item.preset == Preset.PROJECT, Item.status.in_(OPEN_STATUSES))
    query, words = query.where(Item.id.not_in(select(Trip.project_id))), _words(place)
    named = [(each.id, each.title) for each in await session.execute(query) if _has(_words(each.title), words)]
    return named[0] if len(named) == 1 else None


def _words(text: str) -> list[str]:
    return "".join(each if each.isalnum() else " " for each in text.casefold()).split()


def _has(said: list[str], words: list[str]) -> bool:
    """As whole words: "Nice" isn't in "A nicer kitchen"."""
    return bool(words) and any(said[at : at + len(words)] == words for at in range(len(said)))


async def new_project(  # noqa: PLR0913 - what the trip says
    session: AsyncSession,
    place: str,
    starts_at: datetime,
    ends_at: datetime | None,
    *,
    space_id: UUID | None,
    untrusted: bool,
) -> UUID:
    """Its days are the project's time box. With no end yet, it has none."""
    if space_id is None:
        space_id = (await session.execute(select(Space.id).order_by(Space.id).limit(1))).scalar_one()
    more: dict[str, Any] = {"origin_kind": OriginKind.EXTRACTED, "tainted": True} if untrusted else {}
    if ends_at is not None:
        zone = await zone_or_utc(session)
        last = (ends_at - timedelta(microseconds=1)).astimezone(zone).date()
        more |= {"time_box_start": starts_at.astimezone(zone).date(), "time_box_end": last}
    new = CreateItem(title=place, preset=Preset.PROJECT, space_id=space_id, **more)
    return (await new.apply(session)).value.id
