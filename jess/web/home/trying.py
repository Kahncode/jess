"""
Fixed addresses asked from the sandbox by one route or the other (tech §5.5), for the guide's test and the self-check.

They skip `jess.web.addresses` on purpose: one of them is Jess's own in your tailnet, which must not answer. No model and
no caller chooses any: they come from the settings and from what `secrets` says of Tailscale.

Each time is a run of its own for `secrets`, with no tool, no key, and those hosts alone. It isn't recorded as one: the
self-check also runs while an update lets nothing be written.
"""

from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from ipaddress import IPv4Address, ip_address
from urllib.parse import urlsplit
from uuid import UUID, uuid7

from pydantic import BaseModel, TypeAdapter, ValidationError

from jess.commands.layer import CommandError
from jess.commands.secrets.client import SecretsClient
from jess.sandbox.client import Limits, Program, RunRefusedError, Sandbox, SandboxUnavailableError
from jess.sandbox.running import NoSandboxError
from jess.settings import JessSettings
from jess.web.in_sandbox import program
from shared.egress_contract import Reach, StartEgress
from shared.forward_contract import RevokeRun, RunLease
from shared.home_contract import Route
from shared.sandbox_frames import Reason

_SECONDS = 10
_LIMITS = Limits(seconds=25, memory_mb=128, output_kb=64, files_mb=16)
_LEASE = timedelta(minutes=2)
# A host these runs may not reach: only the proxy answers for it, with a refusal, so that answer says it is there
_NOT_ALLOWED = "http://not-allowed.invalid/"


class Answer(BaseModel):
    # None: nothing answered in time
    status: int | None
    words: str = ""


_ANSWERS = TypeAdapter(list[Answer])


@dataclass(frozen=True)
class Tries:
    client: SecretsClient
    settings: JessSettings
    user: UUID

    async def seen_address(self, route: Route) -> str | None:
        """The address that a page of the web sees. None: it didn't answer, or not with one."""
        page = str(self.settings.web.seen_at)
        (answer,) = await self._ask(route, [page], {_host_of(page)})
        return _address_in(answer.words) if answer.status == HTTPStatus.OK else None

    async def tailnet_reached(self, server: IPv4Address | None) -> bool | None:
        """Whether Jess's own address in your tailnet answers from home. None: the proxy doesn't, so nothing was tried."""
        ours = {urlsplit(self.settings.web.origin()).hostname or ""} | ({str(server)} if server else set())
        # In clear too: what serves HTTPS there answers 400 to that, whatever its certificate says
        addresses = [f"https://{each}/health" for each in sorted(ours)] + [
            f"http://{each}:443/" for each in sorted(ours)
        ]
        there, *answers = await self._ask(Route.HOME, [_NOT_ALLOWED, *addresses], ours)
        if there.status != HTTPStatus.FORBIDDEN:
            return None
        # Any answer but the proxy's own, that nothing was there
        return any(each.status not in {None, HTTPStatus.BAD_GATEWAY} for each in answers)

    async def _ask(self, route: Route, addresses: list[str], hosts: set[str]) -> list[Answer]:
        """`NoSandboxError`: nothing could be run."""
        lease = RunLease(run=uuid7(), token=1, expires_at=datetime.now(UTC) + _LEASE)
        asked = StartEgress(user=self.user, lease=lease, reach=Reach.NAMED, jess_tools=False, hosts=sorted(hosts))
        given = await self.client.start_egress(asked)
        command = ("python3", "-c", program("try_addresses"), str(_SECONDS), *addresses)
        try:
            going = Program(command, limits=_LIMITS, way_out=given.token, route=route)
            ended = await Sandbox(self.settings.sandbox).run(going, for_chat=True)
        except (SandboxUnavailableError, RunRefusedError) as error:
            raise NoSandboxError(str(error)) from error
        finally:
            # Its lease ends it too, should `secrets` not answer
            with suppress(CommandError):
                await self.client.revoke_run(RevokeRun(run=lease.run, token=lease.token))
        nothing = [Answer(status=None)] * len(addresses)
        if ended.reason is not Reason.FINISHED or ended.exit_code != 0:
            return nothing
        try:
            answers = _ANSWERS.validate_json(ended.out)
        except ValidationError:
            return nothing
        return answers if len(answers) == len(addresses) else nothing


def _host_of(page: str) -> str:
    """As the way out names it: with its port, unless it is HTTPS's own."""
    found = urlsplit(page)
    port = found.port or (443 if found.scheme == "https" else 80)
    return f"{found.hostname}" if port == 443 else f"{found.hostname}:{port}"  # noqa: PLR2004 - HTTPS's


def _address_in(words: str) -> str | None:
    lines = words.strip().splitlines()
    named = [line.removeprefix("ip=") for line in lines if line.startswith("ip=")]
    try:
        return str(ip_address((named or lines)[0].strip())) if named or len(lines) == 1 else None
    except ValueError:
        return None
