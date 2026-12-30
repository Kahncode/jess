"""What `secrets` keeps of a server: where it goes or what it reaches, and the tools you picked. Passed on whole."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.mcp.pins import Pin
from jess.commands.mcp.views import is_usable, read_api_row, read_package_row, read_server_row, tool_rows
from jess.commands.secrets.client import SecretsClient
from jess.db.mcp_models import McpPackageRow, McpToolRow, ServerProblem
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from shared.api_contract import Api, ApiKey, ApiOperation, ApiRequest
from shared.mcp_contract import LocalKey, McpServer, Way, mcp_connection


async def tell_secrets(session: AsyncSession, client: SecretsClient, server_id: UUID) -> None:
    row, tools = await read_server_row(session, server_id), await tool_rows(session, server_id)
    usable = [each for each in tools if is_usable(each)]
    connection = mcp_connection(row.id)
    more: dict[str, Any] = {}
    if row.transport == "api":
        if row.problem == ServerProblem.NOT_ACCEPTED:
            return  # you haven't said yes to its hosts, so it has none
        api = await read_api_row(session, server_id)
        operations = tuple(ApiOperation(name=each.name, request=_request(each)) for each in usable)
        key = ApiKey.model_validate(api.key) if api.key else None
        more = {"api": Api(hosts=tuple(api.hosts), key=key, operations=operations, routes=tuple(api.routes))}
    elif row.address is None:
        package = await read_package_row(session, server_id)
        keys = await held_keys(session, client, package)
        more = {"hosts": package.hosts, "keys": [_as_key(each) for each in keys.values()]}
    await client.keep_server(
        McpServer(
            user=await require_user(session),
            connection=connection,
            address=row.address,
            way=Way(row.way),
            key_header=row.key_header,
            key_prefix=row.key_prefix,
            reads=tuple(each.name for each in usable if not each.acts),
            actions=tuple(each.name for each in usable if each.acts),
            **more,
        )
    )


async def held_keys(session: AsyncSession, client: SecretsClient, package: McpPackageRow) -> dict[str, SecretRow]:
    """Its keys that the vault holds, by the variable each is in: the one scope of its secret."""
    held = {each.id for each in await client.held(await require_user(session))} if package.keys else set()
    query = select(SecretRow).where(SecretRow.connection == mcp_connection(package.server_id), SecretRow.id.in_(held))
    rows = (await session.execute(query.order_by(SecretRow.id))).scalars()
    by_variable = {each.scopes[0]: each for each in rows if each.scopes}
    return {name: by_variable[name] for name in package.keys if name in by_variable}


def _as_key(row: SecretRow) -> LocalKey:
    return LocalKey(secret_id=row.id, variable=row.scopes[0], purpose=row.purpose, expires_at=row.expires_at)


def _request(tool: McpToolRow) -> ApiRequest:
    request = Pin.model_validate(tool.pin).request
    assert request is not None  # noqa: S101 - each tool of an API has one
    return request
