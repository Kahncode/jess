"""What you decide of a skill (features §17): the one space it is for, that only you change it, and to have it back."""

from typing import Self
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, Done, execute
from jess.commands.skills.recorded import NoSuchSkillError, content_of, read_rows, save, write
from jess.commands.skills.writing import EditWaitsError, SkillCommand, WriteSkill
from jess.commands.spaces import SpaceNotFoundError
from jess.db.models import Space
from jess.db.skill_models import SkillRow
from jess.skills.written import Content, read_skill, split, written_as


async def skill_row(session: AsyncSession, name: str) -> SkillRow:
    """One in use. `NoSuchSkillError` otherwise."""
    row = (await read_rows(session)).get(name)
    if row is None or row.text is None:
        raise NoSuchSkillError(name)
    return row


class LockSkill(SkillCommand[None]):
    """Locked, only you change it: neither Jess nor a release does. Only you do."""

    command = "skills.lock"
    only_yours = True
    name: str
    locked: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await skill_row(session, self.name)
        await save(session, self.name, {"locked": self.locked})
        return Done(f"{'Locked' if self.locked else 'Unlocked'} the skill {self.name}", None, row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await WriteSkill.example(session), actor=Actor.JESS)
        return cls(name="minutes", locked=True)


class LimitSkill(SkillCommand[None]):
    """
    For one space alone from now on, or for every one: its text says which. Only you do.

    `EditWaitsError` while a change of yours isn't in use: the folder holds it, and this would write over it.
    """

    command = "skills.limit"
    only_yours = True
    name: str
    space_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await skill_row(session, self.name)
        space = None if self.space_id is None else await session.get(Space, self.space_id)
        if self.space_id is not None and space is None:
            raise SpaceNotFoundError
        now = content_of(row)
        header = read_skill(self.name, now).model_copy(update={"space": None if space is None else space.name})
        summary = f"The skill {self.name} is for {'every space' if space is None else space.name} from now on"
        if row.space_id != self.space_id:
            if row.problem is not None:
                raise EditWaitsError(self.name, row.problem)
            text = written_as(header, split(now.text or "")[1])
            await write(session, self.name, Content(text, now.example), summary)
        return Done(summary, None, self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.spaces import CreateSpace  # noqa: PLC0415 - for the example alone

        space = await execute(session, CreateSpace(name="Garden"), actor=Actor.YOU)
        await execute(session, await WriteSkill.example(session), actor=Actor.JESS)
        return cls(name="minutes", space_id=space.value.id)


class BringBackSkill(SkillCommand[None]):
    """Out of those parked, as if it was used now. Only you do."""

    command = "skills.bring_back"
    only_yours = True
    name: str

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await skill_row(session, self.name)
        await save(session, self.name, {"brought_back_at": await database_now(session)})
        return Done(f"Brought back the skill {self.name}", None, row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await WriteSkill.example(session), actor=Actor.JESS)
        return cls(name="minutes")
