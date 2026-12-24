"""The commands of an account's setup, before its first sign-in: what you chose, and the app it goes through."""

from http import HTTPStatus
from typing import Annotated, Self
from uuid import UUID

from psycopg.errors import ForeignKeyViolation
from pydantic import StringConstraints
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.commands import AddConnection
from jess.commands.connections.views import AccountKind, read_row
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.secrets.accounts import account_label
from jess.commands.spaces import SpaceNotFoundError
from jess.db.connection_models import Connection


class SignedInAlreadyError(CommandError):
    code = "signed_in_already"
    status = HTTPStatus.CONFLICT

    def __init__(self) -> None:
        super().__init__("This account signed in already, so what it is stays")


class SaveApp(Command[None]):
    """A sign-in starts with this app: its id, so links open the right project and your admin can be told of it."""

    command = "connections.save_app"
    connection_id: UUID
    client_id: Annotated[str, StringConstraints(min_length=1, max_length=255)]

    async def apply(self, session: AsyncSession) -> Done[None]:
        connection = await read_row(session, self.connection_id, lock=True)
        if connection.client_id != self.client_id:
            changed = update(Connection).where(Connection.id == connection.id)
            await session.execute(changed.values(client_id=self.client_id))
        return Done(f"Started a sign-in to {connection.name}", None, space_id=connection.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await execute(session, await AddConnection.example(session), actor=Actor.YOU)
        return cls(connection_id=added.value, client_id="123456789012-abc123.apps.googleusercontent.com")


class ChangeAccount(Command[None]):
    """Another space or kind for an account that never signed in. Its app, made for the old kind, no longer counts."""

    command = "connections.change_account"
    connection_id: UUID
    kind: AccountKind
    space_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        connection = await read_row(session, self.connection_id, lock=True)
        if connection.account_id is not None:
            raise SignedInAlreadyError
        name = account_label(connection.provider, self.kind)
        values = {"kind": self.kind, "space_id": self.space_id, "name": name}
        if connection.kind != self.kind:
            values["client_id"] = None
        try:
            await session.execute(update(Connection).where(Connection.id == connection.id).values(**values))
        except IntegrityError as error:
            if isinstance(error.orig, ForeignKeyViolation):
                raise SpaceNotFoundError from error
            raise
        return Done(f"Changed {name}, to sign in to", None, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await AddConnection.example(session)
        connection = await execute(session, added, actor=Actor.YOU)
        return cls(connection_id=connection.value, kind=AccountKind.WORK, space_id=added.space_id)
