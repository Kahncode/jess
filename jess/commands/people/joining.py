"""
One person who was there twice (features §16c, D146): only you say so, and undoing it parts them again.

Never by their name: Jess gives a new address to someone who is there only when your contacts do
(`jess.commands.people.from_mail`).
"""

from typing import Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.merging import merge_pages
from jess.commands.brain.named import forget_person
from jess.commands.brain.pages import BrainCommand
from jess.commands.brain.paths import name_of
from jess.commands.brain.recorded import brain_files, in_files
from jess.commands.injection.origins import outside_people
from jess.commands.layer import CommandError, Done
from jess.commands.people.moving import join_people
from jess.commands.people.views import PersonView, example_person, get_person, page_of_person, read_person
from jess.db.people_models import Person


class SamePersonError(CommandError):
    code = "same_person"

    def __init__(self) -> None:
        super().__init__("This is the same person already")


class JoinPeople(BrainCommand[PersonView]):
    """
    `other_id` is this person too: their addresses, history, tasks, and page become this person's.

    Where both have hours, a company or a rhythm, this person's stay. What both pages say is kept, on one.
    """

    command = "people.join"
    only_yours = True
    person_id: UUID
    other_id: UUID

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        if self.person_id == self.other_id:
            raise SamePersonError
        # In one order, so two joins at once never wait for each other
        held = {each: await get_person(session, each, alone=True) for each in sorted((self.person_id, self.other_id))}
        person, other = held[self.person_id], held[self.other_id]
        summary = f'"{other.name}" and "{person.name}" are the same person'
        await join_people(session, person, other)
        await self._join_pages(session, summary)
        # With the hours and the rhythm this person had already
        await forget_person(session, other.id)
        return Done(summary, await read_person(session, person.id))

    async def _join_pages(self, session: AsyncSession, summary: str) -> None:
        mine, theirs = [await page_of_person(session, each) for each in (self.person_id, self.other_id)]
        if theirs is None:
            return
        if mine is None:
            page_id = (await session.execute(select(Person.page_id).where(Person.id == self.other_id))).scalar_one()
            await session.execute(update(Person).where(Person.id == self.other_id).values(page_id=None))
            # Whoever gave the name, joining doesn't make it yours
            outside = self.other_id in await outside_people(session)
            taken = {"page_id": page_id, "name": name_of(theirs), "name_untrusted": outside}
            await session.execute(update(Person).where(Person.id == self.person_id).values(**taken))
            return
        # Its row goes with it, so it is nobody's page first
        await session.execute(update(Person).where(Person.id == self.other_id).values(page_id=None))
        await merge_pages(session, await in_files(brain_files(session).pages), theirs, mine, summary)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=await example_person(session), other_id=await example_person(session))
