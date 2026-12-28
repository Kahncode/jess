"""
`python -m jess_sandbox`: serve runs, once the container's settings are checked (`jess_sandbox.checks`).

`check`: the same settings, as JSON, for `jess doctor --security`. `healthcheck`: exit 0 while it serves.
"""

import asyncio
import json
import os
import signal
import sys
import urllib.request
from collections.abc import Sequence
from datetime import UTC, datetime

from jess_sandbox import checks
from jess_sandbox.places import Places
from jess_sandbox.service import Service, next_restart, until_restart

# Its own name on the network it shares with `jess` alone (deploy/compose.yaml): it listens on no other
HOST = "runs"
PORT = 8085
_CHECK_SECONDS = 20
_DEFAULT_RUNS = "4"


async def _serve(places: Places) -> None:
    service = Service(checks.TOKEN, places)
    stopping = asyncio.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(number, stopping.set)
    server = await service.listen(HOST, PORT)
    waits = [
        asyncio.create_task(stopping.wait()),
        asyncio.create_task(until_restart(places, next_restart(datetime.now(UTC)))),
    ]
    await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
    for each in waits:
        each.cancel()
    server.close()
    await service.end_all()


def _healthy() -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/health", timeout=_CHECK_SECONDS):
            return True
    except OSError:
        return False


def main(argv: Sequence[str]) -> int:
    if list(argv) == ["healthcheck"]:
        return 0 if _healthy() else 1
    found = checks.problems()
    wrong = {name: problem for name, problem in found.items() if problem is not None}
    if list(argv) == ["check"]:
        sys.stdout.write(json.dumps(found) + "\n")
        return 1 if wrong else 0
    if wrong:
        for name, problem in wrong.items():
            sys.stderr.write(f"The sandbox doesn't start with a weaker setting: {name}: {problem}\n")
        return 1
    asyncio.run(_serve(Places(int(os.environ.get("JESS_SANDBOX_RUNS") or _DEFAULT_RUNS))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
