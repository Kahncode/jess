"""
`/mcp`: the MCP server for your other agents, over streamable HTTP (features §18b, tech §1.20).

Each request stands on its own: its key is asked again, and no session is kept. The tools are those of `TOOLS`, and a
key sees only those its rights open. Each call runs in a transaction that is the agent's (`jess.db.agent`).
"""

import json

from fastapi import APIRouter, FastAPI
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from jess.api.agent_guard import no_key, token_of
from jess.api.agent_tools import TOOLS, TURN, AgentTool, call
from jess.api.idempotency import KeyReusedError
from jess.commands.agent_keys.doing import WhoAmI, who_am_i
from jess.commands.agent_keys.letting_in import let_in
from jess.commands.captures.files import MEGABYTE
from jess.commands.layer import CommandError
from jess.db.agent import Agent
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from shared.core.logging import keep_out_of_log

MCP_PATH = "/mcp"


class McpEndpoint:
    """An ASGI app, as the transport answers by itself."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        # Your tasks, and the key
        keep_out_of_log(request)
        token, app = token_of(request), request.app
        database: Database = app.state.database
        try:
            async with database.transaction() as session:
                found = None if token is None else await let_in(session, token)
                known = None if found is None else (found[1], await who_am_i(session, found[1]))
        except JessIsUpdatingError as error:
            await (await app.exception_handlers[JessIsUpdatingError](request, error))(scope, receive, send)
            return
        response: Response | None = no_key() if known is None else app.state.agent_limit.refused(known[0].key_id)
        if response is not None or known is None or token is None:
            await (response or no_key())(scope, receive, send)
            return
        origin = app.state.settings.web.origin()
        # The names Jess answers to are `TrustedHostMiddleware`'s to check
        security = TransportSecuritySettings(allowed_origins=[origin], validate_host=False)
        manager = StreamableHTTPSessionManager(
            _server(app, token, *known),
            json_response=True,
            stateless=True,
            security_settings=security,
            max_request_body_size=MEGABYTE,
        )
        async with manager.run():
            await manager.handle_request(scope, receive, send)


def _server(app: FastAPI, token: str, agent: Agent, about: WhoAmI) -> Server:
    database: Database = app.state.database
    tools = {tool.name: tool for tool in TOOLS if tool.is_open_to(agent)}

    async def list_tools(_: ServerRequestContext, __: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=[_described(tool) for tool in tools.values()])

    async def call_tool(_: ServerRequestContext, asked: CallToolRequestParams) -> CallToolResult:
        if (tool := tools.get(asked.name)) is None:
            return _refused("No such tool")
        try:
            given = tool.takes.model_validate(asked.arguments or {})
            async with database.transaction() as session:
                # Asked again: the rights this call runs with are the key's now
                if (found := await let_in(session, token)) is None or not tool.is_open_to(found[1]):
                    return _refused("This key no longer opens this")
                answer = await call(session, found[1], tool, given)
                await app.state.turns.start_after(session, session.info.pop(TURN, None))
            if tool.later is not None:
                answer = (await tool.later(app, *found, answer)).model_dump(mode="json")
        except ValidationError as error:
            wrong = (f"{'.'.join(map(str, each['loc'])) or 'arguments'}: {each['msg']}" for each in error.errors())
            return _refused("; ".join(wrong))
        except (CommandError, KeyReusedError) as error:
            return _refused(str(error))
        except JessIsUpdatingError:
            return _refused("Jess is updating. Try again in a minute")
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(answer))], structured_content=answer)

    return Server(
        "jess", version=app.version, instructions=_instructions(about), on_list_tools=list_tools, on_call_tool=call_tool
    )


def _instructions(about: WhoAmI) -> str:
    waits = "" if about.trusted else " What you add waits for the user's yes."
    return (
        "The user's tasks, projects and goals, in their assistant Jess."
        f" This key opens these spaces: {', '.join(about.spaces) or 'none'}.{waits}"
        + (
            " You can ask Jess itself with talk_to_jess: it never takes what you say for the user's word."
            * about.can_talk
        )
        + " Say what you are working on before you start, and mark it done when it is."
    )


def _refused(why: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=why)], is_error=True)


def _described(tool: AgentTool) -> Tool:
    hints = ToolAnnotations(
        read_only_hint=not tool.writes, destructive_hint=False, idempotent_hint=True, open_world_hint=False
    )
    return Tool(
        name=tool.name,
        title=tool.title,
        description=tool.description,
        input_schema=tool.takes.model_json_schema(),
        annotations=hints,
    )


router = APIRouter()
router.routes.append(Route(MCP_PATH, McpEndpoint(), include_in_schema=False))
