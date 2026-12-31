"""Telling you when something happens on the web, or in a service you connected (features §17, tech §3.3)."""

from datetime import datetime
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.watch_state import WatchState
from jess.commands.layer import CommandError
from jess.commands.mcp.apis.asking import check_arguments
from jess.commands.watching.commands import HOURLY, RAREST, SOONEST, AddWatch, Says
from jess.commands.watching.reading import Target
from jess.commands.watching.writing import Asked, write_watch
from jess.db.item_models import Item
from jess.db.time_models import Run
from jess.outside.sources import Whose, declare
from jess.tools.registry import CHAT_ONLY, Call, Result, tool
from jess.tools.services import service_tools
from jess.web.addresses import NotGivenError, checked, spellings


class Wanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # What the user waits for, as it follows "when": "the ski pass goes on sale"
    says: Says
    # The page that says it, copied whole from the user's words or from what you read
    address: Annotated[str, Field(max_length=2_000)] | None = None
    # Or one of the tools of a connected service that only read, by its name, with its arguments
    tool: str | None = None
    arguments: dict[str, Any] = {}
    # How often to look. An hour suits most things
    every_min: Annotated[int, Field(ge=SOONEST, le=RAREST)] = HOURLY
    # Tell them then, even if it hasn't happened. Only when they said until when
    deadline: AwareDatetime | None = None
    # The item it is for, or, when there is none, the space a new follow-up goes in
    item_id: UUID | None = None
    space_id: UUID | None = None

    @model_validator(mode="after")
    def _one_of_each(self) -> Self:
        if (self.address is None) == (self.tool is None):
            msg = "Give an address, or a tool of a service"
            raise ValueError(msg)
        if (self.item_id is None) == (self.space_id is None):
            msg = "Give the item it is for, or the space of a new follow-up"
            raise ValueError(msg)
        return self


class Watching(BaseModel):
    """`happened_already`: nothing was set, as it has happened: say so."""

    # The page, or the service's name
    address: str
    happened_already: bool
    sees_today: str
    item_id: UUID | None = None
    looks_every_min: int | None = None
    until: datetime | None = None


declare(Watching, Whose.WEB, "address")


class NotAReadError(CommandError):
    code = "not_a_read"

    def __init__(self) -> None:
        super().__init__("Only a tool of a connected service that reads, and that you have here, can be looked at")


@tool(
    "tell_me_when",
    "Watch a page of the web, or what a tool of a connected service reads, and tell the user once something happens there."
    " First find the page that says it, with web_research. What you get back is what it sees today and how often it"
    " looks: tell the user both. For an email, an event or another task, a reminder does it.",
    Wanted,
    answers=Watching,
    given_to=CHAT_ONLY,
    commands=(AddWatch,),
)
async def tell_me_when(call: Call, wanted: Wanted) -> Result:
    target = await _target(call, wanted)
    async with call.transaction() as session:
        space_id, tainted = await _about(session, call, wanted)
    written = await write_watch(call.held, Asked(wanted.says, target, space_id))
    state = WatchState(sees=written.seen.sees, keep=written.seen.keep, lands=written.read.lands)
    if written.happened:
        found = Watching(address=written.read.name, happened_already=True, sees_today=state.sees)
        return Result(f"It has happened already: {wanted.says}", found)
    done = await call.execute(
        AddWatch(
            says=wanted.says,
            script=written.script,
            page=target.page,
            tool_id=target.tool_id,
            arguments=target.arguments,
            every_min=wanted.every_min,
            deadline=wanted.deadline,
            state=state,
            item_id=wanted.item_id,
            space_id=wanted.space_id,
            tainted=tainted,
        )
    )
    watching = Watching(
        address=written.read.name,
        happened_already=False,
        sees_today=state.sees,
        item_id=done.value.item_id,
        looks_every_min=wanted.every_min,
        until=wanted.deadline,
    )
    return Result(done.summary or "", watching)


async def _about(session: AsyncSession, call: Call, wanted: Wanted) -> tuple[UUID | None, bool]:
    space_id = wanted.space_id
    if wanted.item_id is not None:
        space_id = (await session.execute(select(Item.space_id).where(Item.id == wanted.item_id))).scalar_one_or_none()
    return space_id, (await session.execute(select(Run.tainted).where(Run.id == call.held.id))).scalar_one()


async def _target(call: Call, wanted: Wanted) -> Target:
    """An address the user gave, or one that was read for this chat: never one that someone else's words made up."""
    from jess.agents.researcher import may_open  # noqa: PLC0415 - the loop of agents runs these tools

    if wanted.address is not None:
        asked = set(spellings(wanted.address.strip()))
        async with call.transaction() as session:
            if not await may_open(session, call.held, asked):
                raise NotGivenError
        return Target(page=checked(wanted.address.strip()).address)
    found = next((each.usable for each in await service_tools(call.held) if each.name == wanted.tool), None)
    if found is None or found.pin.acts:
        raise NotAReadError
    check_arguments(found.pin, wanted.arguments)
    return Target(tool_id=found.tool_id, arguments=wanted.arguments)
