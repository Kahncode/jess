"""
Opening hours: when the other side can be reached (features §7), such as a bank, or whoever your calls are with.

They belong to a place, so every item there has them, or to a mode of work, and stay in their own time zone (tech
§3.10). They are facts, not rules: they have no strength.
"""

import uuid
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.scheduling.hours import Hours, WeeklyRange, read_hours, remove_hours, save_hours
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
    # One of the two
    place_id: UUID | None
    mode: Mode | None
    time_zone: str
    hours: Hours


class PlaceNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such place")


class NoOpeningHoursError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("There are no opening hours to remove")


async def list_opening_hours(session: AsyncSession) -> list[OpeningView]:
    query = select(OpeningHours).order_by(OpeningHours.id).execution_options(populate_existing=True)
    hours = await read_hours(session, "opening_hours_id")
    return [
        OpeningView(
            place_id=row.place_id,
            mode=Mode(row.mode) if row.mode else None,
            time_zone=row.time_zone,
            hours=hours[row.id],
        )
        for row in (await session.execute(query)).scalars()
    ]


class _Of(BaseModel):
    """Of a place or of a mode, never both."""

    place_id: UUID | None = None
    mode: Mode | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.place_id is None) == (self.mode is None):
            msg = "Opening hours are those of a place or of a mode"
            raise ValueError(msg)
        return self

    def _is_it(self) -> ColumnElement[bool]:
        return OpeningHours.place_id == self.place_id if self.place_id else OpeningHours.mode == self.mode

    def _words(self) -> str:
        # Not the place's name: it may be someone else's words
        return "a place" if self.place_id else f'the mode "{self.mode}"'


class SetOpeningHours(Command[OpeningView], _Of):
    """Set them, in place of those there are."""

    command = "opening_hours.set"
    opening: NewOpening

    async def apply(self, session: AsyncSession) -> Done[OpeningView]:
        if self.place_id is not None:
            place = select(Place.id).where(Place.id == self.place_id).with_for_update(read=True, key_share=True)
            if (await session.execute(place)).scalar_one_or_none() is None:
                raise PlaceNotFoundError
        of = {"place_id": self.place_id, "mode": self.mode, "user_id": await require_user(session)}
        statement = upsert(OpeningHours).values(id=uuid.uuid7(), time_zone=self.opening.time_zone, **of)
        # Locks the row there is, so two writes at once never both add
        statement = statement.on_conflict_do_update(
            index_elements=["user_id", "place_id" if self.place_id else "mode"],
            set_={"time_zone": self.opening.time_zone},
        )
        opening_id = (await session.execute(statement.returning(OpeningHours.id))).scalar_one()
        await save_hours(session, "opening_hours_id", opening_id, self.opening.hours)
        view = OpeningView(place_id=self.place_id, mode=self.mode, **self.opening.model_dump())
        return Done(f"Set the opening hours of {self._words()}", view)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.places.commands import SetPlace  # noqa: PLC0415 - only the example needs an item there

        item = (await execute(session, await SetPlace.example(session), actor=Actor.YOU)).value
        weekly = tuple(WeeklyRange.model_validate({"day": day, "starts": "09:00", "ends": "16:00"}) for day in range(5))
        return cls(place_id=item.place_id, opening=NewOpening(time_zone="Europe/Paris", hours=Hours(weekly=weekly)))


class RemoveOpeningHours(Command[None], _Of):
    """Reached at any time again."""

    command = "opening_hours.remove"

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(OpeningHours.id).where(self._is_it()).with_for_update()
        if (opening_id := (await session.execute(query)).scalar_one_or_none()) is None:
            raise NoOpeningHoursError
        await remove_hours(session, "opening_hours_id", opening_id)
        await session.execute(delete(OpeningHours).where(OpeningHours.id == opening_id))
        return Done(f"Removed the opening hours of {self._words()}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        hours = Hours(weekly=(WeeklyRange.model_validate({"day": 0, "starts": "10:00", "ends": "12:00"}),))
        new = NewOpening(time_zone="Europe/London", hours=hours)
        await execute(session, SetOpeningHours(mode=Mode.SOCIAL, opening=new), actor=Actor.YOU)
        return cls(mode=Mode.SOCIAL)
