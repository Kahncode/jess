"""Who an item is with, one or several people, and whether it needs to reach them (features §3, D140)."""

import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import ItemDroppedError, Status, get_item, quoted
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.people.views import example_person, get_person, with_people
from jess.commands.scheduling.parts import NamedPerson
from jess.db.models import Item, ItemPerson
from jess.db.user import require_user

_MOST = 50


def _once(ids: tuple[UUID, ...]) -> tuple[UUID, ...]:
    return tuple(dict.fromkeys(ids))


PersonIds = Annotated[tuple[UUID, ...], Field(max_length=_MOST), AfterValidator(_once)]


class ItemPeople(BaseModel):
    people: list[NamedPerson]
    # It is planned only when all of them can be reached
    reach_people: bool


async def people_of(session: AsyncSession, item_id: UUID) -> list[NamedPerson]:
    return [NamedPerson(id=each, name=name) for _, each, name in await session.execute(with_people([item_id]))]


class SetItemPeople(Command[ItemPeople]):
    """These people, in place of those it was with. `reach_people` left out stays as it is."""

    command = "items.set_people"
    item_id: UUID
    person_ids: PersonIds
    reach_people: bool | None = None

    async def apply(self, session: AsyncSession) -> Done[ItemPeople]:
        # Locked, so two writes at once never both add someone
        item = await get_item(session, self.item_id, lock=True)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item)
        for each in self.person_ids:
            await get_person(session, each)
        row = ItemPerson
        there = set((await session.execute(select(row.person_id).where(row.item_id == item.id))).scalars())
        if gone := there - set(self.person_ids):
            await session.execute(delete(row).where(row.item_id == item.id, row.person_id.in_(gone)))
        if added := [each for each in self.person_ids if each not in there]:
            shared = {"user_id": await require_user(session), "item_id": item.id}
            await session.execute(insert(row), [{"id": uuid.uuid7(), "person_id": each, **shared} for each in added])
        reach = item.reach_people if self.reach_people is None else self.reach_people
        if reach != item.reach_people:
            await session.execute(update(Item).where(Item.id == item.id).values(reach_people=reach))
        from jess.commands.planning.arriving import look_again  # noqa: PLC0415 - planning uses the items' commands

        await look_again(session, item.id)
        people = await people_of(session, item.id)
        said = f"Changed who {quoted(item.title)} is with"
        return Done(said, ItemPeople(people=people, reach_people=reach), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Plan the visit")
        before, after = await example_person(session), await example_person(session)
        await execute(session, cls(item_id=item.id, person_ids=(before,)), actor=Actor.YOU)
        return cls(item_id=item.id, person_ids=(after,), reach_people=True)
