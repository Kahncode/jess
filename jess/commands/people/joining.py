"""
One person who was there twice (features §16c, D146): only you say so, and undoing it parts them again.

Never by their name: Jess gives a new address to someone who is there only when your contacts do
(`jess.commands.people.from_mail`).
"""

from collections.abc import Sequence
from typing import Any, Self
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.named import forget_person
from jess.commands.brain.page import Page
from jess.commands.brain.pages import BrainCommand, linking_to
from jess.commands.brain.paths import name_of
from jess.commands.brain.recorded import brain_files, in_files, write_page
from jess.commands.injection.origins import outside_people
from jess.commands.layer import CommandError, Done
from jess.commands.people.views import PersonView, example_person, get_person, page_of_person, read_person
from jess.db.contact_models import KeepInTouch
from jess.db.people_models import ContactAddress, ItemPerson, Person
from jess.db.scheduling_models import OpeningHours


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
        await self._move_addresses(session)
        await self._move(session, ItemPerson, ItemPerson.item_id)
        await self._move(session, OpeningHours, OpeningHours.claimed_by.is_(None))
        await self._move(session, KeepInTouch, None)
        if person.organisation_id is None and other.organisation_id is not None:
            with_company = update(Person).where(Person.id == person.id).values(organisation_id=other.organisation_id)
            await session.execute(with_company)
        await self._join_pages(session, summary)
        # With the hours and the rhythm this person had already
        await forget_person(session, other.id)
        return Done(summary, await read_person(session, person.id))

    async def _move_addresses(self, session: AsyncSession) -> None:
        """One both have is known when either of them was."""
        row = ContactAddress
        key = row.channel, func.lower(row.address)
        mine = select(row.id, row.claimed_by, *key).where(row.person_id == self.person_id)
        theirs = select(row.id, row.claimed_by, row.by_mail, row.said_on, *key).where(row.person_id == self.other_id)
        there = {(channel, address): (each, claimed) for each, claimed, channel, address in await session.execute(mine)}
        for each, claimed, by_mail, said_on, channel, address in (await session.execute(theirs)).all():
            if (same := there.get((channel, address))) is None:
                await session.execute(update(row).where(row.id == each).values(person_id=self.person_id))
            elif same[1] is not None and claimed is None:
                known = {"claimed_by": None, "by_mail": by_mail, "said_on": said_on}
                await session.execute(update(row).where(row.id == same[0]).values(**known))

    async def _move(self, session: AsyncSession, table: Any, key: Any) -> None:  # noqa: ANN401 - rows with a person
        """Those rows this person has none like. `key`: what makes two alike, None when each has one at most."""
        columns: Sequence[Any] = (table.id,) if key is None else (table.id, key)
        mine = {
            tuple(row[1:]) for row in await session.execute(select(*columns).where(table.person_id == self.person_id))
        }
        theirs = (await session.execute(select(*columns).where(table.person_id == self.other_id))).all()
        moved = [row[0] for row in theirs if tuple(row[1:]) not in mine]
        if moved:
            await session.execute(update(table).where(table.id.in_(moved)).values(person_id=self.person_id))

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
        files = brain_files(session)
        pages = await in_files(files.pages)
        linking = linking_to(theirs, mine, pages)
        now, gone = linking.pop(mine, Page.read(pages[mine])), linking.pop(theirs, Page.read(pages[theirs]))
        # Each list of facts, links or history counts, under a heading of its own
        said = "".join(gone.lines[gone.body :]).strip()
        joined = Page.of(f"{now.text.rstrip()}\n\n{said}\n") if said else now
        await write_page(session, theirs, pages[theirs], None, summary)
        await write_page(session, mine, pages[mine], joined, summary)
        for path, page in linking.items():
            await write_page(session, path, pages[path], page, summary)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=await example_person(session), other_id=await example_person(session))
