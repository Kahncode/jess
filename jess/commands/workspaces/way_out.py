"""A program's way out of the sandbox (tech §1.4), open for one program of a run at a time, as long as the run's lease."""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID

from jess.commands.layer import CommandError
from jess.commands.runs.leases import RENEW_EVERY, HeldRun
from shared.core.logging import get_logger
from shared.egress_contract import StartEgress

# Where a program finds what stands for its key
KEY_VARIABLE = "JESS_KEY"


@dataclass(frozen=True)
class WayOut:
    """`token` None: no network at all."""

    token: str | None = field(default=None, repr=False)
    environment: dict[str, str] = field(default_factory=dict, repr=False)
    # What stands for each key, by the secret's id
    placeholders: dict[UUID, str] = field(default_factory=dict, repr=False)

    @property
    def is_open(self) -> bool:
        return self.token is not None


@asynccontextmanager
async def way_out(held: HeldRun, asked: StartEgress | None) -> AsyncIterator[WayOut]:
    """For one program at a time: `secrets` keeps one for each run. It lasts as long as the run's lease."""
    if asked is None:
        yield WayOut()
        return
    async with held.going_out:
        given = await held.client.start_egress(asked.model_copy(update={"lease": held.lease()}))
        keeping = asyncio.create_task(_keep(held))
        try:
            # One key at most, for the one service it is for (D174)
            environment: dict[str, str] = dict(zip((KEY_VARIABLE,), given.placeholders.values(), strict=False))
            yield WayOut(given.token, environment, given.placeholders)
        finally:
            keeping.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await keeping


async def _keep(held: HeldRun) -> None:
    while True:
        await asyncio.sleep(RENEW_EVERY.total_seconds())
        try:
            await held.client.renew_egress(held.lease())
        except CommandError as error:
            # It outlasts a few failed tries. A run that was stopped is refused, and its way out ends
            get_logger().warning("A run's way out could not be renewed", run=str(held.id), error=repr(error))
