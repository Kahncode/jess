"""
Finding what to connect, and showing it (tech §5.2; features §18b): neither connects anything.

The user says yes on the card, in the app. No key and no sign-in goes anywhere before.
"""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.mcp.finding.found import Found
from jess.commands.mcp.finding.rows import FoundState, add_found, propose_found
from jess.outside.sources import Whose, declare
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool
from jess.tools.services import space_of_run


class FindConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Its name, its address, or what it should do
    wanted: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000)]


class ConnectionOption(BaseModel):
    """One way to connect it. Nothing is connected yet."""

    id: UUID
    name: str
    why: str
    # The page that says how it connects. Empty: the user gave the address
    address: str
    connects_to: str
    signs_in: bool
    # What its card warns of
    from_another_site: bool
    very_new: bool
    gateway: bool


class ConnectionOptions(BaseModel):
    options: list[ConnectionOption]
    # Why others, or all, were left out
    left_out: list[str]


class ProposeConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Of an option of connections_find
    id: UUID


class ConnectionProposed(BaseModel):
    decision_id: UUID
    next: str = "The card shows what was found. Nothing is connected until the user says yes there"


declare(ConnectionOption, Whose.WEB, "address")
declare(ConnectionOptions, Whose.OUTSIDE)
declare(ConnectionProposed, Whose.YOURS)


@tool(
    "connections_find",
    "Find how an app or a service connects to you, from its own pages: by its name, its address, or what it should do, to"
    " compare what there is. It connects nothing. Read the skill `connect` first.",
    FindConnection,
    answers=ConnectionOptions,
    given_to=NOT_SUB_RUNS,
)
async def find(call: Call, wanted: FindConnection) -> Result:
    from jess.agents.finding_connections import found_for  # noqa: PLC0415 - the loop of agents runs these tools

    kept = await found_for(call.held, wanted.wanted, call.clock)
    options = list[ConnectionOption]()
    async with call.transaction() as session:
        values = {"state": FoundState.FOUND.value, "run_id": call.held.id}
        values |= {"space_id": await space_of_run(session, call.held.id), "chat_id": call.held.about_chat_id}
        for each in kept.options:
            found_id = await add_found(session, wanted.wanted, **values, found=each.model_dump(mode="json"))
            options.append(_option(found_id, each))
    said = f"Found {len(options)} to connect" if options else "Found nothing to connect"
    return Result(said, ConnectionOptions(options=options, left_out=kept.refused))


@tool(
    "connections_propose",
    "Show the user a connection that connections_find found, on a card: they say yes there, and sign in. Once for each,"
    " and never again after a no unless they ask.",
    ProposeConnection,
    answers=ConnectionProposed,
    given_to=NOT_SUB_RUNS,
    commands=(RaiseDecision,),
)
async def propose(call: Call, wanted: ProposeConnection) -> Result:
    held = call.held
    async with call.transaction() as session:
        # Only you, in a chat, can want one again that you closed
        card = await propose_found(
            session, wanted.id, again=held.chat_id is not None, chat_id=held.about_chat_id, item_id=held.item_id
        )
    return Result(f"Asked: {card.payload.title}", ConnectionProposed(decision_id=card.id), card.id)


def _option(found_id: UUID, found: Found) -> ConnectionOption:
    return ConnectionOption(
        id=found_id,
        name=found.name,
        why=found.why,
        address=found.page or "",
        connects_to=found.address or (found.package.name if found.package else ""),
        signs_in=bool(found.ways) and found.ways[0] in ("registration", "app"),
        from_another_site=bool(found.other_domains),
        very_new=bool(found.new_domains),
        gateway=found.gateway,
    )
