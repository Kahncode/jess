"""
`/api/mcp/apis`: connecting an API from its description (features §18b, tech §5.8).

From your yes on it is a server like any other: its key, its try, its tools and its removal are those of `jess.api.mcp`.
"""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from jess.agents.describing_apis import add_api, start_reading
from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands.mcp.apis.commands import AcceptApi, AddApi
from jess.commands.mcp.apis.openapi import LONGEST_FILE
from jess.commands.mcp.commands import ServerName
from jess.commands.mcp.managing import change
from jess.commands.mcp.views import ServerView, read_server
from shared.api_contract import ApiKey
from shared.mcp_contract import Address

router = APIRouter(prefix="/mcp/apis", tags=["mcp"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such API or space"},
    HTTPStatus.CONFLICT: {
        "description": "`api_changed`: it was read again since your look. `api_accepted`: it is connected already"
    },
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`not_an_api`: why its description can't be used, in `detail`"},
}


class NewApi(BaseModel):
    name: ServerName
    space_id: UUID
    # One of the two: where its OpenAPI file or its documentation is, or the file itself
    address: Address | None = None
    description: Annotated[str, Field(max_length=LONGEST_FILE)] | None = None


class AcceptedApi(BaseModel):
    # The digest of what you saw
    offered: str
    # Where its key goes, when the description doesn't say it or is wrong
    key: ApiKey | None = None


@router.post("", responses=_REFUSED)
async def add(request: Request, session: Session, body: NewApi) -> Written[ServerView]:
    """Add one to connect. `api.state` says when what it can do was read, and `api.offered` is what waits for your yes."""
    added = AddApi(name=body.name, space_id=body.space_id, address=body.address)
    server_id = await add_api(session, request.app.state.secrets, added, body.description)
    return Written(change_set_id=None, value=await read_server(session, server_id))


@router.post("/{server_id}/read", responses=_REFUSED)
async def read_again(session: Session, server_id: UUID) -> Written[ServerView]:
    """Read its address again, as when it didn't answer. Until you accepted it."""
    await start_reading(session, server_id)
    return Written(change_set_id=None, value=await read_server(session, server_id))


@router.post("/{server_id}/accept", responses=_REFUSED)
async def accept(request: Request, session: Session, server_id: UUID, body: AcceptedApi) -> Written[ServerView]:
    """Your yes to its hosts and operations, as `offered` names what you saw. Its key can be given from then on."""
    accepted = AcceptApi(server_id=server_id, offered=body.offered, key=body.key)
    done = await change(session, request.app.state.secrets, server_id, accepted)
    return Written(change_set_id=done.change_set_id, value=await read_server(session, server_id))
