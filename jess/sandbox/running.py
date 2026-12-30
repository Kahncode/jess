"""One program run in the sandbox for a tool or for the script library, and the refusal when none can be."""

from collections.abc import AsyncIterable
from http import HTTPStatus

from jess.commands.refused import CommandError
from jess.sandbox.client import Ended, OnMessage, Program, RunRefusedError, Sandbox, SandboxUnavailableError
from jess.settings import get_settings


class NoSandboxError(CommandError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "no_sandbox"

    def __init__(self, why: str) -> None:
        super().__init__(f"No program can be run now: {why}")


async def run_program(
    program: Program,
    *,
    for_chat: bool,
    on_message: OnMessage | None = None,
    says: AsyncIterable[bytes] | None = None,
) -> Ended:
    try:
        return await Sandbox(get_settings().sandbox).run(program, for_chat=for_chat, on_message=on_message, says=says)
    except (SandboxUnavailableError, RunRefusedError) as error:
        raise NoSandboxError(str(error)) from error
