"""Whether going out from home is turned on, and by which computer. Only its passed test turns it on (`jess.web.home`)."""

from datetime import datetime
from ipaddress import IPv4Address
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, CommandError, record_entry
from jess.commands.secrets.client import SecretsClient
from jess.db.home_models import HomeRoute
from jess.db.pause import refuse_while_read_only
from jess.db.user import require_user
from shared.home_contract import HomeComputer, HomeExit, JoinProblem


class HomeRouteView(BaseModel):
    # Its test passed, and you didn't turn it off since
    turned_on: bool
    # The Tailscale container runs. `joining`: it was given a key that it hasn't used yet
    running: bool
    joining: bool
    joined: bool
    problem: JoinProblem | None
    # Those that offer to be an exit node, to choose from
    computers: list[HomeComputer]
    # The one it goes through, or the one chosen
    computer: HomeComputer | None
    # That computer answers now. While it doesn't, everything goes out from the server
    on: bool
    # As sites saw each, in the test that turned it on
    home_address: str | None
    server_address: str | None
    last_used_at: datetime | None


async def turned_on(session: AsyncSession) -> HomeRoute | None:
    """None: it isn't."""
    query = select(HomeRoute).where(HomeRoute.turned_on_at.is_not(None))
    return (await session.execute(query)).scalar_one_or_none()


async def read_home_route(session: AsyncSession, client: SecretsClient) -> HomeRouteView:
    """With `secrets` not answering, it isn't running: what you turned on is still said."""
    row = await turned_on(session)
    try:
        there = await client.home_exit()
    except CommandError:
        there = HomeExit()
    return HomeRouteView(
        turned_on=row is not None,
        running=there.running,
        joining=there.joining,
        joined=there.joined,
        problem=there.problem,
        computers=there.computers,
        computer=_computer(row, there),
        on=there.on and (row is None or is_its_computer(row, there)),
        home_address=row and row.home_address,
        server_address=row and row.server_address,
        last_used_at=row and row.last_used_at,
    )


def is_its_computer(row: HomeRoute, there: HomeExit) -> bool:
    """The one its test passed with: another may have been chosen since, for a test that didn't."""
    return there.chosen is not None and str(there.chosen) == row.computer_address


def _computer(row: HomeRoute | None, there: HomeExit) -> HomeComputer | None:
    if row is not None:
        return HomeComputer(address=IPv4Address(row.computer_address or ""), name=row.computer_name or "")
    return next((each for each in there.computers if each.address == there.chosen), None)


async def turn_on(session: AsyncSession, computer: HomeComputer, home_address: str, server_address: str) -> None:
    now = func.now()
    values = {
        "turned_on_at": now,
        "computer_address": str(computer.address),
        "computer_name": computer.name,
        "home_address": home_address,
        "server_address": server_address,
    }
    write = insert(HomeRoute).values(user_id=await require_user(session), suggested_at=now, **values)
    # You know of it from now on: turned off later, it is never proposed
    kept = {**values, "suggested_at": func.coalesce(HomeRoute.suggested_at, now)}
    await session.execute(write.on_conflict_do_update(index_elements=["user_id"], set_=kept))
    await record_entry(session, actor=Actor.YOU, summary=f"Turned on browsing from home, through {computer.name}")


async def turn_off(session: AsyncSession, *, after_test: bool = False) -> None:
    """Nothing to undo: it is turned on by its test alone."""
    names = ("turned_on_at", "computer_address", "computer_name", "home_address", "server_address", "last_used_at")
    nothing: dict[str, Any] = dict.fromkeys(names)
    was_on = update(HomeRoute).where(HomeRoute.turned_on_at.is_not(None)).values(nothing).returning(HomeRoute.user_id)
    if (await session.execute(was_on)).scalar_one_or_none() is not None:
        why = ": its test failed" if after_test else ""
        await record_entry(session, actor=Actor.YOU, summary=f"Turned off browsing from home{why}")


async def remove_home_route(session: AsyncSession, client: SecretsClient) -> None:
    """Turn it off, and have its containers stopped and what they keep deleted."""
    await refuse_while_read_only(session)
    await turn_off(session)
    await client.remove_home_exit()


async def note_used(session: AsyncSession) -> None:
    """It answered, just now."""
    await session.execute(update(HomeRoute).where(HomeRoute.turned_on_at.is_not(None)).values(last_used_at=func.now()))
