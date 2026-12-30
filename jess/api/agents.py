"""`/api/agents`: the keys of your other agents, as you manage them (features §18b, tech §1.20). No key opens these."""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jess.api.agent_mcp import MCP_PATH
from jess.api.dependencies import Session
from jess.api.guard import shown_once
from jess.api.web_app import API_PREFIX
from jess.api.written import Written
from jess.commands import Actor, Command, execute
from jess.commands.agent_keys.keys import (
    AgentKeyChanges,
    ChangeAgentKey,
    MadeKey,
    MakeAgentKey,
    NewAgentKey,
    RemoveAgentKey,
    ReplaceAgentKey,
)
from jess.commands.agent_keys.views import AgentKeyPage, AgentKeyView, list_keys, read_key

router = APIRouter(prefix="/agents", tags=["agents"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such key, or no such space"},
    HTTPStatus.CONFLICT: {"description": "`ends_before_today`, or `shown_once`: this request made its key already"},
}


class ShownKey(BaseModel):
    """A new key, with its secret: shown once, and kept nowhere."""

    key: AgentKeyView
    secret: str
    # Where the agent finds Jess: by MCP, and by the API
    mcp_address: str
    api_address: str


async def _show(request: Request, session: Session, command: Command[MadeKey]) -> Written[ShownKey]:
    done = await execute(session, command, actor=Actor.YOU)
    origin = request.app.state.settings.web.origin()
    addresses = {"mcp_address": f"{origin}{MCP_PATH}", "api_address": f"{origin}{API_PREFIX}/agent"}
    return Written.of(done).showing(ShownKey(key=done.value.key, secret=done.value.secret, **addresses))


@router.get("")
async def get_keys(session: Session) -> list[AgentKeyView]:
    """Every key, the oldest first, never with its secret."""
    return await list_keys(session)


@router.post("", responses=_REFUSED)
@shown_once
async def make_key(request: Request, session: Session, body: NewAgentKey) -> Written[ShownKey]:
    """Its secret is in this answer alone."""
    return await _show(request, session, MakeAgentKey(**body.model_dump()))


@router.get("/{key_id}", responses=_REFUSED)
async def get_key(session: Session, key_id: UUID) -> AgentKeyPage:
    """One key, with what its agent did lately."""
    return await read_key(session, key_id)


@router.patch("/{key_id}", responses=_REFUSED)
async def change_key(session: Session, key_id: UUID, body: AgentKeyChanges) -> Written[AgentKeyView]:
    changed = ChangeAgentKey(key_id=key_id, **body.model_dump(exclude_unset=True))
    return Written.of(await execute(session, changed, actor=Actor.YOU))


@router.post("/{key_id}/replace", responses=_REFUSED)
@shown_once
async def replace_key(request: Request, session: Session, key_id: UUID) -> Written[ShownKey]:
    """A new secret, in this answer alone. The one before opens nothing from now on."""
    return await _show(request, session, ReplaceAgentKey(key_id=key_id))


@router.delete("/{key_id}", responses=_REFUSED)
async def remove_key(session: Session, key_id: UUID) -> Written[None]:
    """It opens nothing from now on. It can't be undone."""
    return Written.of(await execute(session, RemoveAgentKey(key_id=key_id), actor=Actor.YOU))
