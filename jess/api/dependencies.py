"""What routes receive from FastAPI. Every route that reads or writes the database takes a `Session`."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api.guard import AGENT_STATE
from jess.api.write_transaction import USER_STATE, WRITE_SESSION_STATE
from jess.db.agent import enter_as_agent
from jess.db.database import Database


async def _request_transaction(request: Request) -> AsyncIterator[AsyncSession]:
    state = request.scope.get("state", {})
    if (session := state.get(WRITE_SESSION_STATE)) is not None:
        # A write under /api: the guard opened its transaction, with its idempotency key (jess.api.guard)
        yield session
        return
    database: Database = request.app.state.database
    async with database.transaction(user_id=state.get(USER_STATE)) as session:
        if (agent := state.get(AGENT_STATE)) is not None:
            await enter_as_agent(session, agent)
        yield session


# One transaction per request, acting for the signed-in user under /api. `scope="function"` ends it when the route
# returns, before the response is sent: the client never sees a success whose commit then failed. A route that raises,
# an HTTPException included, rolls it back. A write under /api shares the guard's transaction, which ends the same way.
Session = Annotated[AsyncSession, Depends(_request_transaction, scope="function")]
