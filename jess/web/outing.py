"""One program in the sandbox for the web (tech §1.4): it reaches the hosts named for it, with no key, and nothing else."""

from collections.abc import Sequence
from dataclasses import replace

from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun
from jess.commands.workspaces.way_out import way_out
from jess.sandbox.client import Ended, Limits, Program, RunRefusedError, Sandbox, SandboxUnavailableError
from jess.settings import get_settings
from jess.web.in_sandbox import program
from shared.egress_contract import Reach, StartEgress
from shared.home_contract import Route
from shared.sandbox_frames import Reason

# What a page or its text may weigh on the way back
_LIMITS = Limits(seconds=45, output_kb=8 * 1024, files_mb=32)
# From home, what doesn't answer soon is asked again from the server, so it may not take as long
_HOME_LIMITS = replace(_LIMITS, seconds=20)


class NoWebError(CommandError):
    code = "no_web"

    def __init__(self) -> None:
        super().__init__("The web can't be reached now: the part of Jess that goes there doesn't answer")


async def go_out(
    held: HeldRun, name: str, arguments: Sequence[str], hosts: Sequence[str], route: Route
) -> Ended | None:
    """What the program left. None: a limit ended it, or it failed. No model wrote it, only its arguments."""
    user = held.record.user_id
    assert user is not None  # noqa: S101 - a run is someone's
    asked = StartEgress(
        user=user, lease=held.lease(), reach=Reach.NAMED, jess_tools=bool(held.grants), hosts=sorted(set(hosts))
    )
    async with way_out(held, asked) as out:
        limits = _HOME_LIMITS if route is Route.HOME else _LIMITS
        command = ("python3", "-c", program(name), *arguments)
        going = Program(command, limits=limits, way_out=out.token, route=route)
        try:
            ended = await Sandbox(get_settings().sandbox).run(going, for_chat=held.for_chat)
        except (SandboxUnavailableError, RunRefusedError) as error:
            raise NoWebError from error
    return ended if ended.reason is Reason.FINISHED and ended.exit_code == 0 else None
