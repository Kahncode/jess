"""What routes receive from FastAPI. Every route that reads or writes the database takes a `Session`."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.database import Database


async def _request_transaction(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.database
    async with database.transaction() as session:
        yield session


# One transaction per request. `scope="function"` ends it when the route returns, before the response is sent: the
# client never sees a success whose commit then failed. A route that raises, an HTTPException included, rolls it back.
Session = Annotated[AsyncSession, Depends(_request_transaction, scope="function")]
