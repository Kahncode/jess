"""
`python -m jess home-probe`: whether the home route still keeps to what its test found, for `jess doctor --security`.

Your access rules may have changed since. One JSON object: each rule, and whether it holds. Your tailnet couldn't be
tried: that rule doesn't hold. `{}`: the route isn't turned on, or its computer is off, so nothing goes out that way and
nothing can be tried.
"""

import json
from typing import TextIO

from jess.commands.home_route.state import is_its_computer, turned_on
from jess.commands.layer import CommandError
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.db.home_models import HomeRoute
from jess.db.user import act_for_instance_user
from jess.settings import JessSettings
from jess.web.home.trying import Tries
from shared.home_contract import HomeExit, Route

CLOSED, ELSEWHERE = "reaches nothing of your tailnet", "goes out from another address than this server"


async def print_home_probe(settings: JessSettings, out: TextIO, errors: TextIO) -> int:
    """Exit code: 1 when a rule doesn't hold."""
    database, client = Database(settings.database), SecretsClient(settings.secrets)
    try:
        held = await probe_home_route(database, client, settings, errors)
    finally:
        await client.close()
        await database.close()
    out.write(json.dumps(held) + "\n")
    return 0 if all(held.values()) else 1


async def probe_home_route(
    database: Database, client: SecretsClient, settings: JessSettings, errors: TextIO
) -> dict[str, bool]:
    async with database.transaction() as session:
        if (user := await act_for_instance_user(session)) is None or (row := await turned_on(session)) is None:
            return {}
    held = {CLOSED: False}
    try:
        there = await client.home_exit()
        if not _is_on(row, there):
            return {}
        tries = Tries(client, settings, user)
        held[CLOSED] = await tries.tailnet_reached(there.server) is False
        home, server = await tries.seen_address(Route.HOME), await tries.seen_address(Route.DIRECT)
        # A page that didn't answer says nothing of the route: the computer may have gone to sleep since
        if home is not None and server is not None:
            held[ELSEWHERE] = home != server
    except CommandError as error:
        errors.write(f"{error}\n")
    return held


def _is_on(row: HomeRoute, there: HomeExit) -> bool:
    return there.on and is_its_computer(row, there)
