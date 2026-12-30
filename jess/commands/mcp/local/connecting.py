"""
Connecting a server that runs in the sandbox (tech §5.2): from the configuration you paste to its tools.

- `connect`: each server of the configuration, with its keys straight to the vault.
- `look_for_version`: what its package index has, for your yes.
- `open_field`: for one of its keys. `try_local`: start it, and have it list its tools.

Nothing of it runs before you accepted a version, and no transaction is open while the sandbox works.
"""

import contextlib
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mcp.client import Listing
from jess.commands.mcp.local.commands import AddLocalServer, OfferVersion
from jess.commands.mcp.local.configuration import CannotRun, Found, read_configuration
from jess.commands.mcp.local.packages import look_up
from jess.commands.mcp.local.runs import started, wanted_of
from jess.commands.mcp.managing import LASTING, record_refusal, save_listing
from jess.commands.mcp.telling import held_keys, tell_secrets
from jess.commands.mcp.views import ServerNotFoundError, ServerView, list_servers, read_package_row, read_server_row
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.reconnect import lost_secret
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.refusals import ServerRefusedError
from jess.db.pause import refuse_while_read_only
from jess.db.user import require_user
from jess.library.bench import Bench
from shared.mcp_contract import mcp_connection
from shared.secrets_contract import Kind, OpenedField, SecretDetails


class NotConnected(BaseModel):
    """One of the configuration that can't run here, and why."""

    name: str
    why: CannotRun


class ReadConfiguration(BaseModel):
    servers: list[ServerView]
    refused: list[NotConnected]


async def connect(session: AsyncSession, client: SecretsClient, space_id: UUID, text: str) -> ReadConfiguration:
    """All it names that can run here, to finish connecting. NotAConfigurationError: it names none."""
    await refuse_while_read_only(session)
    read = read_configuration(text)
    added = [(await _add(session, space_id, each), each) for each in read if isinstance(each, Found)]
    try:
        for server_id, found in added:
            await tell_secrets(session, client, server_id)
            for variable, value in found.keys.items():
                if value:
                    opened = await _field(session, client, server_id, variable)
                    await client.save(opened.token, value.encode())
            await record_secret_events(session, client)
    except BaseException:
        # They aren't added, so nothing of them stays in the vault
        with contextlib.suppress(CommandError):
            for server_id, _ in added:
                await client.forget_server(await require_user(session), mcp_connection(server_id))
        raise
    ids = {server_id for server_id, _ in added}
    servers = [each for each in await list_servers(session) if each.id in ids]
    refused = [NotConnected(name=each.name, why=each.why) for each in read if not isinstance(each, Found)]
    return ReadConfiguration(servers=servers, refused=refused)


async def _add(session: AsyncSession, space_id: UUID, found: Found) -> UUID:
    server = AddLocalServer(
        name=found.name,
        space_id=space_id,
        ecosystem=found.ecosystem,
        package=found.package,
        asked=found.asked,
        program=found.program,
        arguments=found.arguments,
        variables=found.variables,
        keys=tuple(found.keys),
        hosts=found.hosts,
    )
    return (await execute(session, server, actor=Actor.YOU)).value


async def look_for_version(bench: Bench, server_id: UUID) -> bool:
    """The newest version that may be used, offered when it isn't the one you accepted. Whether it is new."""
    async with bench.record.transaction() as session:
        await refuse_while_read_only(session)
        wanted = wanted_of(await read_package_row(session, server_id))
    found = await look_up(bench, wanted)
    async with bench.record.transaction() as session:
        offer = OfferVersion(server_id=server_id, version=found.version, lock=found.lock)
        return (await execute(session, offer, actor=Actor.JESS)).value


async def open_field(session: AsyncSession, client: SecretsClient, server_id: UUID, variable: str) -> OpenedField:
    """For one of its keys: a new one, or one in the place of the one there is."""
    await tell_secrets(session, client, server_id)
    return await _field(session, client, server_id, variable)


async def _field(session: AsyncSession, client: SecretsClient, server_id: UUID, variable: str) -> OpenedField:
    server, package = await read_server_row(session, server_id), await read_package_row(session, server_id)
    if variable not in package.keys:
        raise ServerNotFoundError
    user_id, connection = await require_user(session), mcp_connection(server_id)
    if (held := (await held_keys(session, client, package)).get(variable)) is not None:
        return await client.open_replacement(user_id, held.id, None)
    key = SecretDetails(
        name=f"{server.name[:40]}, {variable}"[:80],
        purpose=f"To use {server.name}",
        kind=Kind.API_KEY,
        connection=connection,
        standalone=False,
        space_id=server.space_id,
        scopes=[variable],
        allowed_hosts=package.hosts,
        get_again=f"In the settings of {server.name}, where it lists its keys",
    )
    return await client.open_field(user_id, key, await lost_secret(session, connection, variable))


async def try_local(bench: Bench, server_id: UUID) -> None:
    """Start it, and keep what it lists. NotAcceptedError: you accepted no version of it yet."""
    async with bench.record.transaction() as session:
        await refuse_while_read_only(session)
    try:
        async with started(bench, server_id) as server:
            tools = await server.tools()
    except ServerRefusedError as error:
        if error.refusal not in LASTING:
            raise
        async with bench.record.transaction() as session:
            await record_refusal(session, server_id, error)
    else:
        async with bench.record.transaction() as session:
            await save_listing(session, bench.client, server_id, Listing(tools, None))
