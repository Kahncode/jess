"""One run's start, limits, end and failures, with a stand-in for bubblewrap."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from jess.sandbox.client import Limits
from jess_sandbox.asked import Asked
from jess_sandbox.asked import Limits as AskedLimits
from jess_sandbox.confined import Confined
from shared.sandbox_frames import Reason
from tests.fake_bubblewrap import command_in
from tests.sandbox_desk import Running, python, running_sandbox

_WITHIN_SECONDS = 20
_LIMITS_OF_BOTH = """
import json, os, resource
names = ("RLIMIT_DATA", "RLIMIT_NPROC", "RLIMIT_FSIZE", "RLIMIT_NOFILE", "RLIMIT_CORE")
print(json.dumps([[resource.prlimit(each, getattr(resource, name)) for name in names] for each in (0, os.getppid())]))
"""
_CLOSED = """
import os
os.mkdir("shut")
for name in ("a", "b", "shut/c"):
    open(name, "w").write(name)
for name in ("b", "shut/c", "shut", os.getcwd()):
    os.chmod(name, 0)
"""


@pytest.fixture
async def running(tmp_path: Path) -> AsyncIterator[Running]:
    async with running_sandbox(tmp_path) as sandbox:
        yield sandbox


async def test_the_process_that_starts_the_program_is_held_to_the_same_limits(running: Running) -> None:
    async with asyncio.timeout(_WITHIN_SECONDS):
        ended = await running.jess.run(python(_LIMITS_OF_BOTH, limits=Limits(processes=77)), for_chat=True)
    program, its_parent = json.loads(ended.out)
    assert program[1] == [77, 77]
    assert its_parent == program


async def test_files_the_program_made_unreadable_come_back_and_its_exit_code_stays_its_own(running: Running) -> None:
    async with asyncio.timeout(_WITHIN_SECONDS):
        ended = await running.jess.run(python(_CLOSED), for_chat=True)
    assert (ended.reason, ended.exit_code, ended.err) == (Reason.FINISHED, 0, b"")
    assert ended.files == {"a": b"a", "b": b"b", "shut/c": b"shut/c"}


async def test_what_answering_a_message_raises_is_not_taken_for_the_sandbox_failing(running: Running) -> None:
    async def answer(_: bytes) -> bytes:
        msg = "the tool's own"
        raise FileNotFoundError(msg)

    code = "import os, time; os.write(int(os.environ['JESS_CHANNEL']), b'who?\\n'); time.sleep(60)"
    async with asyncio.timeout(_WITHIN_SECONDS):
        with pytest.raises(FileNotFoundError, match="the tool's own"):
            await running.jess.run(python(code), for_chat=True, on_message=answer)


async def test_a_run_stopped_while_it_starts_closes_no_file_but_its_own(tmp_path: Path) -> None:
    failures: list[dict[str, object]] = []
    asyncio.get_running_loop().set_exception_handler(lambda _, context: failures.append(context))
    asked = Asked(("true",), {}, AskedLimits(), for_chat=True)
    async with asyncio.timeout(_WITHIN_SECONDS):
        # Stopped at each step of its start in turn
        for steps in range(25):
            starting = asyncio.create_task(Confined.start(asked, command_in(tmp_path)))
            for _ in range(steps):
                await asyncio.sleep(0)
            starting.cancel()
            started = (await asyncio.gather(starting, return_exceptions=True))[0]
            # They take the numbers it just gave back
            others = [os.open(os.devnull, os.O_RDONLY) for _ in range(20)]
            if isinstance(started, Confined):
                await started.end()
            for _ in range(5):
                await asyncio.sleep(0)
            for number in others:
                os.close(number)  # OSError when another closed it
    assert failures == []
