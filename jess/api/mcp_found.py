"""
`/api/mcp/found`: what you ask to connect, what Jess found of it, and your yes (features §18b, tech §5.2).

What you type is a name, an address, or what you want done. A configuration of another assistant may hold keys, so it
goes to `POST /api/mcp/configurations` instead: here it is refused, and nothing of it is kept.
"""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.agents.finding_connections import connect_found, look_for
from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.written import Written
from jess.commands.keys import KeyInAnswerError
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mcp.finding.pasted import take_configurations
from jess.commands.mcp.finding.rows import FoundView, read_found
from jess.commands.mcp.searching import SearchWith
from jess.commands.mcp.views import ServerView, list_servers, read_server
from jess.parsing.keys import find_keys
from shared.mcp_contract import WebWay

router = APIRouter(prefix="/mcp", tags=["mcp"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such finding, tool or space"},
    HTTPStatus.CONFLICT: {"description": "`nothing_found`: there is nothing to connect, or it is connected already"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {
        "description": "`is_a_configuration`: send it to `/api/mcp/configurations`. `key_in_answer`: it holds a key"
    },
}


class IsAConfigurationError(CommandError):
    status = 422
    code = "is_a_configuration"

    def __init__(self) -> None:
        super().__init__("This is a configuration, which may hold keys. I kept nothing of it")


class Wanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # A name, an address, or what it should do
    asked: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000, pattern=r"^[^\x00]*$")
    ]


class Yes(BaseModel):
    model_config = ConfigDict(extra="forbid")
    space_id: UUID
    # Only you write in it: what it answers isn't someone else's words
    only_you_write: bool = False
    # Another way to sign in than the best. None: that one
    way: WebWay | None = None


class SearchTools(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Empty: Jess searches by itself again
    tool_ids: tuple[UUID, ...]


@router.post("/found", responses=_REFUSED)
@unlogged
async def look(session: Session, body: Wanted) -> FoundView:
    """Look up how it connects. `state` says when it was found, and `found` is what waits for your yes."""
    if take_configurations(body.asked).servers:
        raise IsAConfigurationError
    if find_keys(body.asked):
        raise KeyInAnswerError
    return await read_found(session, await look_for(session, body.asked))


@router.get("/found/{found_id}", responses=_REFUSED)
async def get_found(session: Session, found_id: UUID) -> FoundView:
    return await read_found(session, found_id)


@router.post("/found/{found_id}/connect", responses=_REFUSED)
async def connect(request: Request, session: Session, found_id: UUID, body: Yes) -> Written[ServerView]:
    """Your yes: a connection, which then signs in, takes its key or is accepted as any other is."""
    client = request.app.state.secrets
    server_id = await connect_found(session, client, found_id, **body.model_dump())
    return Written(change_set_id=None, value=await read_server(session, server_id))


@router.put("/search", responses=_REFUSED)
async def search_with(session: Session, body: SearchTools) -> Written[list[ServerView]]:
    """The tools that search the web in Jess's place, each one that only reads."""
    done = await execute(session, SearchWith(tool_ids=body.tool_ids), actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, value=await list_servers(session))
