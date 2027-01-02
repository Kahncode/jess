"""
"Less of this" (D154): that kind of card, routine or connection waits for your next check-in from now on.

Said on a notification, with undo, and listed until you ask to be told again. Not on what you gave a time: a reminder or
a check-in.
"""

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.decisions.examples import example_question
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.notifications.moments import read_moment
from jess.commands.notifications.words import from_now_on
from jess.commands.runs.routines import label
from jess.commands.series import clock
from jess.db.connection_models import Connection
from jess.db.notification_models import LessOfThis, NotificationRow
from jess.db.user import require_user

# As many as one notification names, when several things come at once
MOST_TOGETHER = 20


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
    # `card:<kind>`, `routine:<name>`, `connection:<id>` or `together`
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
    return "Tasks we do together" if of == "together" else title


class SayLess(Command[str]):
    """Of what a notification told you, all of it when it was several things. Its value: what you are told then."""

    command = "notifications.less"
    only_yours = True
    notification_ids: Annotated[tuple[UUID, ...], Field(min_length=1, max_length=MOST_TOGETHER)]

    async def apply(self, session: AsyncSession) -> Done[str]:
        query = select(NotificationRow.sort, NotificationRow.title).where(NotificationRow.id.in_(self.notification_ids))
        if not (found := (await session.execute(query.order_by(NotificationRow.id))).all()):
            raise NotificationNotFoundError
        if not (sorts := {sort: title for sort, title in found if sort is not None}):
            raise NotOfferedError
        names = {sort: await _name(session, sort, title) for sort, title in sorts.items()}
        there = set((await session.execute(select(LessOfThis.sort).where(LessOfThis.sort.in_(names)))).scalars())
        for sort in names.keys() - there:
            ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
            await session.execute(insert(LessOfThis).values(**ids, sort=sort, name=names[sort]))
        now = clock.now()
        moment, zone = await read_moment(session, now), await zone_or_utc(session)
        said = from_now_on(len(names), moment.next_check_in, now, zone)
        return Done(f"This sort of thing waits for your check-in from now on: {', '.join(names.values())}", said)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        asked = await example_question(session)
        by = await database_now(session) + timedelta(days=1)
        await execute(session, asked.model_copy(update={"decide_by": by}), actor=Actor.JESS)
        latest = select(NotificationRow.id).order_by(NotificationRow.id.desc()).limit(1)
        return cls(notification_ids=((await session.execute(latest)).scalar_one(),))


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
