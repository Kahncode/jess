"""Running a program in the sandbox: Jess's client and the container's service, with a stand-in for bubblewrap."""

import asyncio
import io
import json
import os
import select
import tarfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic import HttpUrl

from jess.sandbox import probe
from jess.sandbox.client import (
    Ended,
    Limits,
    OnMessage,
    Program,
    RunRefusedError,
    Sandbox,
    SandboxUnavailableError,
)
from jess.sandbox.files import BadFilesError, unpack
from jess.settings import SandboxSettings
from jess_sandbox import watch
from jess_sandbox.places import FEWEST, Places
from jess_sandbox.service import Service
from jess_sandbox.session import Session
from shared.sandbox_frames import Kind, Reason, frame, read_frame
from tests.fake_bubblewrap import command_in

_WITHIN_SECONDS = 20
# It greets by the file, asks on its channel, and leaves the answer in another file
_GREETER = """
import os, socket, sys
channel = socket.socket(fileno=int(os.environ["JESS_CHANNEL"])).makefile("rw")
print(open("in/name.txt").read())
print("SANDBOX_TEST_LEAK" in os.environ, file=sys.stderr)
channel.write("who?\\n"); channel.flush()
open("answer.txt", "w").write(channel.readline().strip() + os.environ["TZ"])
sys.exit(3)
"""


class Running:
    def __init__(self, service: Service, port: int, token_file: Path) -> None:
        self.service, self.port = service, port
        self.settings = SandboxSettings(url=HttpUrl(f"http://127.0.0.1:{port}"), token_file=token_file)
        self.jess = Sandbox(self.settings)


@pytest.fixture
async def running(tmp_path: Path) -> AsyncIterator[Running]:
    work = tmp_path / "the run é"
    work.mkdir()
    token_file = tmp_path / "token"
    token_file.write_text("shared\n")
    service = Service(token_file, Places(2), command_in(work), lease_seconds=10)
    server = await service.listen("127.0.0.1", 0)
    yield Running(service, server.sockets[0].getsockname()[1], token_file)
    server.close()
    await service.end_all()


def _python(code: str, **changes: object) -> Program:
    return Program(("python3", "-c", code), **changes)  # type: ignore[arg-type]


