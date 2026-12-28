"""
`GET /api/events`: the app's live stream (tech §1.16), Server-Sent Events over the event log (`jess.db.events`).

One stream per open app. It opens with `ready` (a new stream) or `reset` (the `Last-Event-ID` it came back with is no
longer in the log, or was never one: the app refetches everything), then sends `changed` with the tables each change
set wrote, in the log's order, and `notice` with a notification to show in the app, to the device it is for alone. Each message's id is the cursor the browser sends back when it reconnects, so a cut
connection loses nothing. Woken by the database (`LISTEN jess_events`), and every `HEARTBEAT_SECONDS` anyway. It needs
a session, like every route under /api, carries only its user's events, and ends when that session does.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any, LiteralString
from uuid import UUID

import psycopg
from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse

from jess.api.guard import USER_STATE
from jess.api.sessions import SESSION_COOKIE, current_session, signed_in_user
from jess.db.database import Database, libpq_url
from jess.db.events import NOTICES, Cursor, is_kept, notices_for, read_after, tail

router = APIRouter(prefix="/events", tags=["events"])

CHANNEL = "jess_events"
# The longest a stream sleeps: it then checks its session and the log, and keeps the connection open
HEARTBEAT_SECONDS = 15.0

type Wait = Callable[[float], Awaitable[None]]


@asynccontextmanager
async def listening(url: str, channel: LiteralString = CHANNEL) -> AsyncIterator[Wait]:
    """A wait that ends at the next notification on the channel, or after its timeout."""
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
        await connection.execute(f"LISTEN {channel}")

        async def wait(seconds: float) -> None:
            async for _ in connection.notifies(timeout=seconds, stop_after=1):
                pass

        yield wait


def message(kind: str, cursor: Cursor, data: dict[str, Any]) -> str:
    return f"event: {kind}\nid: {cursor}\ndata: {json.dumps(data)}\n\n"


async def _opening(database: Database, user_id: UUID, last_event_id: str | None) -> tuple[Cursor, str | None]:
    """Where the stream starts, and its first message: none when it picks up where the client left off."""
    async with database.transaction(user_id=user_id) as session:
        asked = Cursor.parse(last_event_id)
        if asked is not None and await is_kept(session, asked):
            return asked, None
        return await tail(session), "ready" if last_event_id is None else "reset"


async def stream_events(  # noqa: PLR0913 - what a stream needs
    database: Database,
    wait: Wait,
    *,
    user_id: UUID,
    token: str | None,
    last_event_id: str | None,
    heartbeat: float = HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    """The stream's messages, until the session ends."""
    cursor, opening = await _opening(database, user_id, last_event_id)
    if opening is not None:
        yield message(opening, cursor, {})
    while True:
        async with database.transaction(user_id=user_id) as session:
            if await signed_in_user(session, token) != user_id:
                return
            events = await read_after(session, cursor)
            device = await current_session(session, token)
            notices = await notices_for(session, device, [each for each in events or () if NOTICES in each.tables])
            if events is None:
                cursor = await tail(session)
        if events is None:
            yield message("reset", cursor, {})
        for event in events or ():
            cursor = event.cursor
            if NOTICES not in event.tables:
                yield message("changed", cursor, {"tables": event.tables})
                continue
            for notice in notices.get(event.cursor.tx, ()):
                yield message("notice", cursor, notice)
        if events == []:
            # A comment: keeps the connection open through proxies, and finds a client that left
            yield ":\n\n"
        await wait(heartbeat)


@router.get("", response_class=StreamingResponse, responses={200: {"content": {"text/event-stream": {}}}})
async def get_events(
    request: Request, last_event_id: Annotated[str | None, Header(max_length=100)] = None
) -> StreamingResponse:
    """
    The live stream: `ready` or `reset`, then `changed` with the tables each change wrote.

    `notice`: a notification to show here, as the app is in front on this device: its `id`, `title`, `body`, `opens`,
    and in `less` the notifications "Less of this" on it is said of.
    """
    database: Database = request.app.state.database
    url = libpq_url(request.app.state.settings.database.app_url())
    user_id: UUID = request.scope["state"][USER_STATE]
    token = request.cookies.get(SESSION_COOKIE)

    async def body() -> AsyncIterator[str]:
        # Listening first, so nothing written while the stream opens is missed
        async with listening(url) as wait:
            async for chunk in stream_events(database, wait, user_id=user_id, token=token, last_event_id=last_event_id):
                yield chunk

    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(body(), media_type="text/event-stream", headers=headers)
