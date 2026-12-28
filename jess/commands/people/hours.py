"""
When a person can be reached, in their own time zone: it counts for each item that needs them (features §16c, D140).

The hours are your word, given on their page or by your yes in a chat. Hours read from outside are a claim beside them,
which nothing plans with until you confirm it.
"""

from typing import Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.recorded import today
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.people.views import PersonView, Source, example_person, get_person, read_person
from jess.commands.scheduling.hours import Hours, WeeklyRange
from jess.commands.scheduling.opening import (
    NewOpening,
    NoOpeningHoursError,
    delete_person_opening,
    save_person_opening,
)
from jess.db.scheduling_models import OpeningHours


class ClaimNotFoundError(NotFoundError):
    code = "claim_not_found"

    def __init__(self) -> None:
        super().__init__("These hours aren't waiting to be confirmed any more")


class SetPersonHours(Command[PersonView]):
    """Your word, in place of the hours there are."""

    command = "people.set_hours"
    only_yours = True
    person_id: UUID
    opening: NewOpening

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        person = await get_person(session, self.person_id, alone=True)
        await save_person_opening(session, person.id, self.opening, claimed_by=None, said_on=await today(session))
        return Done(f'Set when "{person.name}" can be reached', await read_person(session, person.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=await example_person(session), opening=example_opening())


class ClaimPersonHours(Command[PersonView]):
    """Note hours read from outside, with who says so, in place of the last ones claimed."""

    command = "people.claim_hours"
    person_id: UUID
    opening: NewOpening
    claimed_by: Source

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        person = await get_person(session, self.person_id, alone=True)
        await save_person_opening(
            session, person.id, self.opening, claimed_by=self.claimed_by, said_on=await today(session)
        )
        return Done(f'Noted when someone says "{person.name}" can be reached', await read_person(session, person.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        known = (await execute(session, await SetPersonHours.example(session), actor=Actor.YOU)).value
        return cls(person_id=known.id, opening=example_opening(), claimed_by="an email from Marta")


def example_opening() -> NewOpening:
    weekly = tuple(WeeklyRange.model_validate({"day": day, "starts": "09:00", "ends": "17:00"}) for day in range(5))
    return NewOpening(time_zone="America/New_York", hours=Hours(weekly=weekly))


class ConfirmPersonHours(Command[PersonView]):
    """
    Your word that the hours someone claims are right: they take the place of those there were.

    By the claim's id, as a newer claim is another: what you confirm is what you saw.
    """

    command = "people.confirm_hours"
    only_yours = True
    person_id: UUID
    claim_id: UUID

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        person, row = await get_person(session, self.person_id, alone=True), OpeningHours
        claim = (row.id == self.claim_id) & (row.person_id == person.id) & row.claimed_by.is_not(None)
        if (await session.execute(select(row.id).where(claim).with_for_update())).first() is None:
            raise ClaimNotFoundError
        await delete_person_opening(session, person.id, claimed=False)
        await session.execute(update(row).where(claim).values(claimed_by=None, said_on=await today(session)))
        return Done(f'Confirmed when "{person.name}" can be reached', await read_person(session, person.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        view = (await execute(session, await ClaimPersonHours.example(session), actor=Actor.JESS)).value
        assert view.claimed_hours is not None  # noqa: S101 - just claimed
        return cls(person_id=view.id, claim_id=view.claimed_hours.id)


class RemovePersonHours(Command[PersonView]):
    """They limit nothing again; with `claimed`, the hours someone claims are left out."""

    command = "people.remove_hours"
    person_id: UUID
    claimed: bool = False

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        person = await get_person(session, self.person_id, alone=True)
        if not await delete_person_opening(session, person.id, claimed=self.claimed):
            raise NoOpeningHoursError
        did = "Left out when someone says" if self.claimed else "Removed when"
        return Done(f'{did} "{person.name}" can be reached', await read_person(session, person.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=(await execute(session, await SetPersonHours.example(session), actor=Actor.YOU)).value.id)
