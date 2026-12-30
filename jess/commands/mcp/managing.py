"""
Connecting an MCP server (tech §5.2), from its address to its tools, and removing it.

`secrets` keeps where each goes and the tools that were picked: whatever changes here is passed on in the same
transaction, so without it nothing changes.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Executed, execute
from jess.commands.mcp.apis.asking import try_operation
from jess.commands.mcp.client import Listing, Server, Transport, list_tools
from jess.commands.mcp.commands import AddServer, RecordServerProblem, RemoveServer
from jess.commands.mcp.incidents import close_server_cards, follow_server
from jess.commands.mcp.local.folders import folder_of
from jess.commands.mcp.telling import tell_secrets
from jess.commands.mcp.tools import SaveTools
from jess.commands.mcp.views import NotAcceptedError, ServerNotFoundError, read_api_row, read_server, read_server_row
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.reconnect import bring_back, lost_secret
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.refusals import ServerRefusedError
from jess.db.mcp_models import McpServerRow, ServerProblem
from jess.db.pause import refuse_while_read_only
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from jess.jobs import Work
from shared.addresses import https_address
from shared.mcp_contract import (
    McpRefusal,
    OpenApp,
    StartedMcpSignIn,
    StartMcpSignIn,
    Way,
    mcp_connection,
)
from shared.secrets_contract import Kind, OpenedField, SecretDetails
from shared.sign_in_contract import AccountRef

_TRANSPORTS: dict[str, Transport] = {"http": "http", "sse": "sse", "api": "api"}
# What a refusal says of the connection itself. The others are of one sign-in that didn't work
LASTING = {
    McpRefusal.ENDED: ServerProblem.SIGN_IN_ENDED,
    McpRefusal.KEY_REFUSED: ServerProblem.KEY_REFUSED,
    McpRefusal.CLIENT_REFUSED: ServerProblem.CLIENT_REFUSED,
    McpRefusal.NOT_SIGNED_IN: ServerProblem.NOT_SIGNED_IN,
}


class ToolWithheldError(CommandError):
    """The server doesn't describe the tool as you accepted it: `listing` is what it says now."""

    code = "tool_withheld"

    def __init__(self, listing: Listing) -> None:
        super().__init__("The service changed this tool since the user accepted it, so it waits for their yes")
        self.listing = listing


async def add(session: AsyncSession, client: SecretsClient, server: AddServer) -> Executed[UUID]:
    added = await execute(session, server, actor=Actor.YOU)
    await tell_secrets(session, client, added.value)
    return added


async def change(
    session: AsyncSession, client: SecretsClient, server_id: UUID, command: Command[None]
) -> Executed[None]:
    """Run a command of a server or of its tools, and pass on what it changed."""
    done = await execute(session, command, actor=Actor.YOU)
    await tell_secrets(session, client, server_id)
    await follow_server(session, server_id)
    return done


async def open_key_field(session: AsyncSession, client: SecretsClient, server_id: UUID) -> OpenedField:
    """For the key: a new one, or one in the place of the one there is."""
    row, user_id = await read_server_row(session, server_id), await require_user(session)
    if row.problem == ServerProblem.NOT_ACCEPTED:
        raise NotAcceptedError
    if row.transport == "api":
        hosts = (await read_api_row(session, server_id)).hosts
    elif row.address is None:
        raise ServerNotFoundError  # it may have several, each its own (`local.connecting`)
    else:
        hosts = [https_address(row.address)[1]]
    connection = mcp_connection(row.id)
    lost = await lost_secret(session, connection)
    keys = select(SecretRow.id).where(SecretRow.connection == connection, SecretRow.kind == Kind.API_KEY)
    if lost is None and (held := (await session.execute(keys.limit(1))).scalar_one_or_none()) is not None:
        return await client.open_replacement(user_id, held, None)
    key = SecretDetails(
        name=f"{row.name}, key",
        purpose=f"To use {row.name}",
        kind=Kind.API_KEY,
        connection=connection,
        standalone=False,
        space_id=row.space_id,
        allowed_hosts=hosts,
        get_again=f"In the settings of {row.name}, where it lists its keys",
    )
    return await client.open_field(user_id, key, lost)


async def open_app_field(session: AsyncSession, client: SecretsClient, server_id: UUID) -> OpenedField:
    row = await _on_the_web(session, server_id)
    await tell_secrets(session, client, server_id)
    return await client.open_app_field(OpenApp(account=await _account(session, row)))


