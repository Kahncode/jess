"""What a check or an installation of the library works with: the database, `secrets` and the sandbox. No transaction."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self
from uuid import UUID

from jess.sandbox.client import Ended, Program

if TYPE_CHECKING:
    # The commands import what works with a bench
    from jess.commands.runs.leases import HeldRun
    from jess.commands.secrets.client import SecretsClient
    from jess.jobs import Work


@dataclass(frozen=True)
class Bench:
    # Its transactions outside the run: what Jess itself notes, and the runs it starts
    record: Work
    client: SecretsClient
    # Chats go before background work in the sandbox
    for_chat: bool = False
    # The run it works for, which stops the runs it starts when it stops. None: your own request
    run_id: UUID | None = None

    @classmethod
    def of(cls, held: HeldRun) -> Self:
        return cls(held.record, held.client, held.chat_id is not None, held.id)

    async def run(self, program: Program) -> Ended:
        from jess.sandbox.running import run_program  # noqa: PLC0415 - as above

        return await run_program(program, for_chat=self.for_chat)
