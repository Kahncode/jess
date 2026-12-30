"""
`/api/agent`: what a key opens to another agent of yours (tech §1.20), and to it alone: a session opens none of it.

The same as the tools of `/mcp` (`jess.api.agent_mcp`), documented apart from Jess's own routes: `openapi.json` here.
"""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.openapi.utils import get_openapi

from jess.api.dependencies import Session
from jess.api.guard import AGENT_STATE, open_to_agents
from jess.api.web_app import API_PREFIX
from jess.commands.agent_keys import doing
from jess.commands.agent_keys.doing import Did, WhoAmI, WorkingOn
from jess.commands.agent_keys.items import (
    NewThing,
    ThingChanges,
    ThingsFound,
    ThingsWanted,
    WholeThing,
    find_things,
    read_thing,
)
from jess.db.agent import Agent

router = APIRouter(prefix="/agent", tags=["agent"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.UNAUTHORIZED: {"description": "`no_key`: the key was removed, replaced or ended"},
    HTTPStatus.FORBIDDEN: {"description": "`not_for_agents`: the key doesn't have this right"},
    HTTPStatus.NOT_FOUND: {"description": "Nothing of that id, or no space of that name, that this key opens"},
    HTTPStatus.CONFLICT: {"description": "Refused: `error` and `detail` say why"},
    HTTPStatus.TOO_MANY_REQUESTS: {"description": "Too many requests: wait for `Retry-After` seconds"},
}
_ABOUT = (
    "Tasks, projects and goals, for another agent of the user's. Send the key as `Authorization: Bearer <key>`, and with"
    " each write an `Idempotency-Key` header: a new one for each change, the same one to send it again."
)


def _agent(request: Request) -> Agent:
    return request.scope["state"][AGENT_STATE]


Asking = Annotated[Agent, Depends(_agent)]


@router.get("", responses=_REFUSED)
@open_to_agents("any")
async def get_key(session: Session, agent: Asking) -> WhoAmI:
    """What this key may do, and in which spaces."""
    return await doing.who_am_i(session, agent)


@router.get("/openapi.json", include_in_schema=False)
@open_to_agents("any")
async def get_schema(request: Request) -> dict[str, Any]:
    return agent_schema(request.app.version)


@router.get("/items", responses=_REFUSED)
@open_to_agents("read")
async def find(session: Session, agent: Asking, wanted: Annotated[ThingsWanted, Query()]) -> ThingsFound:
    """Tasks, projects and goals, the oldest first."""
    return await find_things(session, agent, wanted)


@router.post("/items", responses=_REFUSED)
@open_to_agents("add")
async def add(session: Session, agent: Asking, body: NewThing) -> Did:
    """Add one. It waits for the user's yes, unless they trust the key."""
    return await doing.add(session, agent, body)


@router.get("/items/{item_id}", responses=_REFUSED)
@open_to_agents("read")
async def read(session: Session, agent: Asking, item_id: UUID) -> WholeThing:
    """One whole: its notes, what is under it, and what must be done before and after it."""
    return await read_thing(session, agent, item_id)


@router.patch("/items/{item_id}", responses=_REFUSED)
@open_to_agents("update")
async def change(session: Session, agent: Asking, item_id: UUID, body: ThingChanges) -> Did:
    """Change what is given; the rest stays. 409 `body_changed` when the notes changed since `notes_version`."""
    return await doing.change(session, agent, item_id, body)


@router.post("/items/{item_id}/done", responses=_REFUSED)
@open_to_agents("update")
async def finish(session: Session, agent: Asking, item_id: UUID) -> Did:
    """Mark it done. 409 `open_items` while something under it is open. Of one that repeats, its current time."""
    return await doing.finish(session, agent, item_id)


@router.put("/items/{item_id}/working", responses=_REFUSED)
@open_to_agents("update")
async def work_on(session: Session, agent: Asking, item_id: UUID, body: WorkingOn) -> Did:
    """Say that you are working on it, until it lapses. 409 `agent_at_work` when another agent is."""
    return await doing.work_on(session, agent, item_id, body)


@router.delete("/items/{item_id}/working", responses=_REFUSED)
@open_to_agents("update")
async def stop_work(session: Session, agent: Asking, item_id: UUID) -> Did:
    """You no longer work on it."""
    return await doing.stop_work(session, agent, item_id)


def agent_schema(version: str) -> dict[str, Any]:
    """The OpenAPI schema of these routes alone."""
    return get_openapi(
        title="Jess, for other agents",
        version=version,
        description=_ABOUT,
        routes=router.routes,
        servers=[{"url": API_PREFIX}],
    )
