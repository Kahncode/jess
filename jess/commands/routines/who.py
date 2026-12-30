"""Who an event must be from, or with, to start a routine: a name, a company, an address or its domain, or a project's people."""

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.people.views import Channel
from jess.db.item_models import Item
from jess.db.people_models import ContactAddress, ItemPerson, Organisation, Person


@dataclass(frozen=True)
class Wanted:
    """`who` in lower case. None of both: anyone."""

    who: str | None
    # The addresses of the people `who` names
    theirs: frozenset[str]
    # Those of the project's people. None: any project
    of_project: frozenset[str] | None

    def takes(self, addresses: Iterable[str], names: Iterable[str]) -> bool:
        """`names`: what else says who it is, a sender's name or a meeting's title."""
        there = {each.lower() for each in addresses if each}
        if self.of_project is not None and not there & self.of_project:
            return False
        if self.who is None or there & self.theirs:
            return True
        return any(_at(each, self.who) for each in there) or any(_says(each, self.who) for each in names)


def _at(address: str, who: str) -> bool:
    """The address itself, or one at the domain."""
    return address == who or ("." in who and address.endswith(("@" + who.removeprefix("@"), "." + who)))


def _says(name: str, who: str) -> bool:
    """Its words, whole: "Ann" isn't in "Joanna"."""
    words = f" {' '.join(_words(name))} "
    return bool(said := " ".join(_words(who))) and f" {said} " in words


def _words(text: str) -> list[str]:
    return "".join(each if each.isalnum() else " " for each in text.lower()).split()


async def wanted(session: AsyncSession, who: str | None, project_id: UUID | None) -> Wanted:
    theirs = frozenset[str]() if who is None else await _named(session, who)
    of_project = None if project_id is None else await _of_project(session, project_id)
    return Wanted(who.lower() if who else None, theirs, of_project)


async def _named(session: AsyncSession, who: str) -> frozenset[str]:
    companies = [each for each in (await session.execute(select(Organisation))).scalars() if _says(each.name, who)]
    ids = {each.id for each in companies}
    people = (await session.execute(select(Person))).scalars()
    named = {each.id for each in people if _says(each.name, who) or each.organisation_id in ids}
    return await _addresses(session, named, ids)


async def _of_project(session: AsyncSession, project_id: UUID) -> frozenset[str]:
    """Those the project, or something in it, is with."""
    query = (
        select(ItemPerson.person_id)
        .join(Item, Item.id == ItemPerson.item_id)
        .where(or_(Item.id == project_id, Item.parent_id == project_id))
    )
    return await _addresses(session, set((await session.execute(query)).scalars()), set())


async def _addresses(session: AsyncSession, people: set[UUID], companies: set[UUID]) -> frozenset[str]:
    query = select(ContactAddress.address).where(
        ContactAddress.channel == Channel.EMAIL,
        or_(ContactAddress.person_id.in_(people), ContactAddress.organisation_id.in_(companies)),
    )
    return frozenset(each.lower() for each in (await session.execute(query)).scalars())
