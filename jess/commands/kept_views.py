"""The views you keep (features §19b): a name on a kind of view and its filter, in the order you put them."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Self
from uuid import UUID

from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.filters import ViewFilter
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.db.kept_view_models import KeptView
from jess.db.user import require_user

ViewName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Asked = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_FILTER = tuple(ViewFilter.model_fields)


class ViewKind(StrEnum):
    LIST = "list"
    WEEK = "week"


class KeptViewOut(BaseModel):
    id: UUID
    name: str
    kind: ViewKind
    filter: ViewFilter
    # What you asked Jess for, in your words. None: you kept it by hand
    asked: str | None
    created_at: datetime


class ViewNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such view")


class ViewNameTakenError(CommandError):
    code = "view_name_taken"

    def __init__(self, name: str) -> None:
        super().__init__(f'There is a view named "{name}" already')


def _view(row: KeptView) -> KeptViewOut:
    where = ViewFilter.model_validate({name: getattr(row, name) for name in _FILTER})
    return KeptViewOut(
        id=row.id, name=row.name, kind=ViewKind(row.kind), filter=where, asked=row.asked, created_at=row.created_at
    )


async def list_views(session: AsyncSession) -> list[KeptViewOut]:
    """Every view you keep, in your order."""
    return [_view(row) for row in await _rows(session)]


async def _rows(session: AsyncSession) -> list[KeptView]:
    query = select(KeptView).order_by(KeptView.position, KeptView.id).execution_options(populate_existing=True)
    return list((await session.execute(query)).scalars())


async def _get(session: AsyncSession, view_id: UUID) -> KeptView:
    query = select(KeptView).where(KeptView.id == view_id).with_for_update().execution_options(populate_existing=True)
    if (row := (await session.execute(query)).scalar_one_or_none()) is None:
        raise ViewNotFoundError
    return row


async def _write(session: AsyncSession, statement: Any, name: str | None) -> KeptView:  # noqa: ANN401 - an insert or an update
    try:
        return (await session.execute(statement.returning(KeptView))).scalar_one()
    except IntegrityError as error:
        if name is not None and isinstance(error.orig, UniqueViolation):
            raise ViewNameTakenError(name) from error
        raise


class KeepView(Command[KeptViewOut]):
    """Keep a view, after the others."""

    command = "views.keep"
    name: ViewName
    kind: ViewKind
    filter: ViewFilter
    asked: Asked | None = None

    async def apply(self, session: AsyncSession) -> Done[KeptViewOut]:
        after = select(func.coalesce(func.max(KeptView.position), -1) + 1).scalar_subquery()
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "position": after}
        values |= {"name": self.name, "kind": self.kind, "asked": self.asked, **self.filter.model_dump()}
        view = _view(await _write(session, insert(KeptView).values(**values), self.name))
        return Done(f'Kept the view "{self.name}"', view)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(name=f"Waiting {uuid.uuid4().hex[:8]}", kind=ViewKind.LIST, filter=ViewFilter.model_validate({}))


async def _example(session: AsyncSession) -> UUID:
    return (await execute(session, await KeepView.example(session), actor=Actor.YOU)).value.id


class ChangeView(Command[KeptViewOut]):
    """Rename a view, or give it another filter."""

    command = "views.change"
    view_id: UUID
    name: ViewName | None = None
    filter: ViewFilter | None = None

    async def apply(self, session: AsyncSession) -> Done[KeptViewOut]:
        old = (await _get(session, self.view_id)).name
        values: dict[str, Any] = {} if self.filter is None else self.filter.model_dump()
        if self.name is not None:
            values["name"] = self.name
        if not values:
            return Done(f'Changed the view "{old}"', _view(await _get(session, self.view_id)))
        row = await _write(session, update(KeptView).where(KeptView.id == self.view_id).values(**values), self.name)
        said = f'Renamed the view "{old}" to "{row.name}"' if row.name != old else f'Changed the view "{old}"'
        return Done(said, _view(row))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(view_id=await _example(session), name="Home", filter=ViewFilter.model_validate({"status": "done"}))


class MoveView(Command[None]):
    """Put a view at another place among the others: 0 is the first."""

    command = "views.move"
    view_id: UUID
    to: Annotated[int, Field(ge=0)]

    async def apply(self, session: AsyncSession) -> Done[None]:
        moved = await _get(session, self.view_id)
        order = [row for row in await _rows(session) if row.id != moved.id]
        order.insert(self.to, moved)
        for position, row in enumerate(order):
            if row.position != position:
                await session.execute(update(KeptView).where(KeptView.id == row.id).values(position=position))
        return Done(f'Moved the view "{moved.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await _example(session)
        return cls(view_id=await _example(session), to=0)


class DeleteView(Command[None]):
    """Delete a view. What it shows stays as it is."""

    command = "views.delete"
    view_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await _get(session, self.view_id)
        await session.execute(delete(KeptView).where(KeptView.id == self.view_id))
        return Done(f'Deleted the view "{row.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(view_id=await _example(session))
