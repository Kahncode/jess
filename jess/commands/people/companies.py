"""The company a person is with."""

from typing import Self
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.commands.people.views import PersonView, example_person, get_company, get_person, read_person
from jess.db.people_models import Person


class SetCompany(Command[PersonView]):
    """None: with no company you gave."""

    command = "people.set_company"
    person_id: UUID
    company_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        person = await get_person(session, self.person_id)
        company = None if self.company_id is None else await get_company(session, self.company_id)
        changed = update(Person).where(Person.id == person.id)
        await session.execute(changed.values(organisation_id=self.company_id))
        said = f'"{person.name}" is with "{company.name}"' if company else f'"{person.name}" is with no company'
        return Done(said, await read_person(session, person.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=await example_person(session), company_id=await example_person(session, company=True))
