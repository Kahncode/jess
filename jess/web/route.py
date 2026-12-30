"""
Where a page or a search goes out from (tech §5.5): your home while its computer answers, or else the server.

Asked anew for each, as the computer may sleep at any moment. It waits for nothing: what can't be told now goes out from
the server.
"""

from http import HTTPStatus

from jess.commands.home_route.state import is_its_computer, note_used, turned_on
from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun
from shared.home_contract import Route

# What a site answers to who isn't welcome. Never 404: it is the page that isn't there
REFUSALS = frozenset(
    {
        HTTPStatus.UNAUTHORIZED,
        HTTPStatus.FORBIDDEN,
        HTTPStatus.PROXY_AUTHENTICATION_REQUIRED,
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.UNAVAILABLE_FOR_LEGAL_REASONS,
        HTTPStatus.SERVICE_UNAVAILABLE,
    }
)


async def route_now(held: HeldRun) -> Route:
    async with held.work().transaction() as session:
        if (row := await turned_on(session)) is None:
            return Route.DIRECT
    try:
        there = await held.client.home_exit()
    except CommandError:
        # Down, or its vault can't be opened
        return Route.DIRECT
    return Route.HOME if there.on and is_its_computer(row, there) else Route.DIRECT


async def used_home(held: HeldRun) -> None:
    """It answered: Settings says when it last did."""
    async with held.record.transaction() as session:
        await note_used(session)