async def test_a_program_gets_its_files_answers_and_nothing_of_the_service_and_gives_back_what_it_left(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SANDBOX_TEST_LEAK", "invented")
    asked: list[bytes] = []

    async def answer(message: bytes) -> bytes:
        asked.append(message)
        return b"the keeper, "

    program = _python(_GREETER, files={"in/name.txt": b"lighthouse"}, environment={"TZ": "UTC"})
    async with asyncio.timeout(_WITHIN_SECONDS):
        ended = await running.jess.run(program, for_chat=True, on_message=answer)

    assert (ended.reason, ended.exit_code) == (Reason.FINISHED, 3)
    assert (ended.out, ended.err) == (b"lighthouse\n", b"False\n")
    assert asked == [b"who?"]
    assert ended.files == {"in/name.txt": b"lighthouse", "answer.txt": b"the keeper,UTC"}
    assert running.service.places.idle


@pytest.mark.parametrize(
    ("code", "limits", "reason"),
    [
        ("import time; time.sleep(60)", Limits(seconds=0.5), Reason.TIME),
        ("while True: print('x' * 999)", Limits(output_kb=8), Reason.OUTPUT),
        ("import time; held = b'x' * 50_000_000; time.sleep(60)", Limits(memory_mb=60), Reason.MEMORY),
    ],
)
async def test_a_run_over_a_limit_ends_and_says_which(
    running: Running, code: str, limits: Limits, reason: Reason
) -> None:
    async with asyncio.timeout(_WITHIN_SECONDS):
        ended = await running.jess.run(_python(code, limits=limits), for_chat=True)
    assert (ended.reason, ended.exit_code, ended.files) == (reason, None, {})
    assert len(ended.out) <= limits.output_kb * 1024


async def test_a_run_that_ends_while_jess_answers_it_still_says_why(running: Running) -> None:
    heard = asyncio.Event()

    async def slowly(_: bytes) -> bytes:
        # Both places are free once the service let go of the run
        places = running.service.places
        async with places.one(for_chat=True), places.one(for_chat=True):
            pass
        heard.set()
        return b"too late"

    code = "import os, time; os.write(int(os.environ['JESS_CHANNEL']), b'who?\\n'); time.sleep(60)"
    async with asyncio.timeout(_WITHIN_SECONDS):
        ended = await running.jess.run(_python(code, limits=Limits(seconds=2)), for_chat=True, on_message=slowly)
    assert ended.reason is Reason.TIME
    assert heard.is_set()


async def test_stop_ends_the_program(running: Running) -> None:
    said: asyncio.Queue[int] = asyncio.Queue()

    async def note(message: bytes) -> None:
        said.put_nowait(int(message))

    code = "import os, time; os.write(int(os.environ['JESS_CHANNEL']), b'%d\\n' % os.getppid()); time.sleep(60)"
    async with asyncio.timeout(_WITHIN_SECONDS):
        run = asyncio.create_task(running.jess.run(_python(code), for_chat=True, on_message=note))
        process = os.pidfd_open(await said.get())
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run
        try:
            # Readable once it ended
            assert await asyncio.to_thread(select.select, [process], [], [], _WITHIN_SECONDS) == ([process], [], [])
        finally:
            os.close(process)


async def test_a_run_whose_jess_falls_silent_ends(tmp_path: Path) -> None:
    sessions: list[Session] = []

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # Longer than this test may take: the start, however slow, is never what ends the run
        sessions.append(Session(reader, writer, Places(2), command_in(tmp_path), lease_seconds=3 * _WITHIN_SECONDS))
        await sessions[0].serve()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    async with asyncio.timeout(_WITHIN_SECONDS):
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        writer.write(frame(Kind.START, json.dumps({"program": ["sleep", "60"]}).encode()))
        assert await read_frame(reader) == (Kind.STARTED, b"")
        sessions[0].lease_seconds = 0.1
        # The last it says, from which the lease now counts. Its connection stays open: it is the silence that ends it
        writer.write(frame(Kind.ALIVE))
        assert await read_frame(reader) is None
        writer.close()
    server.close()


async def test_a_run_that_ends_before_it_read_its_files_still_says_why(running: Running) -> None:
    # A file where a folder must be, then more than any buffer on the way holds
    files = {"a": b"", "a/b": b"", "large": b"x" * 50_000_000}
    async with asyncio.timeout(_WITHIN_SECONDS):
        ended = await running.jess.run(_python("", files=files), for_chat=True)
    assert (ended.reason, ended.exit_code) == (Reason.FINISHED, 1)
    assert b"inside.py" in ended.err


async def test_the_probe_sets_two_runs_beside_each_other_with_the_fewest_places(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    places = Places(FEWEST)

    class Held:
        """Runs that only hold their place: the first asks for the second, and leaves its file."""

        def __init__(self, _: SandboxSettings) -> None: ...

        async def run(self, program: Program, *, for_chat: bool, on_message: OnMessage | None = None) -> Ended:
            async with places.one(for_chat=for_chat):
                if on_message is not None:
                    await on_message(b"ready")
                return Ended(Reason.FINISHED, 0, b"[]", b"", {program.command[-1]: b""})

    monkeypatch.setattr(probe, "Sandbox", Held)
    out = io.StringIO()
    async with asyncio.timeout(_WITHIN_SECONDS):
        await probe.print_probe(SandboxSettings(), out, io.StringIO())
    assert json.loads(out.getvalue())["sees no other run"] is True


@pytest.mark.parametrize(
    "asked",
    [
        {"environment": {"OPENROUTER_API_KEY": "invented"}},
        {"environment": {"TZ": "a value with spaces"}},
        {"limits": Limits(memory_mb=100_000)},
    ],
    ids=["a-variable", "a-value", "a-limit"],
)
async def test_a_run_that_asks_for_more_than_any_may_have_is_refused(
    running: Running, asked: dict[str, object]
) -> None:
    async with asyncio.timeout(_WITHIN_SECONDS):
        with pytest.raises(RunRefusedError):
            await running.jess.run(_python("", **asked), for_chat=True)


async def test_nobody_runs_a_program_without_the_token(running: Running, tmp_path: Path) -> None:
    for wrong in ("another", ""):
        file = tmp_path / "wrong"
        file.write_text(wrong)
        with pytest.raises(SandboxUnavailableError, match="401"):
            await Sandbox(running.settings.model_copy(update={"token_file": file})).run(_python(""), for_chat=True)


async def test_background_work_leaves_room_for_a_chat_and_goes_after_one_that_waits() -> None:
    places, order = Places(4), list[str]()
    leave = {name: asyncio.Event() for name in ("job 1", "job 2", "job 3", "chat 1", "chat 2", "chat 3")}

    async def take(name: str) -> None:
        async with places.one(for_chat=name.startswith("chat")):
            order.append(name)
            await leave[name].wait()

    async def settled() -> None:
        for _ in range(10):
            await asyncio.sleep(0)

    async with asyncio.timeout(_WITHIN_SECONDS), asyncio.TaskGroup() as group:
        for name in leave:
            group.create_task(take(name))
            await settled()
        assert order == ["job 1", "job 2", "chat 1", "chat 2"]
        leave["job 1"].set()
        await settled()
        assert order[4:] == ["chat 3"]
        leave["chat 1"].set()
        await settled()
        assert order[5:] == ["job 3"]
        for event in leave.values():
            event.set()
    assert places.idle


def _tar(*entries: tarfile.TarInfo) -> bytes:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w") as tar:
        for entry in entries:
            tar.addfile(entry, io.BytesIO(b"x" * entry.size))
    return packed.getvalue()


def _entry(name: str, kind: bytes = tarfile.REGTYPE, link: str = "", size: int = 0) -> tarfile.TarInfo:
    entry = tarfile.TarInfo(name)
    entry.type, entry.linkname, entry.size = kind, link, size
    return entry


def test_of_the_files_a_program_left_only_its_own_come_back() -> None:
    packed = _tar(
        _entry("./kept.txt", size=2),
        _entry("../outside", size=1),
        _entry("/etc/passwd", size=1),
        _entry("secret", tarfile.SYMTYPE, "/run/secrets/sandbox_token"),
        _entry("hard", tarfile.LNKTYPE, "/etc/passwd"),
        _entry("null", tarfile.CHRTYPE),
    )
    assert unpack(packed, 100) == {"kept.txt": b"xx"}
    with pytest.raises(BadFilesError):
        unpack(packed, 3)
    with pytest.raises(BadFilesError):
        unpack(b"not a tar" * 100, 10_000)


def test_the_memory_of_a_run_is_that_of_all_its_processes_and_of_no_other(tmp_path: Path) -> None:
    # 10 is the run's; 13 lost its parent, and became its first process's
    for number, parent in ((1, 0), (10, 1), (11, 10), (12, 11), (13, 11), (20, 1)):
        (tmp_path / str(number)).mkdir()
        status = f"PPid:\t{parent}\nRssAnon:\t1024 kB\nRssFile:\t9999 kB\nRssShmem:\t1024 kB\nVmSwap:\t0 kB\n"
        (tmp_path / str(number) / "status").write_text(status)
    assert watch.memory_mb(10, tmp_path) == 8
