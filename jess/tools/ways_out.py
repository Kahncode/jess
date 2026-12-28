"""
What a run's program may reach (tech §1.4): nothing, or the services named for it, each one you allowed.

The open web is never asked for here: every run with these tools has some of Jess's, and `secrets` refuses it to those too.
A run that isn't given `web_download` reaches nothing, whatever it names. `jess.commands.workspaces.way_out` opens it.
"""

from collections.abc import Sequence
from uuid import UUID

from jess.commands.layer import CommandError
from jess.commands.workspaces.hosts import code_keys, not_allowed
from jess.db.user import require_user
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
        user = await require_user(session)
    if key_id is not None and key_id not in connections:
        raise NoSuchKeyError
    keys = [RunKey(secret_id=key_id, connection=connections[key_id])] if key_id is not None else []
    return StartEgress(
        user=user,
        lease=call.held.lease(),
        reach=Reach.NAMED,
        jess_tools=bool(call.held.grants),
        hosts=sorted(set(hosts)),
        keys=keys,
    )
