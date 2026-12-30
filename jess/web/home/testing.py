"""
The guide's test of the home route (features §18b, tech §5.5): it alone turns the route on, and a failed one turns it off.

Nothing of Jess's keeps the route out of your tailnet, only the access rule you pasted (D191): so the test also tries
Jess's own address there, and passes only when that doesn't answer.
"""

import asyncio
import time
from dataclasses import dataclass
from enum import StrEnum
from ipaddress import IPv4Address

from pydantic import BaseModel

from jess.commands.home_route.state import turn_off, turn_on
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import InvalidValueError
from jess.db.pause import refuse_while_read_only
from jess.db.user import require_user
from jess.jobs import Work
from jess.settings import JessSettings
from jess.web.home.trying import Tries
from shared.home_contract import HomeComputer, HomeExit, Route

# `home-exit` tries a computer as soon as it is chosen, then every 15 seconds
_ANSWERS_WITHIN_SECONDS = 15
_LOOK_EVERY_SECONDS = 0.5


class HomeProblem(StrEnum):
    # `home-exit` isn't in your tailnet, or doesn't run
    NOT_JOINED = "not_joined"
    # The computer didn't answer, or no longer offers to be an exit node
    COMPUTER_OFF = "computer_off"
    # The page that shows the address it sees didn't answer, by one route or the other
    NO_ANSWER = "no_answer"
    # It sees the server's own address either way
    SAME_ADDRESS = "same_address"
    # Through it, Jess's own address in your tailnet answered: the access rule is too wide
    TAILNET_REACHED = "tailnet_reached"


class HomeRouteTest(BaseModel):
    # None: it passed, and the route is turned on. Failed, it is off
    problem: HomeProblem | None
    # As a site sees each, where the test got that far
    home_address: str | None = None
    server_address: str | None = None


@dataclass(frozen=True)
class HomeTest:
    work: Work
    client: SecretsClient
    settings: JessSettings

    async def run(self, address: IPv4Address) -> HomeRouteTest:
        """Through this computer. An error, such as no sandbox to try it from, says nothing of the route: it stays as it was."""
        async with self.work.transaction() as session:
            await refuse_while_read_only(session)
            tries = Tries(self.client, self.settings, await require_user(session))
        there = await self.client.home_exit()
        computer = next((each for each in there.computers if each.address == address), None)
        if not (there.running and there.joined):
            found = HomeRouteTest(problem=HomeProblem.NOT_JOINED)
        elif computer is None or (there := await self._chosen(computer)) is None:
            found = HomeRouteTest(problem=HomeProblem.COMPUTER_OFF)
        else:
            found = await _tried(tries, there)
            # Another test may have chosen another meanwhile: then this one tried neither
            if found.problem is None and not _answers(await self.client.home_exit(), computer):
                found = found.model_copy(update={"problem": HomeProblem.COMPUTER_OFF})
        async with self.work.transaction() as session:
            if found.problem is None and computer and found.home_address and found.server_address:
                await turn_on(session, computer, found.home_address, found.server_address)
            else:
                await turn_off(session, after_test=True)
        return found

    async def _chosen(self, computer: HomeComputer) -> HomeExit | None:
        """Once it answers. None: it doesn't."""
        try:
            await self.client.choose_home_computer(computer.address)
        except InvalidValueError:
            return None
        until = time.monotonic() + _ANSWERS_WITHIN_SECONDS
        while not _answers(there := await self.client.home_exit(), computer):
            if time.monotonic() > until:
                return None
            await asyncio.sleep(_LOOK_EVERY_SECONDS)
        return there


def _answers(there: HomeExit, computer: HomeComputer) -> bool:
    return there.on and there.chosen == computer.address


async def _tried(tries: Tries, there: HomeExit) -> HomeRouteTest:
    home, server = await asyncio.gather(tries.seen_address(Route.HOME), tries.seen_address(Route.DIRECT))
    problem = None
    if home is None or server is None:
        problem = HomeProblem.NO_ANSWER
    elif home == server:
        problem = HomeProblem.SAME_ADDRESS
    else:
        match await tries.tailnet_reached(there.server):
            case True:
                problem = HomeProblem.TAILNET_REACHED
            case None:
                problem = HomeProblem.NO_ANSWER
    return HomeRouteTest(problem=problem, home_address=home, server_address=server)
