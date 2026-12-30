"""
`/api/mcp`, for the servers that run in the sandbox (tech §5.2): what you paste, what runs, its keys and its hosts.

A configuration may hold keys, so it is posted as bytes, as a secret's value is: it is in no log and no idempotency key,
and the answer never says it back.
"""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.guard import USER_STATE, relayed
from jess.api.secrets import VALUE_BODY, SecureField, read_value
from jess.api.written import Written
from jess.commands.mcp.local.commands import AcceptVersion, Hosts, SetHosts
from jess.commands.mcp.local.configuration import NotAConfigurationError
from jess.commands.mcp.local.connecting import ReadConfiguration, connect, look_for_version, open_field
from jess.commands.mcp.managing import change
from jess.commands.mcp.views import ServerView, read_server
from jess.jobs import Work
from jess.library.bench import Bench
from shared.mcp_contract import Variable

router = APIRouter(prefix="/mcp", tags=["mcp"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such server in the sandbox, or no such key of it"},
    HTTPStatus.CONFLICT: {
        "description": "`not_accepted`: no version yet. `version_changed`: another was found since your look"
    },
    HTTPStatus.UNPROCESSABLE_CONTENT: {
        "description": "`not_a_configuration`, `host_refused`, or why its package can't be used"
    },
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault or the sandbox doesn't answer"},
}


class AcceptedVersion(BaseModel):
    # The digest of what you saw
    offered: str


class ServerHosts(BaseModel):
    hosts: Hosts


def bench_of(request: Request) -> Bench:
    """What the sandbox works with for you, who waits for it: it goes before background work."""
    state = request.app.state
    return Bench(Work(state.database, getattr(request.state, USER_STATE)), state.secrets, for_chat=True)


@router.post("/configurations", responses=_REFUSED, openapi_extra=VALUE_BODY)
@relayed
async def read_configuration(request: Request, space_id: Annotated[UUID, Query()]) -> ReadConfiguration:
    """
    Add the servers of a configuration other assistants take, the body as it is. Its keys go to the vault.

    Nothing runs yet: look for each one's version, then accept it. `refused` has those that can't run here, and why.
    """
    try:
        text = (await read_value(request)).decode()
    except UnicodeDecodeError:
        raise NotAConfigurationError from None
    bench = bench_of(request)
    async with bench.record.transaction() as session:
        return await connect(session, bench.client, space_id, text)


@router.post("/servers/{server_id}/version", responses=_REFUSED)
async def look_for(request: Request, server_id: UUID) -> Written[ServerView]:
    """Look for the newest version of its package that may be used. `local.offered` is what waits for your yes, if any."""
    bench = bench_of(request)
    await look_for_version(bench, server_id)
    async with bench.record.transaction() as session:
        return Written(change_set_id=None, value=await read_server(session, server_id))


@router.post("/servers/{server_id}/version/accept", responses=_REFUSED)
async def accept_version(
    request: Request, session: Session, server_id: UUID, body: AcceptedVersion
) -> Written[ServerView]:
    """Your yes to run it, as `offered` names what you saw."""
    accepted = AcceptVersion(server_id=server_id, offered=body.offered)
    done = await change(session, request.app.state.secrets, server_id, accepted)
    return Written(change_set_id=done.change_set_id, value=await read_server(session, server_id))


@router.put("/servers/{server_id}/hosts", responses=_REFUSED)
async def set_hosts(request: Request, session: Session, server_id: UUID, body: ServerHosts) -> Written[ServerView]:
    """All it may reach, and its keys with it."""
    done = await change(session, request.app.state.secrets, server_id, SetHosts(server_id=server_id, hosts=body.hosts))
    return Written(change_set_id=done.change_set_id, value=await read_server(session, server_id))


@router.post("/servers/{server_id}/keys/{variable}/fields", responses=_REFUSED)
async def open_key(
    request: Request, session: Session, server_id: UUID, variable: Annotated[Variable, Path()]
) -> SecureField:
    """A secure field for one of its keys, by the variable it is in."""
    return SecureField.of(await open_field(session, request.app.state.secrets, server_id, variable))
