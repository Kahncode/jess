"""
Reading an account (tech §5.1): its calendars now, and what went wrong when it can't be read.

A problem that lasts marks the connection broken; one that passes, such as no answer, only leaves it unread. Either
way nothing that was read is deleted.
"""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import calendars_through
from jess.commands.connections.commands import RecordProblem, SaveCalendars, SaveSignIn
from jess.commands.connections.views import read_connection, read_row, vault_name
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, Executed, execute
from jess.commands.secrets.client import SecretNotFoundError, SecretsClient
from jess.commands.secrets.inventory import SecretView
from jess.commands.secrets.reconnect import register_test, try_secret
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.refusals import NoAnswerError
from jess.db.connection_models import ConnectionRead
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
        account = await client.signed_in_account(await require_user(session), vault_name(row))
    except SecretNotFoundError:
        return await _failed(session, connection_id, NotSignedInError())
    if (row.account_id, row.granted, row.project) != (account.account_id, account.granted, account.project):
        await save_account(session, client, connection_id, account)
    return await read_account(session, client, connection_id, account)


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
    return await execute(session, signed_in, actor=Actor.YOU)


async def read_account(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, account: SignedInAccount
) -> ProblemView | None:
    try:
        read = await calendars_through(client, account).list_calendars()
    except ProviderError as error:
        return await _failed(session, connection_id, error)
    await execute(session, SaveCalendars(connection_id=connection_id, read=read), actor=Actor.JESS)
    await mark_read(session, connection_id)
    # Lost with an old vault, and back: this read used both
    for secret in (await read_connection(session, connection_id)).secrets:
        if secret.waiting:
            await try_secret(session, client, secret.id)
    return None


async def _failed(session: AsyncSession, connection_id: UUID, error: ProviderError) -> ProblemView:
    await execute(session, RecordProblem(connection_id=connection_id, problem=error.problem), actor=Actor.JESS)
    return ProblemView.of(error)


async def mark_read(session: AsyncSession, connection_id: UUID) -> None:
    at = await database_now(session)
    row = insert(ConnectionRead).values(
        connection_id=connection_id, user_id=await require_user(session), last_read_at=at
    )
    await session.execute(
        row.on_conflict_do_update(index_elements=[ConnectionRead.connection_id], set_={"last_read_at": at})
    )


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
