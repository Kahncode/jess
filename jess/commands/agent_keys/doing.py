"""What an agent asks for with its key, the same by the API and by MCP: in its own transaction (`jess.db.agent`)."""

from datetime import timedelta
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agent_keys.asking import ask_about, ask_to_keep
from jess.commands.agent_keys.changing import AddForAgent, UpdateForAgent
from jess.commands.agent_keys.items import NewThing, ThingChanges, spaces_of
from jess.commands.agent_keys.working import LONGEST, Link, NoteWork, StopWork
from jess.commands.items.common import QuotesItemError
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Actor, Command, CommandError, Executed, execute
from jess.commands.series import clock
from jess.db.agent import Agent

_LONGEST_MIN = int(LONGEST / timedelta(minutes=1))


class Did(BaseModel):
    item_id: UUID
    # Its entry in Activity, where the user can undo it; null: it changed nothing
    change_set_id: UUID | None
    # What it did, in words; null for a key that may not read
    summary: str | None
    # It was added, and the user is asked whether to keep it
    waiting_for_yes: bool = False


class WorkingOn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    link: Link | None = Field(default=None, description="Where the work is, such as a pull request: an http(s) address")
    minutes: Annotated[int, Field(ge=1, le=_LONGEST_MIN)] = Field(
        default=60, description="For how long: say so again before it lapses, if the work goes on"
    )


class WhoAmI(BaseModel):
    """The key, as its agent may know it."""

    name: str
    can_read: bool
    can_add: bool
    can_update: bool
    # It may write to Jess, and get its answer
    can_talk: bool
    # Without it, what it adds waits for the user's yes
    trusted: bool
    # The names of the spaces it opens
    spaces: list[str]


class _RefusedError(CommandError):
    """In place of a refusal that quotes an item, for a key that may not read."""

    def __init__(self, code: str) -> None:
        super().__init__("Refused. This key may not read why")
        self.code = code  # pyright: ignore[reportAttributeAccessIssue] - the refusal's own


async def who_am_i(session: AsyncSession, agent: Agent) -> WhoAmI:
    names = list((await spaces_of(session, agent)).values())
    rights = {"can_read": agent.can_read, "can_add": agent.can_add, "can_update": agent.can_update}
    rights["can_talk"] = agent.can_talk
    return WhoAmI(name=agent.name, **rights, trusted=agent.trusted, spaces=names)


async def _run[T](session: AsyncSession, agent: Agent, command: Command[T]) -> Executed[T]:
    try:
        return await execute(session, command, actor=Actor.AGENT)
    except QuotesItemError as error:
        if agent.can_read:
            raise
        raise _RefusedError(error.code) from None


def _did(agent: Agent, item_id: UUID, done: Executed[Any], *, waiting: bool = False) -> Did:
    summary = done.summary if agent.can_read else None
    return Did(item_id=item_id, change_set_id=done.change_set_id, summary=summary, waiting_for_yes=waiting)


async def add(session: AsyncSession, agent: Agent, new: NewThing) -> Did:
    done = await _run(session, agent, await AddForAgent.of(session, agent, new))
    if not agent.trusted:
        await ask_to_keep(session, agent.key_id, done.value.space_id)
    return _did(agent, done.value.id, done, waiting=not agent.trusted)


async def change(session: AsyncSession, agent: Agent, item_id: UUID, changes: ThingChanges) -> Did:
    done = await _run(session, agent, UpdateForAgent(item_id=item_id, changes=changes))
    if changes.status is not None:
        # It may have opened again what waited for your yes, whichever key added it
        await ask_about(session, item_id)
    return _did(agent, item_id, done)


async def finish(session: AsyncSession, agent: Agent, item_id: UUID) -> Did:
    """Refused while something under it is open. Of one that repeats, today's."""
    return _did(agent, item_id, await _run(session, agent, Complete(item_id=item_id)))


async def work_on(session: AsyncSession, agent: Agent, item_id: UUID, on: WorkingOn) -> Did:
    until = clock.now() + timedelta(minutes=on.minutes)
    note = NoteWork(item_id=item_id, key_id=agent.key_id, link=on.link, until=until)
    return _did(agent, item_id, await _run(session, agent, note))


async def stop_work(session: AsyncSession, agent: Agent, item_id: UUID) -> Did:
    return _did(agent, item_id, await _run(session, agent, StopWork(item_id=item_id, key_id=agent.key_id)))
