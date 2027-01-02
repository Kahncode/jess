"""
Reading an account (tech §5.1): its calendars now, and what went wrong when it can't be read.

`jess.commands.calendars` reads what is in them.

A problem that lasts marks the connection broken; one that passes, such as no answer, only leaves it unread. Either
way nothing that was read is deleted.
"""

from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import calendars_through, contacts_through
from jess.commands.connections.commands import RecordProblem, SaveCalendars, SaveSignIn
from jess.commands.connections.drive_card import close_allowed
from jess.commands.connections.incidents import follow_health
from jess.commands.connections.views import read_connection, read_row, vault_name
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, Executed, execute
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView
from jess.commands.secrets.reconnect import register_test, try_secret
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.refusals import NoAnswerError, SecretNotFoundError
from jess.db.connection_models import Connection, ConnectionRead
from jess.db.user import require_user
from jess.providers.problems import (
    PASSING,
    Api,
    ApiSwitchedOffError,
    NotSignedInError,
    PermissionMissingError,
    Problem,
    ProviderError,
)
from shared.sign_in_contract import Permission, Provider, SignedInAccount


class ProblemView(BaseModel):
    """What went wrong, typed: the setup's guide names the step that fixes each (tech §5.6)."""

    problem: Problem
    # `permission_missing`: the one left out
    permission: Permission | None = None
    # `api_switched_off`: which part, and the project to switch it on in
    api: Api | None = None
    project: str | None = None

    @classmethod
    def of(cls, error: ProviderError) -> ProblemView:
        view = cls(problem=error.problem)
        if isinstance(error, PermissionMissingError):
            view.permission = error.permission
        if isinstance(error, ApiSwitchedOffError):
            view.api, view.project = error.api, error.project
        return view


async def try_connection(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> ProblemView | None:
    """
    Read the account now. What is wrong, None once it was read.

    The vault says which sign-in there is, so one whose end was cut short here is taken up.
    """
    row = await read_row(session, connection_id)
    try:
        account = await signed_in(session, client, row)
    except NotSignedInError as error:
        return await _failed(session, connection_id, error)
    return await read_account(session, client, connection_id, account)


async def try_contacts(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> ProblemView | None:
    """Whether its contacts can be read: what is wrong, None once one request worked. The calendars don't need them."""
    try:
        account = await signed_in(session, client, await read_row(session, connection_id))
        if Permission.CONTACTS_READ not in account.granted:
            raise PermissionMissingError(Permission.CONTACTS_READ)
        await contacts_through(client, account).try_reading()
    except ProviderError as error:
        return ProblemView.of(error)
    return None


async def signed_in(session: AsyncSession, client: SecretsClient, row: Connection) -> SignedInAccount:
    """The account as the vault holds it, recorded here if that was cut short. Raises `NotSignedInError`."""
    try:
        account = await client.signed_in_account(await require_user(session), vault_name(row))
    except SecretNotFoundError:
        raise NotSignedInError from None
    if (row.account_id, row.granted, row.project) != (account.account_id, account.granted, account.project):
        await save_account(session, client, row.id, account)
    return account


def events_refused(account: SignedInAccount) -> ProviderError | None:
    """The permission to read events, if it was left unticked: no request is needed to know."""
    allowed = Permission.EVENTS_READ in account.granted
    return None if allowed else PermissionMissingError(Permission.EVENTS_READ)


async def save_account(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, account: SignedInAccount
) -> Executed[None]:
    """Record a sign-in that the vault holds, and its secrets in the inventory."""
    await record_secret_events(session, client)
    signed_in = SaveSignIn(
        connection_id=connection_id,
        account_id=account.account_id,
        granted=tuple(account.granted),
        project=account.project,
    )
    # What changes from now on is what you missed (`jess.commands.accounts.catching_up`)
    missed = update(ConnectionRead).where(ConnectionRead.connection_id == connection_id).values(changed=0)
    await session.execute(missed)
    saved = await execute(session, signed_in, actor=Actor.YOU)
    await close_allowed(session, connection_id, account.granted)
    return saved


async def read_account(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, account: SignedInAccount
) -> ProblemView | None:
    try:
        read = await calendars_through(client, account).list_calendars()
    except ProviderError as error:
        return await _failed(session, connection_id, error)
    refused = events_refused(account)
    saved = SaveCalendars(connection_id=connection_id, read=read, problem=refused.problem if refused else None)
    await execute(session, saved, actor=Actor.JESS)
    await follow_health(session, connection_id)
    await mark_read(session, connection_id)
    # Lost with an old vault, and back: this read used both
    for secret in (await read_connection(session, connection_id)).secrets:
        if secret.waiting:
            await try_secret(session, client, secret.id)
    return ProblemView.of(refused) if refused else None


async def _failed(session: AsyncSession, connection_id: UUID, error: ProviderError) -> ProblemView:
    await execute(session, RecordProblem(connection_id=connection_id, problem=error.problem), actor=Actor.JESS)
    await follow_health(session, connection_id)
    return ProblemView.of(error)


async def mark_read(session: AsyncSession, connection_id: UUID) -> None:
    """The account's calendars were read. Their events are next, at once (`jess.commands.calendars.polling`)."""
    at = await database_now(session)
    values = {"last_read_at": at, "next_read_at": at, "failures": 0, "problem": None, "wait_until": None}
    await save_reading(session, connection_id, values)


async def save_reading(session: AsyncSession, connection_id: UUID, values: dict[str, Any]) -> None:
    """`values`: columns of `connection_reads`, `next_read_at` among them."""
    row = insert(ConnectionRead).values(
        **{"failures": 0} | values, connection_id=connection_id, user_id=await require_user(session)
    )
    await session.execute(row.on_conflict_do_update(index_elements=[ConnectionRead.connection_id], set_=values))


async def sign_in_works(client: SecretsClient, user: UUID, secret: SecretView) -> bool:
    """The test call of an account's secrets: one read, which its sign-in and its app's client both make possible."""
    try:
        account = await client.signed_in_account(user, secret.connection)
        await calendars_through(client, account).list_calendars()
    except SecretNotFoundError:
        return False
    except ProviderError as error:
        if error.problem in PASSING:
            raise NoAnswerError from None
        # Google knew who asked: what is missing isn't the secret's
        return error.problem in {Problem.PERMISSION_MISSING, Problem.API_SWITCHED_OFF}
    return True


register_test(Provider.GOOGLE, sign_in_works)
