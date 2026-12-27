"""
A person, with or without a page (features §16c, D146).

Until there is something to say about them, a person is a name, addresses and a history. `StartPage` makes the page of
one person; a page made by its name is that of the only one so named (`jess.commands.brain.named`). One who has a page
is renamed and deleted with it, by the brain's commands.
"""

import re
import uuid
from typing import Self
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.identity import with_id
from jess.commands.brain.named import forget_person
from jess.commands.brain.page import Page
from jess.commands.brain.pages import BrainCommand, PageTitle, page_view
from jess.commands.brain.paths import NAME_MAX_LENGTH, SUFFIX, PageKind, is_name, new_path, page_path, same_name
from jess.commands.brain.read import PageView
from jess.commands.brain.recorded import brain_files, in_files, write_page
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.people.views import PersonView, get_person, read_person
from jess.db.brain_models import BrainPage
from jess.db.people_models import ContactAddress, Person
from jess.db.user import require_user

_NOT_IN_NAMES = re.compile(r'[\\/:*?"<>|\[\]#^\x00-\x1f\x7f-\x9f]+')


class HasPageError(CommandError):
    """Renamed or deleted without their page, the two would part."""

    code = "has_page"

    def __init__(self) -> None:
        super().__init__("They have a page now: it changes with them")


def name_from(said: str, address: str) -> str:
    """A name someone wrote, as a person's: without what a page's name can't hold. The address when nothing is left."""
    for each in (said, address):
        name = " ".join(_NOT_IN_NAMES.sub(" ", each).split())[:NAME_MAX_LENGTH].strip(" .'")
        if is_name(name):
            return name
    return "Someone"


async def insert_person(session: AsyncSession, name: str, *, untrusted: bool = False) -> UUID:
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "name": name, "name_untrusted": untrusted}
    await session.execute(insert(Person).values(**values))
    return values["id"]


async def _without_page(session: AsyncSession, person_id: UUID) -> Person:
    person = await get_person(session, person_id, alone=True)
    if person.page_id is not None:
        raise HasPageError
    return person


class AddPerson(Command[PersonView]):
    """Someone you know, by name alone. Two people may have the same one."""

    command = "people.add"
    name: PageTitle

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        # What their page will be named
        new_path(PageKind.PERSON, self.name)
        return Done(f'Added "{self.name}"', await read_person(session, await insert_person(session, self.name)))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(name=f"Example {uuid.uuid7()}")


async def example_without_page(session: AsyncSession) -> UUID:
    return (await execute(session, await AddPerson.example(session), actor=Actor.YOU)).value.id


class RenamePerson(Command[PersonView]):
    """Someone who has no page."""

    command = "people.rename"
    person_id: UUID
    name: PageTitle

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        person = await _without_page(session, self.person_id)
        new_path(PageKind.PERSON, self.name)
        was, named = person.name, {"name": self.name, "name_untrusted": False}
        await session.execute(update(Person).where(Person.id == person.id).values(**named))
        return Done(f'Renamed "{was}" to "{self.name}"', await read_person(session, person.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=await example_without_page(session), name="Another name")


class DeletePerson(Command[None]):
    """Someone who has no page, with their addresses, hours and rhythm. Their tasks stay, without them."""

    command = "people.delete"
    person_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        person = await _without_page(session, self.person_id)
        await forget_person(session, person.id)
        return Done(f'Deleted "{person.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=await example_without_page(session))


class StartPage(BrainCommand[PageView]):
    """The page of one person, empty, or the one they have. Beside a page of the same name, it is in a folder of its own."""

    command = "people.start_page"
    person_id: UUID

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        person = await get_person(session, self.person_id, alone=True)
        summary = f'Added the page "{person.name}"'
        if person.page_id is not None:
            query = select(BrainPage.path).where(BrainPage.id == person.page_id)
            return Done(summary, await page_view(session, (await session.execute(query)).scalar_one()))
        files = brain_files(session)
        taken = {same_name(path) for path in await in_files(files.pages)}
        paths = await _paths(session, person)
        path = next(each for each in paths if same_name(each) not in taken)
        page = with_id(Page.of(f"---\ntype: {PageKind.PERSON}\n---\n"), uuid.uuid7())
        await write_page(session, path, None, page, summary, person_id=person.id)
        return Done(summary, await page_view(session, path))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=await example_without_page(session))


async def _paths(session: AsyncSession, person: Person) -> list[str]:
    """Where their page may go, the simplest first: their name, then under what tells them apart."""
    query = select(ContactAddress.address).where(
        ContactAddress.person_id == person.id, ContactAddress.channel == "email", ContactAddress.claimed_by.is_(None)
    )
    domains = [each.rpartition("@")[2].lower() for each in (await session.execute(query)).scalars()]
    folders = [each for each in (*sorted(domains), str(person.id)) if is_name(each)]
    first = new_path(PageKind.PERSON, person.name)
    return [first, *(page_path(f"people/{folder}/{person.name}{SUFFIX}") for folder in folders)]
