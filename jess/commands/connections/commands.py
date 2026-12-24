"""The commands that write a connection and its calendars (tech §5.1). None deletes a thing when a sign-in ends."""

import uuid
from typing import Any, Self
from uuid import UUID

from psycopg.errors import ForeignKeyViolation, UniqueViolation
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import AccountKind, Health, read_row
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.spaces import CreateSpace, SpaceNotFoundError
from jess.db.connection_models import CalendarRow, Connection
from jess.db.user import require_user
from jess.providers.calendars import AccountCalendars, Calendar, Role
from jess.providers.problems import LASTING, Problem
from shared.sign_in_contract import AccountId, Permission, Provider

_NAME_LENGTH = 320
_WHY = {
    Problem.NOT_SIGNED_IN: "isn't signed in",
    Problem.SIGN_IN_ENDED: "needs a new sign-in: the last one ended",
    Problem.CLIENT_REFUSED: "stopped working: its client ID or secret is refused",
    Problem.PERMISSION_MISSING: "can't be read: a permission was left out at the sign-in",
    Problem.API_SWITCHED_OFF: "can't be read: calendars are switched off in its app",
    Problem.REFUSED_BY_ORGANIZATION: "can't be read: its organization doesn't allow it",
}


class AccountConnectedError(CommandError):
    code = "account_connected"

    def __init__(self) -> None:
        super().__init__("This account is connected already")


def account_label(provider: str, kind: str) -> str:
    """What an account is called before its address is known: "Google, work account"."""
    return f"{provider.capitalize()}, {kind} account"


async def _change(session: AsyncSession, connection: Connection, **values: Any) -> None:  # noqa: ANN401
    """Write what differs: a read that finds nothing new records nothing."""
    changed = {name: value for name, value in values.items() if getattr(connection, name) != value}
    if changed:
        await session.execute(update(Connection).where(Connection.id == connection.id).values(**changed))


class AddConnection(Command[UUID]):
    """An account to connect, in a space. It has nothing to read until its first sign-in."""

    command = "connections.add"
    provider: Provider
    kind: AccountKind
    space_id: UUID

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        connection_id, name = uuid.uuid7(), account_label(self.provider, self.kind)
        statement = insert(Connection).values(
            id=connection_id,
            user_id=await require_user(session),
            provider=self.provider,
            kind=self.kind,
            space_id=self.space_id,
            name=name,
            granted=[],
            health=Health.BROKEN,
            problem=Problem.NOT_SIGNED_IN,
        )
        try:
            await session.execute(statement)
        except IntegrityError as error:
            if isinstance(error.orig, ForeignKeyViolation):
                raise SpaceNotFoundError from error
            raise
        return Done(f"Added {name}, to sign in to", connection_id, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        space = await execute(session, CreateSpace(name=f"Accounts {uuid.uuid4()}"), actor=Actor.YOU)
        return cls(provider=Provider.GOOGLE, kind=AccountKind.PERSONAL, space_id=space.value.id)


async def _example_connection(session: AsyncSession) -> UUID:
    return (await execute(session, await AddConnection.example(session), actor=Actor.YOU)).value


class SaveSignIn(Command[None]):
    """You signed in: which account it is, and what you allowed. Its calendars stay as last read."""

    command = "connections.save_sign_in"
    connection_id: UUID
    account_id: AccountId
    granted: tuple[Permission, ...]
    project: str

    async def apply(self, session: AsyncSession) -> Done[None]:
        connection = await read_row(session, self.connection_id, lock=True)
        if connection.account_id not in (None, self.account_id):
            # `secrets` refused it already: an account's connection is never another's
            raise AccountConnectedError
        try:
            await _change(
                session,
                connection,
                account_id=self.account_id,
                granted=[each.value for each in self.granted],
                project=self.project,
                health=Health.WORKING,
                problem=None,
            )
        except IntegrityError as error:
            if isinstance(error.orig, UniqueViolation):
                raise AccountConnectedError from error
            raise
        return Done(f"Signed in to {connection.name}", None, space_id=connection.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(
            connection_id=await _example_connection(session),
            account_id=uuid.uuid4().hex,
            granted=(Permission.CALENDARS_LIST,),
            project="123456789012",
        )


class SaveCalendars(Command[None]):
    """The account was read: its calendars, as they are now. One it no longer has goes, with its events."""

    command = "connections.save_calendars"
    connection_id: UUID
    read: AccountCalendars
    # What stops the reading of their events, if it lasts: the connection is broken, though its calendars are known
    problem: Problem | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        connection = await read_row(session, self.connection_id, lock=True)
        name = (self.read.address or connection.name)[:_NAME_LENGTH]
        problem = self.problem if self.problem in LASTING else None
        await _change(
            session, connection, name=name, health=Health.BROKEN if problem else Health.WORKING, problem=problem
        )
        query = select(CalendarRow).where(CalendarRow.connection_id == connection.id)
        rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
        known = {row.external_id: row for row in rows}
        now = {calendar.external_id: calendar for calendar in self.read.calendars}
        gone = [row.id for external_id, row in known.items() if external_id not in now]
        await session.execute(delete(CalendarRow).where(CalendarRow.id.in_(gone)))
        # The main one last, so there are never two
        for calendar in sorted(now.values(), key=lambda each: each.main):
            await self._save(session, calendar, known.get(calendar.external_id))
        summary = f"{name} {_WHY[problem]}" if problem else f"Read the calendars of {name}: {len(now)}"
        return Done(summary, None, space_id=connection.space_id)

    async def _save(self, session: AsyncSession, calendar: Calendar, row: CalendarRow | None) -> None:
        values = calendar.model_dump(exclude={"external_id", "instance"})
        if row is None:
            ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "connection_id": self.connection_id}
            await session.execute(insert(CalendarRow).values(**ids, external_id=calendar.external_id, **values))
        elif any(getattr(row, name) != value for name, value in values.items()):
            await session.execute(update(CalendarRow).where(CalendarRow.id == row.id).values(**values))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        main = Calendar(external_id="a@example.com", name="Mine", color="#0b8043", role=Role.OWNER, main=True)
        read = AccountCalendars(address="a@example.com", calendars=(main,))
        return cls(connection_id=await _example_connection(session), read=read)


class RecordProblem(Command[None]):
    """The account can't be read, until something is done about it. What was read stays."""

    command = "connections.record_problem"
    connection_id: UUID
    problem: Problem

    async def apply(self, session: AsyncSession) -> Done[None]:
        connection = await read_row(session, self.connection_id, lock=True)
        if self.problem in LASTING:
            await _change(session, connection, health=Health.BROKEN, problem=self.problem)
        why = _WHY.get(self.problem, "couldn't be read just now")
        return Done(f"{connection.name} {why}", None, space_id=connection.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(connection_id=await _example_connection(session), problem=Problem.SIGN_IN_ENDED)
