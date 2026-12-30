"""The service's routes for MCP servers: none answers with a key, a token, a code or a client secret."""

from uuid import UUID

import httpx2
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from jess_secrets.fields import Fields
from jess_secrets.mcp.access import McpAccess
from jess_secrets.mcp.apis import ApiBroker
from jess_secrets.mcp.broker import McpBroker
from jess_secrets.mcp.discovery import look
from jess_secrets.mcp.errors import McpRefusedError
from jess_secrets.mcp.local_keys import follow_hosts
from jess_secrets.mcp.servers import McpServers
from jess_secrets.mcp.sign_ins import McpSignIns
from jess_secrets.mcp.web import public_address
from jess_secrets.streaming import StreamedAnswer
from jess_secrets.vault import Vault
from shared.api_contract import API_USE_PATH
from shared.forward_contract import ForwardResponse
from shared.mcp_contract import (
    MCP_REFUSED,
    MCP_STREAM_PATH,
    MCP_USE_PATH,
    FinishMcpSignIn,
    LookAt,
    McpLook,
    McpRequest,
    McpServer,
    McpUse,
    OpenApp,
    SignedInServer,
    StartedMcpSignIn,
    StartMcpSignIn,
)
from shared.secrets_contract import Connection, OpenedField


def add_mcp(app: FastAPI, vault: Vault, http: httpx2.AsyncClient, fields: Fields, origin: str | None) -> McpSignIns:
    servers, access = McpServers(vault.path), McpAccess(vault, http)
    sign_ins = McpSignIns(servers, access, origin)
    _add_uses(app, McpBroker(servers, access), ApiBroker(servers, access))

    @app.post("/mcp/look")
    async def look_at(body: LookAt) -> McpLook:
        """What the server at this address asks for. Nothing of yours goes there."""
        return await look(http, body.address)

    @app.put("/mcp/servers", status_code=status.HTTP_204_NO_CONTENT)
    def keep(body: McpServer) -> None:
        """Where a connection goes, and the tools you picked."""
        vault.check_open()
        if body.address is not None:
            public_address(body.address)
        servers.keep(body)
        follow_hosts(vault, body)

    @app.delete("/mcp/servers", status_code=status.HTTP_204_NO_CONTENT)
    def forget(user: UUID, connection: Connection) -> None:
        """The connection was removed: nothing of it stays."""
        fields.forget(connection)
        sign_ins.forget(user, connection)

    @app.post("/mcp/apps/fields", status_code=status.HTTP_201_CREATED)
    async def open_app(body: OpenApp) -> OpenedField:
        return fields.open(await sign_ins.app_field(body.account))

    @app.post("/mcp/sign-ins", status_code=status.HTTP_201_CREATED)
    async def start(body: StartMcpSignIn) -> StartedMcpSignIn:
        return await sign_ins.start(body)

    @app.post("/mcp/sign-ins/finish")
    async def finish(body: FinishMcpSignIn) -> SignedInServer:
        return await sign_ins.finish(body)

    @app.exception_handler(McpRefusedError)
    async def _refused(_request: Request, error: McpRefusedError) -> JSONResponse:
        answer = {"error": MCP_REFUSED, "refusal": error.refusal, "connection": error.connection, "ways": error.ways}
        return JSONResponse(answer, status_code=status.HTTP_409_CONFLICT)

    return sign_ins


def _add_uses(app: FastAPI, broker: McpBroker, apis: ApiBroker) -> None:
    @app.post(MCP_STREAM_PATH, response_model=None)
    async def stream(body: McpRequest) -> StreamedAnswer:
        """The server's answer as it arrives (`shared.stream_contract`). A refusal comes before anything is sent."""
        return await broker.stream(body)

    @app.post(MCP_USE_PATH, status_code=status.HTTP_204_NO_CONTENT)
    def allow(body: McpUse) -> None:
        """Whether this use of a server in the sandbox may be made. A yes it names is then used up."""
        broker.allow(body)

    @app.post(API_USE_PATH)
    async def use(body: McpUse) -> ForwardResponse:
        """One use of an operation you picked, and what the API answered, whatever its status."""
        return await apis.use(body)
