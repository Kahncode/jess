"""
What is kept of a person or a company, when another turns out to be the same one: it moves to the one that stays.

Where both have hours, a company or a rhythm, those of the one that stays do too.
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from jess.db.contact_models import KeepInTouch
from jess.db.people_models import ContactAddress, ItemPerson, Person
from jess.db.scheduling_models import OpeningHours
from jess.db.source_models import SourceSegment

type Whose = InstrumentedAttribute[UUID | None]


async def join_people(session: AsyncSession, person: Person, other: Person) -> None:
    await _move_addresses(session, ContactAddress.person_id, person.id, other.id)
    await _move(session, ItemPerson, ItemPerson.item_id, person.id, other.id)
    await _move(session, OpeningHours, OpeningHours.claimed_by.is_(None), person.id, other.id)
    await _move(session, KeepInTouch, None, person.id, other.id)
    theirs = update(SourceSegment).where(SourceSegment.person_id == other.id)
    await session.execute(theirs.values(person_id=person.id))
    if person.organisation_id is None and other.organisation_id is not None:
        with_company = update(Person).where(Person.id == person.id).values(organisation_id=other.organisation_id)
        await session.execute(with_company)


async def join_companies(session: AsyncSession, company_id: UUID, other_id: UUID) -> None:
    await _move_addresses(session, ContactAddress.organisation_id, company_id, other_id)
    theirs = update(Person).where(Person.organisation_id == other_id)
    await session.execute(theirs.values(organisation_id=company_id))


async def _move_addresses(session: AsyncSession, whose: Whose, to: UUID, other: UUID) -> None:
    """One both have is known when either of them was."""
    row = ContactAddress
    key = row.channel, func.lower(row.address)
    mine = select(row.id, row.claimed_by, *key).where(whose == to)
    theirs = select(row.id, row.claimed_by, row.by_mail, row.said_on, *key).where(whose == other)
    there = {(channel, address): (each, claimed) for each, claimed, channel, address in await session.execute(mine)}
    for each, claimed, by_mail, said_on, channel, address in (await session.execute(theirs)).all():
        if (same := there.get((channel, address))) is None:
            await session.execute(update(row).where(row.id == each).values({whose: to}))
        elif same[1] is not None and claimed is None:
            known = {"claimed_by": None, "by_mail": by_mail, "said_on": said_on}
            await session.execute(update(row).where(row.id == same[0]).values(**known))


async def _move(session: AsyncSession, table: Any, key: Any, to: UUID, other: UUID) -> None:  # noqa: ANN401 - rows with a person
    """Those rows this person has none like. `key`: what makes two alike, None when each has one at most."""
    columns: Sequence[Any] = (table.id,) if key is None else (table.id, key)
    mine = {tuple(row[1:]) for row in await session.execute(select(*columns).where(table.person_id == to))}
    theirs = (await session.execute(select(*columns).where(table.person_id == other))).all()
    moved = [row[0] for row in theirs if tuple(row[1:]) not in mine]
    if moved:
        await session.execute(update(table).where(table.id.in_(moved)).values(person_id=to))
