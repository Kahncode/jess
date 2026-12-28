"""
Opening hours: when the other side can be reached (features §7), such as a bank, or whoever your calls are with.

They belong to a place, so every item there has them, to one item, to a mode of work, or to a person
(`jess.commands.people.hours`), and stay in their own time zone (tech §3.10). They are facts, not rules: they have no strength.
"""

import uuid
from datetime import date
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import ColumnElement, delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.scheduling.hours import Hours, WeeklyRange, read_hours, remove_hours, save_hours
from jess.commands.scheduling.scope import Scope, named
from jess.commands.settings import TimeZone
from jess.db.models import Place
from jess.db.scheduling_models import OpeningHours
from jess.db.user import require_user


class NewOpening(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    # Theirs
    time_zone: TimeZone
    hours: Hours


class OpeningView(BaseModel):
    # One of the three
    place_id: UUID | None
    item_id: UUID | None
    mode: Mode | None
    time_zone: str
    hours: Hours


class KnownOpening(OpeningView):
    """With those of a person, for what plans with them."""

    person_id: UUID | None


class PlaceNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such place")


class NoOpeningHoursError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("There are no opening hours to remove")


async def list_opening_hours(session: AsyncSession) -> list[KnownOpening]:
    """Those that count: never hours someone else says are a person's, which you haven't confirmed."""
    known = select(OpeningHours).where(OpeningHours.claimed_by.is_(None)).order_by(OpeningHours.id)
    query = known.execution_options(populate_existing=True)
    hours = await read_hours(session, "opening_hours_id")
    return [
        KnownOpening(
            place_id=row.place_id,
            item_id=row.item_id,
            person_id=row.person_id,
            mode=Mode(row.mode) if row.mode else None,
            time_zone=row.time_zone,
            hours=hours[row.id],
        )
        for row in (await session.execute(query)).scalars()
    ]


async def save_person_opening(
    session: AsyncSession, person_id: UUID, opening: NewOpening, *, claimed_by: str | None, said_on: date
) -> None:
    """
    In place of those there are, or of the last claim. A claim is always a new row: its id names what it says.

    The caller holds the person's row alone, so two first writes at once never both add.
    """
    row = OpeningHours
    there, said = None, {"time_zone": opening.time_zone, "said_on": said_on}
    if claimed_by is not None:
        await delete_person_opening(session, person_id, claimed=True)
    else:
        changed = update(row).where(row.person_id == person_id, row.claimed_by.is_(None)).values(**said)
        there = (await session.execute(changed.returning(row.id))).scalar_one_or_none()
    if there is None:
        there, of = uuid.uuid7(), {"person_id": person_id, "claimed_by": claimed_by, **said}
        await session.execute(insert(row).values(id=there, user_id=await require_user(session), **of))
    await save_hours(session, "opening_hours_id", there, opening.hours)


async def delete_person_opening(session: AsyncSession, person_id: UUID, *, claimed: bool) -> bool:
    """Those that count, or the claim. Whether there were any."""
    claim = OpeningHours.claimed_by.is_not(None) if claimed else OpeningHours.claimed_by.is_(None)
    return await _delete(session, (OpeningHours.person_id == person_id) & claim)


async def _delete(session: AsyncSession, which: ColumnElement[bool]) -> bool:
    query = select(OpeningHours.id).where(which).with_for_update()
    if (opening_id := (await session.execute(query)).scalar_one_or_none()) is None:
        return False
    await remove_hours(session, "opening_hours_id", opening_id)
    await session.execute(delete(OpeningHours).where(OpeningHours.id == opening_id))
    return True


class Reached(BaseModel):
    """Who has them: a place, an item or a mode, one of the three."""

    place_id: UUID | None = None
    item_id: UUID | None = None
    mode: Mode | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(value is not None for value in (self.place_id, self.item_id, self.mode)) != 1:
            msg = "Opening hours are those of a place, of an item or of a mode"
            raise ValueError(msg)
        return self

    def _column(self) -> str:
        return "place_id" if self.place_id else "item_id" if self.item_id else "mode"

    def _is_it(self) -> ColumnElement[bool]:
        name = self._column()
        return getattr(OpeningHours, name) == getattr(self, name)

    async def _words_and_space(self, session: AsyncSession) -> tuple[str, UUID | None]:
        """Whose they are, and the space for Activity. Refused when it is gone, or a dropped item."""
        if self.item_id is not None:
            scope, space_id = await named(session, Scope(item_id=self.item_id))
            return f'"{scope.name}"', space_id
        # Not the place's name: it may be someone else's words
        return ("a place" if self.place_id else f'the mode "{self.mode}"'), None

    async def save_opening(self, session: AsyncSession, opening: NewOpening) -> OpeningView:
        """In place of those there are."""
        if self.place_id is not None:
            place = select(Place.id).where(Place.id == self.place_id).with_for_update(read=True, key_share=True)
            if (await session.execute(place)).scalar_one_or_none() is None:
                raise PlaceNotFoundError
        of = {"place_id": self.place_id, "item_id": self.item_id, "mode": self.mode}
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "time_zone": opening.time_zone, **of}
        # Locks the row there is, so two writes at once never both add
        statement = (
            upsert(OpeningHours)
            .values(**values)
            .on_conflict_do_update(index_elements=["user_id", self._column()], set_={"time_zone": opening.time_zone})
        )
        opening_id = (await session.execute(statement.returning(OpeningHours.id))).scalar_one()
        await save_hours(session, "opening_hours_id", opening_id, opening.hours)
        return OpeningView(**of, **opening.model_dump())

    async def delete_opening(self, session: AsyncSession) -> bool:
        """Whether there were any."""
        return await _delete(session, self._is_it())


class SetOpeningHours(Command[OpeningView], Reached):
    """Set them, in place of those there are."""

    command = "opening_hours.set"
    opening: NewOpening

    async def apply(self, session: AsyncSession) -> Done[OpeningView]:
        words, space_id = await self._words_and_space(session)
        view = await self.save_opening(session, self.opening)
        return Done(f"Set the opening hours of {words}", view, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.places.commands import SetPlace  # noqa: PLC0415 - only the example needs an item there

        item = (await execute(session, await SetPlace.example(session), actor=Actor.YOU)).value
        weekly = tuple(WeeklyRange.model_validate({"day": day, "starts": "09:00", "ends": "16:00"}) for day in range(5))
        return cls(place_id=item.place_id, opening=NewOpening(time_zone="Europe/Paris", hours=Hours(weekly=weekly)))


class RemoveOpeningHours(Command[None], Reached):
    """Reached at any time again."""

    command = "opening_hours.remove"

    async def apply(self, session: AsyncSession) -> Done[None]:
        words, space_id = await self._words_and_space(session)
        if not await self.delete_opening(session):
            raise NoOpeningHoursError
        return Done(f"Removed the opening hours of {words}", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        hours = Hours(weekly=(WeeklyRange.model_validate({"day": 0, "starts": "10:00", "ends": "12:00"}),))
        new = NewOpening(time_zone="Europe/London", hours=hours)
        await execute(session, SetOpeningHours(mode=Mode.SOCIAL, opening=new), actor=Actor.YOU)
        return cls(mode=Mode.SOCIAL)
