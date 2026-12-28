"""
"Less of this" (D154): that kind of card, routine or connection waits for your next check-in from now on.

Said on a notification, with undo, and listed until you ask to be told again. Not on what you gave a time: a reminder or
a check-in.
"""

import uuid
from datetime import datetime, timedelta
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.examples import example_question
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.runs.routines import label
from jess.db.connection_models import Connection
from jess.db.notification_models import LessOfThis, NotificationRow
from jess.db.user import require_user


class NotificationNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such notification")


class NotOfferedError(CommandError):
    code = "less_not_offered"

    def __init__(self) -> None:
        super().__init__("You gave this one its time: change it where you set it")


class LessNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("You are told of this already")


class LessView(BaseModel):
    id: UUID
    # `card:<kind>`, `routine:<name>` or `connection:<id>`
    sort: str
    # The routine or the account, or the title of the card you said it on
    name: str
    created_at: datetime


async def list_less(session: AsyncSession) -> list[LessView]:
    query = select(LessOfThis).order_by(LessOfThis.id.desc()).execution_options(populate_existing=True)
    return [LessView.model_validate(row, from_attributes=True) for row in (await session.execute(query)).scalars()]


async def _name(session: AsyncSession, sort: str, title: str) -> str:
    of, _, which = sort.partition(":")
    if of == "routine":
        return await label(session, which)
    if of == "connection":
        query = select(Connection.name).where(Connection.id == UUID(which))
        return (await session.execute(query)).scalar_one_or_none() or title
    return title


class SayLess(Command[None]):
    command = "notifications.less"
    only_yours = True
    notification_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(NotificationRow.sort, NotificationRow.title).where(NotificationRow.id == self.notification_id)
        if (found := (await session.execute(query)).one_or_none()) is None:
            raise NotificationNotFoundError
        sort, title = found
        if sort is None:
            raise NotOfferedError
        name = await _name(session, sort, title)
        there = select(LessOfThis.id).where(LessOfThis.sort == sort)
        if (await session.execute(there)).first() is None:
            ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
            await session.execute(insert(LessOfThis).values(**ids, sort=sort, name=name))
        return Done(f"This sort of thing waits for your check-in from now on: {name}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        asked = await example_question(session)
        by = await database_now(session) + timedelta(days=1)
        await execute(session, asked.model_copy(update={"decide_by": by}), actor=Actor.JESS)
        latest = select(NotificationRow.id).order_by(NotificationRow.id.desc()).limit(1)
        return cls(notification_id=(await session.execute(latest)).scalar_one())


class TellAgain(Command[None]):
    command = "notifications.tell_again"
    only_yours = True
    less_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        gone = delete(LessOfThis).where(LessOfThis.id == self.less_id).returning(LessOfThis.name)
        if (name := (await session.execute(gone)).scalar_one_or_none()) is None:
            raise LessNotFoundError
        return Done(f"I tell you of this again when it can't wait: {name}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await SayLess.example(session), actor=Actor.YOU)
        return cls(less_id=(await list_less(session))[0].id)
