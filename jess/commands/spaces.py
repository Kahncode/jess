"""Spaces (features §4): create, rename, and remove one only once it is empty."""

import uuid
from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from psycopg.errors import ForeignKeyViolation, UniqueViolation
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.db.models import Space
from jess.db.user import require_user

SpaceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
_UNIQUE_NAME = "uq_spaces_user_id_lower_name"


class SpaceView(BaseModel):
    id: UUID
    name: str
    created_at: datetime


class SpaceNameTakenError(CommandError):
    code = "space_name_taken"

    def __init__(self, name: str) -> None:
        super().__init__(f'There is a space named "{name}" already')


class SpaceNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such space")


class SpaceNotEmptyError(CommandError):
    code = "space_not_empty"

    def __init__(self, name: str) -> None:
        super().__init__(f'The space "{name}" still holds something: move it to another space first')


def _name_taken(error: IntegrityError) -> bool:
    return isinstance(error.orig, UniqueViolation) and error.orig.diag.constraint_name == _UNIQUE_NAME


async def list_spaces(session: AsyncSession) -> list[SpaceView]:
    rows = await session.execute(select(Space).order_by(Space.created_at, Space.id))
    return [SpaceView.model_validate(space, from_attributes=True) for space in rows.scalars()]


class CreateSpace(Command[SpaceView]):
    command = "spaces.create"
    name: SpaceName

    async def apply(self, session: AsyncSession) -> Done[SpaceView]:
        statement = insert(Space).values(id=uuid.uuid7(), user_id=await require_user(session), name=self.name)
        try:
            space = (await session.execute(statement.returning(Space))).scalar_one()
        except IntegrityError as error:
            if _name_taken(error):
                raise SpaceNameTakenError(self.name) from error
            raise
        view = SpaceView.model_validate(space, from_attributes=True)
        return Done(f'Added the space "{self.name}"', view, space_id=view.id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(name="Example")


class RenameSpace(Command[SpaceView]):
    command = "spaces.rename"
    space_id: UUID
    name: SpaceName

    async def apply(self, session: AsyncSession) -> Done[SpaceView]:
        old = (await session.execute(select(Space.name).where(Space.id == self.space_id))).scalar_one_or_none()
        if old is None:
            raise SpaceNotFoundError
        statement = update(Space).where(Space.id == self.space_id).values(name=self.name).returning(Space)
        try:
            space = (await session.execute(statement)).scalar_one()
        except IntegrityError as error:
            if _name_taken(error):
                raise SpaceNameTakenError(self.name) from error
            raise
        view = SpaceView.model_validate(space, from_attributes=True)
        return Done(f'Renamed the space "{old}" to "{self.name}"', view, space_id=view.id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        created = await execute(session, CreateSpace(name="Before"), actor=Actor.YOU)
        return cls(space_id=created.value.id, name="After")


class RemoveSpace(Command[None]):
    """Remove a space, refused while anything is in it: every table that holds a space's rows refers to it."""

    command = "spaces.remove"
    space_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        name = (await session.execute(select(Space.name).where(Space.id == self.space_id))).scalar_one_or_none()
        if name is None:
            raise SpaceNotFoundError
        try:
            await session.execute(delete(Space).where(Space.id == self.space_id))
            await session.flush()
        except IntegrityError as error:
            if isinstance(error.orig, ForeignKeyViolation):
                raise SpaceNotEmptyError(name) from error
            raise
        return Done(f'Removed the space "{name}"', None, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        created = await execute(session, CreateSpace(name="Doomed"), actor=Actor.YOU)
        return cls(space_id=created.value.id)
