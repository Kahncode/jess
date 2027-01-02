"""Jess's calls to `secrets` about what a run may reach from the sandbox, and what it reached (tech §1.4)."""

from pydantic import TypeAdapter

from jess.commands.secrets.calling import SecretsCalls
from shared.egress_contract import Egress, Reached, StartEgress, WidenEgress
from shared.forward_contract import RunLease

_REACHED: TypeAdapter[list[Reached]] = TypeAdapter(list[Reached])


class EgressCalls(SecretsCalls):
    async def start_egress(self, asked: StartEgress) -> Egress:
        """
        The run's token for the proxy, with a placeholder for each key. `revoke_run` ends it, or its lease does.

        `EgressNotAllowedError`: `secrets` doesn't let this run have that way out, or one of these keys.
        """
        return Egress.model_validate_json(await self._call("POST", "/egress", body=asked.model_dump_json()))

    async def renew_egress(self, lease: RunLease) -> None:
        """The run's lease was renewed. RunStoppedError: `secrets` ended its way out already."""
        await self._call("POST", "/egress/renew", body=lease.model_dump_json())

    async def widen_egress(self, lease: RunLease, hosts: list[str]) -> None:
        """Add hosts to those the run may reach. EgressNotAllowedError: it has a key, no host of its own, or too many."""
        await self._call("POST", "/egress/widen", body=WidenEgress(lease=lease, hosts=hosts).model_dump_json())

    async def reached(self, after: int) -> list[Reached]:
        """What the runs reached since that one, a page at most."""
        return _REACHED.validate_json(await self._call("GET", f"/egress/reached?after={after}"))

    async def forget_reached(self, up_to: int) -> None:
        await self._call("DELETE", f"/egress/reached?up_to={up_to}")
