"""
What a run's program may reach (tech §1.4): nothing, or the services named for it, each one you allowed.

The open web is for a script with none of Jess's tools alone (`for_script`): `secrets` refuses it to all others too.
A run that isn't given `web_download` reaches nothing, whatever it names. `jess.commands.workspaces.way_out` opens it.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.workspaces.hosts import code_keys, not_allowed
from jess.commands.workspaces.kept import is_tainted
from jess.db.user import require_user
from jess.library.needing import ANYWHERE, Needs
from jess.tools.registry import Call
from shared.egress_contract import Reach, RunKey, StartEgress

REACHES = "web_download"


class NoWayOutError(CommandError):
    code = "no_way_out"

    def __init__(self) -> None:
        super().__init__("This run reaches no service")


class HostNotAllowedError(CommandError):
    code = "host_not_allowed"

    def __init__(self, hosts: Sequence[str]) -> None:
        super().__init__(
            f"The user hasn't let code reach {', '.join(hosts)}: ask them with code_propose_host, for each one"
        )


class NoSuchKeyError(CommandError):
    code = "no_such_key"

    def __init__(self) -> None:
        super().__init__("Code has no such key: code_hosts lists them")


class OpenWebError(CommandError):
    """What it is given may hold words from outside: they could choose the address, and send what the run knows there."""

    status = 403
    code = "open_web"

    def __init__(self) -> None:
        super().__init__(
            "This run read someone else's words, so it can't run a script that reaches any address: only one that names"
            " its hosts"
        )


async def asked_for(call: Call, hosts: Sequence[str], key_id: UUID | None) -> StartEgress | None:
    """None: nothing. Refused unless you allowed each of the hosts; `secrets` checks them against the key's own too."""
    if not hosts and key_id is None:
        return None
    if REACHES not in call.held.grants or not hosts:
        raise NoWayOutError
    async with call.transaction() as session:
        if missing := await not_allowed(session, hosts):
            raise HostNotAllowedError(missing)
        connections = {key.key_id: connection for key, connection in await code_keys(session)}
        if key_id is not None and key_id not in connections:
            raise NoSuchKeyError
        keys = [RunKey(secret_id=key_id, connection=connections[key_id])] if key_id is not None else []
        return await _start(session, call, hosts, keys, jess_tools=bool(call.held.grants))


async def for_script(call: Call, needs: Needs) -> StartEgress | None:
    """
    What a script of the library may reach (D167): with any of Jess's tools, the hosts it declares, each one you allowed.

    With none, those it declares, or any public address: it reads nothing of yours but what the run gives it.
    """
    if not needs.hosts:
        return None
    if REACHES not in call.held.grants:
        raise NoWayOutError
    async with call.transaction() as session:
        if needs.tools and (missing := await not_allowed(session, needs.hosts)):
            raise HostNotAllowedError(missing)
        if ANYWHERE in needs.hosts and await is_tainted(session, call.held):
            raise OpenWebError
        named = [(key, connection) for key, connection in await code_keys(session) if key.name in needs.keys]
        if needs.keys and not named:
            raise NoSuchKeyError
        keys = [RunKey(secret_id=key.key_id, connection=connection) for key, connection in named[:1]]
        return await _start(session, call, needs.hosts, keys, jess_tools=bool(needs.tools))


async def _start(
    session: AsyncSession, call: Call, hosts: Sequence[str], keys: list[RunKey], *, jess_tools: bool
) -> StartEgress:
    anywhere = ANYWHERE in hosts
    return StartEgress(
        user=await require_user(session),
        lease=call.held.lease(),
        reach=Reach.EXTERNAL if anywhere else Reach.NAMED,
        jess_tools=jess_tools,
        hosts=[] if anywhere else sorted(set(hosts)),
        keys=keys,
    )
