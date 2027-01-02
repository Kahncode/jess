"""
`/api/mcp`: the MCP servers you connected, and their tools (features §18b, tech §5.2).

What only those in the sandbox have is in `jess.api.mcp_local`.
"""

from http import HTTPStatus
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.mcp_local import bench_of
from jess.api.secrets import SecureField
from jess.api.written import Written
from jess.commands.mcp.commands import AddServer, ChangeServer, ServerName, UseWay
from jess.commands.mcp.local.connecting import try_local
from jess.commands.mcp.managing import (
    add,
    change,
    open_app_field,
    open_key_field,
    remove_server,
    start_sign_in,
    try_server,
)
from jess.commands.mcp.tools import AcceptTool, PickTool
from jess.commands.mcp.views import ServerView, list_servers, read_server
from jess.commands.secrets.client import SecretsClient
from shared.mcp_contract import Address, HeaderName, HeaderPrefix, McpLook, StartedMcpSignIn, WebWay

router = APIRouter(prefix="/mcp", tags=["mcp"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.FORBIDDEN: {"description": "`address_not_allowed`: not an HTTPS address on the web"},
    HTTPStatus.NOT_FOUND: {"description": "No such server, tool or space"},
    HTTPStatus.CONFLICT: {
        "description": "`mcp_refused`: `refusal` says why, and `ways` which ways to sign in are left"
    },
    HTTPStatus.BAD_GATEWAY: {"description": "It doesn't answer, or not as such a server does"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}


class LookedAt(BaseModel):
    address: Address


class ServerChange(BaseModel):
    """What to change. None: as it is."""

    name: ServerName | None = None
    space_id: UUID | None = None
    only_you_write: bool | None = None
    links_only: bool | None = None


class ChosenWay(BaseModel):
    way: WebWay
    key_header: HeaderName = "Authorization"
    key_prefix: HeaderPrefix = "Bearer "


class ToolChoice(BaseModel):
    on: bool


class AcceptedTool(BaseModel):
    # The digest of what you saw
    offered: str


def _client(request: Request) -> SecretsClient:
    return request.app.state.secrets


@router.post("/look", responses=_REFUSED)
async def look_at(request: Request, body: LookedAt) -> McpLook:
    """What a server asks for, before it is added: the ways to sign in, the best first."""
    return await _client(request).look_at_server(body.address)


@router.get("/servers")
async def get_servers(session: Session) -> list[ServerView]:
    """Every server, the oldest first, with its health and its tools."""
    return await list_servers(session)


@router.post("/servers", responses=_REFUSED)
async def add_server(request: Request, session: Session, body: AddServer) -> Written[ServerView]:
    """Add one to connect. Then its key or its sign-in, and a try, which lists its tools."""
    done = await add(session, _client(request), body)
    return Written(change_set_id=done.change_set_id, value=await read_server(session, done.value))


@router.patch("/servers/{server_id}", responses=_REFUSED)
async def change_server(request: Request, session: Session, server_id: UUID, body: ServerChange) -> Written[ServerView]:
    """Its name, its space, whether only you write in it, or whether what I go through in it is only linked."""
    changed = ChangeServer(server_id=server_id, **body.model_dump())
    done = await change(session, _client(request), server_id, changed)
    return Written(change_set_id=done.change_set_id, value=await read_server(session, server_id))


@router.put("/servers/{server_id}/way", responses=_REFUSED)
async def use_way(request: Request, session: Session, server_id: UUID, body: ChosenWay) -> Written[ServerView]:
    """Sign in another way, until it worked once."""
    chosen = UseWay(server_id=server_id, **body.model_dump())
    done = await change(session, _client(request), server_id, chosen)
    return Written(change_set_id=done.change_set_id, value=await read_server(session, server_id))


@router.post("/servers/{server_id}/fields/{what}", responses=_REFUSED)
async def open_field(request: Request, session: Session, server_id: UUID, what: Literal["key", "app"]) -> SecureField:
    """A secure field: for its key, or for the client ID and secret of an app you made at the service."""
    opens = open_key_field if what == "key" else open_app_field
    return SecureField.of(await opens(session, _client(request), server_id))


@router.post("/servers/{server_id}/sign-in", responses=_REFUSED)
async def sign_in(request: Request, session: Session, server_id: UUID) -> StartedMcpSignIn:
    """The service's address to open in this window. Also to sign in again."""
    return await start_sign_in(session, _client(request), server_id)


@router.post("/servers/{server_id}/try", responses=_REFUSED)
async def try_one(request: Request, server_id: UUID) -> Written[ServerView]:
    """
    Have it list its tools now. Its `problem` says what is wrong, if anything lasting is.

    One in the sandbox is started for it, with no transaction open meanwhile.
    """
    bench = bench_of(request)
    async with bench.record.transaction() as session:
        local = (await read_server(session, server_id)).local is not None
        if not local:
            await try_server(session, _client(request), server_id)
    if local:
        await try_local(bench, server_id)
    async with bench.record.transaction() as session:
        return Written(change_set_id=None, value=await read_server(session, server_id))


@router.delete("/servers/{server_id}", responses=_REFUSED)
async def delete_server(request: Request, session: Session, server_id: UUID) -> Written[None]:
    """Remove it, with its secrets and what you allowed of it. It can't be undone."""
    done = await remove_server(session, _client(request), server_id)
    return Written(change_set_id=done.change_set_id, value=None)


@router.put("/servers/{server_id}/tools/{tool_id}", responses=_REFUSED)
async def pick_tool(
    request: Request, session: Session, server_id: UUID, tool_id: UUID, body: ToolChoice
) -> Written[ServerView]:
    """Let Jess use a tool, or not."""
    picked = PickTool(server_id=server_id, tool_id=tool_id, on=body.on)
    done = await change(session, _client(request), server_id, picked)
    return Written(change_set_id=done.change_set_id, value=await read_server(session, server_id))


@router.post("/servers/{server_id}/tools/{tool_id}/accept", responses=_REFUSED)
async def accept_tool(
    request: Request, session: Session, server_id: UUID, tool_id: UUID, body: AcceptedTool
) -> Written[ServerView]:
    """Your yes to a tool that is new or that changed, as `offered` names what you saw."""
    accepted = AcceptTool(server_id=server_id, tool_id=tool_id, offered=body.offered)
    done = await change(session, _client(request), server_id, accepted)
    return Written(change_set_id=done.change_set_id, value=await read_server(session, server_id))
