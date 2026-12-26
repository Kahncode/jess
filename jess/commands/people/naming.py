"""
Who a name said in words is, among the people you know.

"Marta" is Marta Silva while she is the only Marta. A name two people share, or that nobody has, is nobody's: a task
is never tied to the wrong person on a guess.
"""

from collections.abc import Iterable
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.scheduling.parts import NamedPerson
from jess.commands.wording import key_of
from jess.db.people_models import Person


class NotLinked(BaseModel):
    """A name that is nobody's: an unknown one, or that of several people."""

    name: str
    may_be: list[NamedPerson]


async def everyone(session: AsyncSession) -> list[NamedPerson]:
    query = select(Person.id, Person.name).order_by(Person.id)
    return [NamedPerson(id=person_id, name=name) for person_id, name in await session.execute(query)]


def by_name(name: str, people: Iterable[NamedPerson]) -> list[NamedPerson]:
    """Everyone it may be: those whose name has these words, one after the other."""
    said = f" {key_of(name)} "
    return [each for each in people if said.strip() and said in f" {key_of(each.name)} "]


def linked(names: Iterable[str], people: Iterable[NamedPerson]) -> tuple[list[UUID], list[NotLinked]]:
    """The people named, once each, and the names that are nobody's."""
    known, found, left = list(people), [], []
    for name in names:
        may_be = by_name(name, known)
        if len(may_be) == 1:
            found.append(may_be[0].id)
        else:
            left.append(NotLinked(name=name, may_be=may_be))
    return list(dict.fromkeys(found)), left
