"""
`/api/agent`: what a key opens to another agent of yours (tech §1.20), and to it alone: a session opens none of it.

The same as the tools of `/mcp` (`jess.api.agent_mcp`), documented apart from Jess's own routes: `openapi.json` here.
"""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from jess.api.dependencies import Session
from jess.api.guard import AGENT_STATE, USER_STATE, agents_right, answers_later, open_to_agents, refusal
from jess.api.web_app import API_PREFIX
from jess.chat.agents import AnswerToAgent, SaidToJess, answer_when_ready, say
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
from jess.commands.layer import CommandError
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
    "Tasks, projects and goals, and Jess itself, for another agent of the user's. Send the key as `Authorization: Bearer <key>`, and with"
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
async def get_schema(request: Request, agent: Asking) -> dict[str, Any]:
    return agent_schema(request.app.version, agent)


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


async def _answered(request: Request, response: bytes) -> Response:
    """Once Jess answered, or that it is still working: read again, so the same request sent twice gets the same answer."""
    message_id = AnswerToAgent.model_validate_json(response).message_id
    try:
        found = await _wait(request, message_id)
    except CommandError as error:
        return refusal(HTTPStatus(error.status), error.code, str(error))
    return JSONResponse(found.model_dump(mode="json"))


async def _wait(request: Request, message_id: UUID) -> AnswerToAgent:
    state, app = request.scope["state"], request.app.state
    within = app.settings.agents.answer_within_seconds
    return await answer_when_ready(
        app.database, app.turns, state[USER_STATE], state[AGENT_STATE], message_id, within=within
    )


@router.post("/messages", responses=_REFUSED)
@open_to_agents("talk")
@answers_later(_answered)
async def say_to_jess(request: Request, session: Session, agent: Asking, body: SaidToJess) -> AnswerToAgent:
    """
    Ask Jess something, or give it work, in a new chat or one of this key's own.

    It waits for the answer for a while. While `state` is `working` or `waiting_for_user`, ask again with `message_id`.
    What would reach someone waits for the user's yes: `asked` says so, and what came of it when asked again. 409
    `over_limit`: this key's limit a month, or the user's for everything, is used up.
    """
    found, run_id = await say(session, agent, body)
    await request.app.state.turns.start_after(session, run_id)
    return found


@router.get("/messages/{message_id}", responses=_REFUSED)
@open_to_agents("talk")
async def get_answer(request: Request, message_id: UUID) -> AnswerToAgent:
    """The answer to a message, once there is one. It waits for a while too."""
    return await _wait(request, message_id)


def agent_schema(version: str, agent: Agent) -> dict[str, Any]:
    """The OpenAPI schema of these routes alone, without those a key that may not talk to Jess doesn't have."""
    routes = [
        each
        for each in router.routes
        if agent.can_talk or not isinstance(each, APIRoute) or agents_right(each.endpoint) != "talk"
    ]
    return get_openapi(
        title="Jess, for other agents",
        version=version,
        description=_ABOUT,
        routes=routes,
        servers=[{"url": API_PREFIX}],
    )