async def start_sign_in(session: AsyncSession, client: SecretsClient, server_id: UUID) -> StartedMcpSignIn:
    """The service's address to open. ServerRefusedError: it refuses Jess, and says which ways are left."""
    row = await _on_the_web(session, server_id)
    await tell_secrets(session, client, server_id)
    started = await client.start_server_sign_in(StartMcpSignIn(account=await _account(session, row)))
    await record_secret_events(session, client)
    return started


async def _on_the_web(session: AsyncSession, server_id: UUID) -> McpServerRow:
    """ServerNotFoundError: it runs in the sandbox or is an API, so there is nowhere to sign in."""
    row = await read_server_row(session, server_id)
    if row.address is None:
        raise ServerNotFoundError
    return row


async def try_server(session: AsyncSession, client: SecretsClient, server_id: UUID) -> None:
    """
    Have it list its tools, and keep what it says. One that ended is marked so: the caller reads what came of it.

    NoAnswerError, ServerFailedError: nothing is known of it, so nothing changes.
    """
    await refuse_while_read_only(session)
    row, user_id = await read_server_row(session, server_id), await require_user(session)
    # A new vault doesn't know it yet
    await tell_secrets(session, client, server_id)
    if row.problem == ServerProblem.NOT_ACCEPTED:
        raise NotAcceptedError
    try:
        if row.transport == "api":
            listing = Listing(await try_operation(session, client, server_id), "api")
        else:
            listing = await list_tools(client, server_of(row, user_id))
    except ServerRefusedError as error:
        if error.refusal not in LASTING:
            raise
        await record_refusal(session, server_id, error)
    else:
        await save_listing(session, client, server_id, listing)
    await record_secret_events(session, client)


async def save_listing(session: AsyncSession, client: SecretsClient, server_id: UUID, listing: Listing) -> None:
    saved = SaveTools(server_id=server_id, tools=listing.tools, transport=listing.transport)
    await execute(session, saved, actor=Actor.JESS)
    await tell_secrets(session, client, server_id)
    await follow_server(session, server_id)
    # Lost with an old vault, and back: this used them
    for secret in (await read_server(session, server_id)).secrets:
        if secret.waiting:
            await bring_back(session, secret)


async def remove_server(session: AsyncSession, client: SecretsClient, server_id: UUID) -> Executed[None]:
    """The secrets go first: one cut short leaves a server that isn't signed in, to remove again."""
    await refuse_while_read_only(session)
    row, connection = await read_server_row(session, server_id), mcp_connection(server_id)
    name, local = row.name, row.way == Way.LOCAL
    await client.forget_server(await require_user(session), connection)
    await record_secret_events(session, client)
    # Those a lost vault no longer had
    await session.execute(delete(SecretRow).where(SecretRow.connection == connection))
    done = await execute(session, RemoveServer(server_id=server_id), actor=Actor.YOU)
    await close_server_cards(session, server_id, name)
    if local:
        await asyncio.to_thread(folder_of(server_id).delete)
    return done


@asynccontextmanager
async def noting(work: Work, client: SecretsClient, server_id: UUID) -> AsyncIterator[None]:
    """
    Around one use in a run: what it finds out of the server is kept, and its error goes on to who asked.

    By Jess and not by the run, which writes nothing of a connection.
    """
    outside, plain = work.outside_run(), client.outside_run().without_effect()
    try:
        yield
    except ServerRefusedError as error:
        if error.refusal in LASTING:
            async with outside.transaction() as session:
                await record_refusal(session, server_id, error)
        raise
    except ToolWithheldError as error:
        async with outside.transaction() as session:
            await save_listing(session, plain, server_id, error.listing)
        raise


def server_of(row: McpServerRow, user_id: UUID) -> Server:
    transport = _TRANSPORTS.get(row.transport or "")
    return Server(row.id, user_id, mcp_connection(row.id), row.address, transport)


async def _account(session: AsyncSession, row: McpServerRow) -> AccountRef:
    user_id = await require_user(session)
    return AccountRef(user=user_id, connection=mcp_connection(row.id), label=row.name, space_id=row.space_id)


async def record_refusal(session: AsyncSession, server_id: UUID, error: ServerRefusedError) -> None:
    problem = RecordServerProblem(server_id=server_id, problem=LASTING[error.refusal])
    await execute(session, problem, actor=Actor.JESS)
    await follow_server(session, server_id)
