"""Where new files go (features §15, D221): the project's own choice, else its space's, else Jess."""

import uuid
from typing import Self
from uuid import UUID

from pydantic import model_validator
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.project_files.places import JESS, PlaceName
from jess.commands.spaces import CreateSpace, SpaceNotFoundError
from jess.db.models import Item, Space
from jess.db.project_file_models import FilePlace
from jess.db.user import require_user


async def place_for(session: AsyncSession, project: Item) -> str:
    chosen = await chosen_place(session, project_id=project.id)
    return chosen or await chosen_place(session, space_id=project.space_id) or JESS


async def chosen_place(
    session: AsyncSession, *, space_id: UUID | None = None, project_id: UUID | None = None
) -> str | None:
    query = select(FilePlace.place).where(FilePlace.space_id == space_id, FilePlace.project_id == project_id)
    return (await session.execute(query)).scalar_one_or_none()


async def choose(
    session: AsyncSession, place: str | None, *, space_id: UUID | None = None, project_id: UUID | None = None
) -> None:
    if place is None:
        gone = delete(FilePlace).where(FilePlace.space_id == space_id, FilePlace.project_id == project_id)
        await session.execute(gone)
        return
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "place": place}
    statement = insert(FilePlace).values(**values, space_id=space_id, project_id=project_id)
    key = FilePlace.project_id if space_id is None else FilePlace.space_id
    await session.execute(statement.on_conflict_do_update(index_elements=[key], set_={"place": place}))


class ChoosePlace(Command[None]):
    """Where a project, or a space, keeps its new files. What there is stays where it is, until it is moved."""

    command = "project_files.choose"
    space_id: UUID | None = None
    project_id: UUID | None = None
    # None: the project follows its space, and a space keeps them in Jess
    place: PlaceName | None

    @model_validator(mode="after")
    def _of_one(self) -> Self:
        if (self.space_id is None) == (self.project_id is None):
            msg = "Give a space or a project"
            raise ValueError(msg)
        return self

    async def apply(self, session: AsyncSession) -> Done[None]:
        if self.space_id is not None:
            if (space := await session.get(Space, self.space_id)) is None:
                raise SpaceNotFoundError
            name, space_id = space.name, space.id
        else:
            project = await session.get(Item, self.project_id)
            if project is None or project.preset != Preset.PROJECT:
                raise NotFoundError("No such project")  # noqa: EM101, TRY003
            name, space_id = project.title, project.space_id
        await choose(session, self.place, space_id=self.space_id, project_id=self.project_id)
        return Done(f'Chose where the files of "{name}" are kept', None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        space = await execute(session, CreateSpace(name="Example"), actor=Actor.YOU)
        return cls(space_id=space.value.id, place=JESS)
