"""A connection as Settings shows it (features §18b): never a token, nor the account's id at its provider."""

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import NotFoundError
from jess.commands.secrets.expiring import WARN_BEFORE
from jess.commands.secrets.inventory import SecretView, list_secrets
from jess.db.calendar_write_models import JessCalendarRow
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead
from jess.db.mail_models import Mailbox
from jess.providers.calendars import Role
from jess.providers.problems import Problem
from shared.drive_contract import DriveChoice, DriveSees
from shared.mail_contract import CanSend
from shared.secrets_contract import Kind
from shared.sign_in_contract import (
    MailChoice,
    Permission,
    Provider,
    connection_name,
    drive_permissions,
    lacking,
    project_of,
)


class AccountKind(StrEnum):
    """Whose account it is, which says what app it needs (D69). Stored: never rename one."""

    PERSONAL = "personal"
    WORK = "work"


class Health(StrEnum):
    WORKING = "working"
    # Its sign-in ends within a week. Never stored: it comes with time
    EXPIRING = "expiring"
    BROKEN = "broken"


class CalendarView(BaseModel):
    id: UUID
    name: str
    # As you set it at the provider: `#0b8043`
    color: str | None
    role: Role
    main: bool
    # The one Jess plans your tasks in
    jess: bool = False


class MailView(BaseModel):
    """What Jess may do in the account's mailbox (D141), and how reading it goes."""

    choice: MailChoice
    # What stops its reading alone, while the calendars may work
    problem: Problem | None = None
    # Whether the sign-in could send mail, as last tried. Nothing is sent without your yes or a rule either way
    can_send: CanSend | None = None
    # When every new email was last found
    last_read_at: datetime | None = None


class ConnectionView(BaseModel):
    id: UUID
    provider: Provider
    kind: AccountKind
    space_id: UUID
    # Its address, once it was read
    name: str
    health: Health
    # Why it is broken
    problem: Problem | None
    # Since when it can't be read, for an account that was read before
    broken_since: datetime | None
    # Its app's id, once a sign-in was started with it
    client_id: str | None
    # The provider's project its app belongs to, for links to the right page there
    project: str | None
    granted: list[Permission]
    # What is on and wasn't allowed yet: turned on since, or left unticked at the sign-in
    missing: list[Permission]
    # When the sign-in ends by itself, if it does
    ends_at: datetime | None
    last_read_at: datetime | None
    mail: MailView
    drive: DriveChoice
    # The main one first
    calendars: list[CalendarView]
    secrets: list[SecretView]


class ConnectionNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such connection")


def mail_choice(connection: Connection) -> MailChoice:
    return MailChoice(
        on=connection.mail,
        send=connection.mail_send,
        organize=connection.mail_organize,
        auto_reply=connection.mail_auto_reply,
    )


def drive_choice(connection: Connection) -> DriveChoice:
    return DriveChoice(
        sees=DriveSees(connection.drive_sees), write=connection.drive_write, folders=tuple(connection.drive_folders)
    )


def all_on(connection: Connection) -> tuple[Permission, ...]:
    """Everything the account is asked for."""
    return (*mail_choice(connection).permissions(), *drive_permissions(drive_choice(connection)))


def vault_name(connection: Connection) -> str:
    return connection_name(Provider(connection.provider), connection.id)


async def read_row(session: AsyncSession, connection_id: UUID, *, lock: bool = False) -> Connection:
    query = select(Connection).where(Connection.id == connection_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise ConnectionNotFoundError
    return row


async def list_connections(session: AsyncSession) -> list[ConnectionView]:
    """Every connection, the oldest first."""
    query = select(Connection).order_by(Connection.created_at, Connection.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    around = await _Around.read(session)
    return [around.view(row) for row in rows]


async def read_connection(session: AsyncSession, connection_id: UUID) -> ConnectionView:
    row = await read_row(session, connection_id)
    return (await _Around.read(session)).view(row)


class _Around(BaseModel):
    """What is read beside the connections' rows, for all of them at once."""

    now: datetime
    calendars: dict[UUID, list[CalendarView]] = {}
    # None for an account that was tried and never read
    read_at: dict[UUID, datetime | None]
    secrets: dict[str, list[SecretView]] = {}
    mail: dict[UUID, dict[str, Any]] = {}

    @classmethod
    async def read(cls, session: AsyncSession) -> Self:
        reads = (await session.execute(select(ConnectionRead.connection_id, ConnectionRead.last_read_at))).all()
        around = cls(now=await database_now(session), read_at={row.connection_id: row.last_read_at for row in reads})
        own = (await session.execute(select(JessCalendarRow.account_id, JessCalendarRow.external_id))).one_or_none()
        accounts = {
            row.id: row.account_id for row in (await session.execute(select(Connection.id, Connection.account_id)))
        }
        query = select(CalendarRow).order_by(CalendarRow.main.desc(), CalendarRow.name, CalendarRow.id)
        for row in (await session.execute(query.execution_options(populate_existing=True))).scalars():
            calendar = CalendarView.model_validate(row, from_attributes=True)
            calendar.jess = own is not None and tuple(own) == (accounts[row.connection_id], row.external_id)
            around.calendars.setdefault(row.connection_id, []).append(calendar)
        boxes = select(Mailbox.connection_id, Mailbox.problem, Mailbox.can_send, Mailbox.complete_at)
        for connection_id, problem, can_send, complete_at in (await session.execute(boxes)).all():
            around.mail[connection_id] = {"problem": problem, "can_send": can_send, "last_read_at": complete_at}
        for secret in await list_secrets(session):
            around.secrets.setdefault(secret.connection, []).append(secret)
        return around

    def view(self, row: Connection) -> ConnectionView:
        choice = mail_choice(row)
        granted = [Permission(each) for each in row.granted]
        secrets = self.secrets.get(vault_name(row), [])
        ends_at = next((each.expires_at for each in secrets if each.kind is Kind.OAUTH_TOKEN), None)
        return ConnectionView(
            id=row.id,
            provider=Provider(row.provider),
            kind=AccountKind(row.kind),
            space_id=row.space_id,
            name=row.name,
            health=_health(row, ends_at, self.now),
            problem=Problem(row.problem) if row.problem else None,
            broken_since=row.broken_since,
            client_id=row.client_id,
            project=project_of(row.client_id) if row.client_id else row.project,
            granted=granted,
            missing=list(lacking(all_on(row), granted)) if row.account_id else [],
            ends_at=ends_at,
            last_read_at=self.read_at.get(row.id),
            mail=MailView(choice=choice, **self.mail.get(row.id, {})),
            drive=drive_choice(row),
            calendars=self.calendars.get(row.id, []),
            secrets=secrets,
        )


def _health(row: Connection, ends_at: datetime | None, now: datetime, before: timedelta = WARN_BEFORE) -> Health:
    if row.health == Health.WORKING and ends_at is not None and ends_at - before <= now:
        return Health.EXPIRING
    return Health(row.health)
