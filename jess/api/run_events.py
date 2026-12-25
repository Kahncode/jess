"""
`GET /api/runs/{run_id}/events`: what a run does, as it does it (tech §1.16), Server-Sent Events over `run_events`.

Every event of the run, from its first or after the `Last-Event-ID` a client came back with, then each new one: a cut
connection loses nothing, and the run goes on without anyone. The last message is `end`, with how the run ended.
"""

import json
from collections.abc import AsyncIterator
from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from jess.api.dependencies import Session
from jess.api.events import HEARTBEAT_SECONDS, Wait, listening
from jess.api.guard import USER_STATE, unlogged
from jess.api.sessions import SESSION_COOKIE, signed_in_user
from jess.commands.runs.stopping import RunNotFoundError
from jess.db.database import Database, libpq_url
from jess.db.run_models import RunEvent
from jess.db.time_models import Run

router = APIRouter(prefix="/runs", tags=["runs"])
CHANNEL = "jess_run_events"


async def follow_run(  # noqa: PLR0913 - what a stream needs
    database: Database, wait: Wait, *, user_id: UUID, token: str | None, run_id: UUID, after: int
) -> AsyncIterator[str]:
    """The run's events after that number, until it ends, or the session does."""
    while True:
        async with database.transaction(user_id=user_id) as session:
            if await signed_in_user(session, token) != user_id:
                return
            # First: whatever is written before it ends is then read
            status = (await session.execute(select(Run.status).where(Run.id == run_id))).scalar_one()
            query = select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.seq > after).order_by(RunEvent.seq)
            events = (await session.execute(query)).scalars().all()
        for event in events:
            after = event.seq
            yield f"event: {event.kind}\nid: {event.seq}\ndata: {json.dumps(event.data)}\n\n"
        if status != "running":
            yield f"event: end\ndata: {json.dumps({'status': status})}\n\n"
            return
        if not events:
            # A comment: keeps the connection open through proxies, and finds a client that left
            yield ":\n\n"
        await wait(HEARTBEAT_SECONDS)


@router.get(
    "/{run_id}/events",
    response_class=StreamingResponse,
    responses={
        HTTPStatus.OK: {"content": {"text/event-stream": {}}},
        HTTPStatus.NOT_FOUND: {"description": "No such run"},
    },
)
@unlogged
async def get_run_events(
    request: Request, session: Session, run_id: UUID, last_event_id: Annotated[str | None, Header(max_length=20)] = None
) -> StreamingResponse:
    """`status`, `tokens`, `restart` (the reply so far, in place of all before), `tool_call`, `question`, `read`, `end`."""
    if (await session.execute(select(Run.id).where(Run.id == run_id))).first() is None:
        raise RunNotFoundError
    database: Database = request.app.state.database
    url = libpq_url(request.app.state.settings.database.app_url())
    user_id: UUID = request.scope["state"][USER_STATE]
    token = request.cookies.get(SESSION_COOKIE)
    after = int(last_event_id) if last_event_id and last_event_id.isdecimal() else 0

    async def body() -> AsyncIterator[str]:
        # Listening first, so nothing written while the stream opens is missed
        async with listening(url, CHANNEL) as wait:
            async for chunk in follow_run(database, wait, user_id=user_id, token=token, run_id=run_id, after=after):
                yield chunk

    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(body(), media_type="text/event-stream", headers=headers)
