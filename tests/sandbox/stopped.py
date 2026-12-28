# ruff: noqa: T201, S603 - a CI tool: it runs docker compose and prints what it found
"""
Stop, on the real `sandbox` container: a run's processes, those it detached included, are gone within seconds.

    python -m tests.sandbox.stopped docker compose --env-file <.env> -f deploy/compose.yaml

Jess runs it, in the `api` container, and stops it. The container's own list of processes says what is left.
"""

import subprocess
import sys
import time

_MARKER = "sleep 98765"
_WITHIN_SECONDS = 5
# It detaches a process from itself, which ignores a polite end, then says it is there
_STUBBORN = (
    f"import os, subprocess, time; subprocess.Popen(['sh', '-c', 'trap \"\" TERM HUP; {_MARKER}; :'], start_new_session=True);"
    " time.sleep(1); os.write(int(os.environ['JESS_CHANNEL']), b'there\\n'); time.sleep(600)"
)
_JESS = f"""
import asyncio, sys
from jess.sandbox.client import Program, Sandbox
from jess.settings import get_settings

async def main():
    async def there(_):
        print("there", flush=True)
    program = Program(("python3", "-c", {_STUBBORN!r}))
    run = asyncio.create_task(Sandbox(get_settings().sandbox).run(program, for_chat=True, on_message=there))
    await asyncio.to_thread(sys.stdin.readline)
    run.cancel()
    await asyncio.wait([run])
    print("stopped", flush=True)

asyncio.run(main())
"""
_COUNT = (
    "import pathlib; print(sum(b'98765' in each.read_bytes() for each in pathlib.Path('/proc').glob('[0-9]*/cmdline')"
    " if each.parent.name != str(__import__('os').getpid())))"
)


def _left(compose: list[str]) -> int:
    counted = subprocess.run(
        [*compose, "exec", "-T", "sandbox", "python", "-c", _COUNT], capture_output=True, text=True, check=True
    )
    return int(counted.stdout)


def main(compose: list[str]) -> int:
    jess = subprocess.Popen(
        [*compose, "exec", "-T", "api", "python", "-c", _JESS], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    with jess:
        assert jess.stdin is not None
        assert jess.stdout is not None
        said, before = jess.stdout.readline().strip(), _left(compose)
        jess.stdin.write("stop\n")
        jess.stdin.flush()
        stopped = jess.stdout.readline().strip()
        start = time.monotonic()
        while (left := _left(compose)) and time.monotonic() - start < _WITHIN_SECONDS:
            time.sleep(0.2)
        jess.kill()
    print(f"it said {said!r}, with {before} processes; then {stopped!r}, with {left}")
    return 0 if (said, stopped) == ("there", "stopped") and before and not left else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
