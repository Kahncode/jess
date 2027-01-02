"""The live stream (tech §1.16): changes from any writer arrive, a reconnect replays them, and it ends with its session."""

import asyncio
from collections.abc import AsyncIterator, MutableMapping
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any
from uuid import UUID

from httpx2 import ASGITransport, AsyncClient

from jess.api.events import LiveStream, listening, stream_events
from jess.api.main import create_app
from jess.api.sessions import current_session, end_session
from jess.commands import Actor, execute
from jess.commands.costs.ledger import Purpose, Reserved, Used, reserve, settle
from jess.commands.models.roles import Role
from jess.commands.push.devices import say_in_front
from jess.commands.spaces import CreateSpace
from jess.db.access_tables import SignInSession
from jess.db.database import Database, libpq_url
from jess.settings import JessSettings
from tests.conftest import ADDRESS, signed_in_token
from tests.fake_openrouter import picked

# Long: a test never waits for it, only for the database's notification
HEARTBEAT = 30.0
WAIT = 10.0


@asynccontextmanager
async def stream(
    settings: JessSettings, database: Database, user_id: UUID, token: str, last_event_id: str | None = None
) -> AsyncIterator[AsyncIterator[str]]:
    async with listening(libpq_url(settings.database.app_url())) as wait:
        messages = stream_events(
            database, wait, user_id=user_id, token=token, last_event_id=last_event_id, heartbeat=HEARTBEAT
        )
        yield messages
        await messages.aclose()  # pyright: ignore[reportAttributeAccessIssue]


async def next_message(messages: AsyncIterator[str]) -> dict[str, str]:
    """The next message but keep-alives, as `{"event", "id", "data"}`."""
    while (text := await asyncio.wait_for(anext(messages), WAIT)) == ":\n\n":
        pass
    return dict(line.split(": ", 1) for line in text.strip().splitlines())


async def new_token(database: Database, user_id: UUID) -> str:
    async with database.transaction(user_id=user_id) as session:
        return await signed_in_token(session)


async def test_a_change_from_another_writer_arrives_and_a_reconnect_replays_it(
    settings: JessSettings, database: Database, user_id: UUID
) -> None:
    token = await new_token(database, user_id)
    async with database.transaction(user_id=user_id) as session:
        await execute(session, CreateSpace(name="Home"), actor=Actor.YOU)
    async with stream(settings, database, user_id, token) as messages:
        opened = await next_message(messages)
        # Written outside the API, in a transaction of its own, as the worker writes
        async with database.transaction(user_id=user_id) as session:
            await execute(session, CreateSpace(name="Work"), actor=Actor.JESS)
        changed = await next_message(messages)

    assert opened["event"] == "ready"
    assert changed | {"id": ""} == {"event": "changed", "id": "", "data": '{"tables": ["change_sets", "spaces"]}'}

    # The connection was cut after the opening: the browser comes back with its id and gets what it missed
    async with stream(settings, database, user_id, token, last_event_id=opened["id"]) as messages:
        assert await next_message(messages) == changed
    # An id the log no longer holds: everything is refetched
    async with stream(settings, database, user_id, token, last_event_id="1:" + str(UUID(int=1))) as messages:
        assert (await next_message(messages))["event"] == "reset"


async def test_a_call_that_was_paid_for_arrives(settings: JessSettings, database: Database, user_id: UUID) -> None:
    token = await new_token(database, user_id)
    async with stream(settings, database, user_id, token) as messages:
        assert (await next_message(messages))["event"] == "ready"
        # No command writes the ledger, so no change set tells the open apps
        async with database.transaction(user_id=user_id) as session:
            entry = await reserve(session, Purpose(Role.CHAT), picked("cedar/large"), Decimal(1), typed=True)
            assert isinstance(entry, Reserved)
            await settle(session, entry.entry_id, Used(Decimal(1)))
        assert (await next_message(messages))["data"] == '{"tables": ["cost_entries"]}'


async def test_the_stream_ends_with_its_session(settings: JessSettings, database: Database, user_id: UUID) -> None:
    token = await new_token(database, user_id)
    async with stream(settings, database, user_id, token) as messages:
        assert (await next_message(messages))["event"] == "ready"
        async with database.transaction(user_id=user_id) as session:
            await end_session(session, token)

        async def rest() -> list[str]:
            return [message async for message in messages if message != ":\n\n"]

        assert await asyncio.wait_for(rest(), WAIT) == []


async def test_the_stream_needs_a_session(settings: JessSettings) -> None:
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ADDRESS) as client:
        assert (await client.get("/api/events")).status_code == 401
    await app.state.database.close()


async def test_the_app_is_not_in_front_once_its_last_stream_is_gone(database: Database, user_id: UUID) -> None:
    """A browser that closes the page may not say it: what comes next would show nowhere."""
    token = await new_token(database, user_id)
    async with database.transaction(user_id=user_id) as session:
        device = await current_session(session, token)
        assert device is not None
        await say_in_front(session, device, in_front=True)

    async def in_front() -> bool:
        async with database.transaction(user_id=user_id) as session:
            return (await session.get_one(SignInSession, device)).in_front_until is not None

    async def opened() -> asyncio.Task[None]:
        started = asyncio.Event()

        async def body() -> AsyncIterator[str]:
            started.set()
            await asyncio.Event().wait()
            yield ""

        async def receive() -> dict[str, str]:
            await asyncio.Event().wait()
            return {}

        async def send(_: MutableMapping[str, Any]) -> None:
            pass

        live = LiveStream(body(), database, user_id, token)
        task = asyncio.create_task(live({"type": "http"}, receive, send))
        await asyncio.wait_for(started.wait(), WAIT)
        return task

    one, two = await opened(), await opened()
    one.cancel()
    await asyncio.wait([one])
    assert await in_front()
    two.cancel()
    await asyncio.wait([two])
    assert not await in_front()
