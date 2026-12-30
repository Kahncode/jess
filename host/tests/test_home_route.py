"""`jess home-route`: the request `secrets` leaves, and what is started, stopped, written and deleted for it (tech §5.5)."""

import fcntl
import io
import json
import os
from collections.abc import Sequence
from pathlib import Path

import pytest
from install_fakes import FakeMachine
from jess_host.home_route import command
from jess_host.home_route.request import FAILED, FILE
from jess_host.install import stack
from jess_host.install.machine import Completed
from jess_host.install.system import SystemMachine
from jess_host.update.state import STATUS_FILE, Phase, State, Store
from jess_host.update.system import SystemInstance

ENV = "JESS_IMAGE=jess\nJESS_APP_PORT=8090\n"


class Machine(SystemMachine):
    """The real files, as the test's user, and a Docker that only notes what it is asked."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, ...]] = []
        self.failing: str | None = None

    def run(self, argv: Sequence[str], **_: object) -> Completed:  # type: ignore[override]
        done = tuple(argv[argv.index("-f") + 2 :])
        self.asked.append(done)
        return Completed(1, "", "no such image\n") if self.failing in done else Completed(0)

    def write_file(self, path: Path, content: bytes, **_: object) -> None:  # type: ignore[override]
        path.write_bytes(content)


class Server:
    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.root, self.machine, self.out = root, Machine(), io.StringIO()
        for name in ("config", "vault", "state/home-exit/files", "updates"):
            (root / name).mkdir(parents=True)
        (root / "config" / ".env").write_text(ENV, encoding="utf-8")
        (root / "state" / "home-exit" / "tailscaled.state").write_text("its place in the tailnet", encoding="utf-8")
        monkeypatch.setattr(os, "geteuid", lambda: 0)
        monkeypatch.setattr(command, "WAIT_SECONDS", 0)
        monkeypatch.setenv("JOURNAL_STREAM", "1:1")
        monkeypatch.setattr(command, "SystemInstance", self._instance)

    def _instance(self, root: Path, out: io.StringIO) -> SystemInstance:
        instance = SystemInstance(root, out)
        instance.machine = self.machine
        return instance

    @property
    def told(self) -> bool:
        """Whether `secrets` can see that it failed. Seen, it is deleted, as `secrets` does."""
        there = (self.root / FAILED).exists()
        (self.root / FAILED).unlink(missing_ok=True)
        return there

    @property
    def env(self) -> str:
        return (self.root / "config" / ".env").read_text(encoding="utf-8")

    @property
    def state(self) -> list[str]:
        return sorted(path.name for path in (self.root / "state" / "home-exit").iterdir())

    def asks(self, content: str) -> int:
        (self.root / FILE).write_text(content, encoding="utf-8")
        return self.runs()

    def turns(self, *, on: bool) -> int:
        return self.asks(json.dumps({"format": 1, "on": on}))

    def runs(self) -> int:
        code = command.run_home_route(self.root, self.out)
        assert not os.path.lexists(self.root / FILE)
        return code


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Server:
    return Server(tmp_path / "jess é", monkeypatch)


def test_on_starts_both_and_stays_on_for_later_starts_and_off_removes_them_and_their_place_in_the_tailnet(
    server: Server, tmp_path: Path
) -> None:
    assert server.turns(on=True) == 0
    assert server.env == f"{ENV}COMPOSE_PROFILES=home-route\n"
    assert server.machine.asked == [("up", "--detach", "egress-home", "home-exit")]
    assert len(server.state) == 2

    kept = tmp_path / "kept"
    kept.mkdir()
    (kept / "note").touch()
    (server.root / "state" / "home-exit" / "out").symlink_to(kept)
    assert server.turns(on=False) == 0
    assert server.env == f"{ENV}COMPOSE_PROFILES=\n"
    assert server.machine.asked[1:] == [
        ("--profile", "home-route", "rm", "--stop", "--force", "egress-home", "home-exit")
    ]
    assert server.state == []
    assert (kept / "note").exists()
    assert server.runs() == 0  # nothing asked
    assert not server.told
    assert len(server.machine.asked) == 2


@pytest.mark.parametrize(
    "content",
    [
        "",
        "[]",
        '{"format": 1}',
        '{"format": 2, "on": true}',
        '{"format": 1, "on": 1}',
        '{"format": 1, "on": "false"}',
        '{"format": 1, "on": true' + " " * 2000 + "}",
        "[" * 5000,
    ],
)
def test_a_file_that_doesn_t_say_on_or_off_is_deleted_and_changes_nothing(server: Server, content: str) -> None:
    assert server.asks(content) == 1
    assert (server.env, server.machine.asked) == (ENV, [])


def test_a_link_or_a_folder_in_its_place_is_never_followed(server: Server, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text('{"format": 1, "on": true}', encoding="utf-8")
    (server.root / FILE).symlink_to(elsewhere)
    assert server.runs() == 1
    assert elsewhere.exists()

    (server.root / FILE / "inside").mkdir(parents=True)
    assert server.runs() == 1
    assert (server.env, server.machine.asked) == (ENV, [])


def test_an_update_under_way_is_waited_for_and_an_interrupted_one_comes_first(server: Server) -> None:
    with (server.root / "updates" / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert server.turns(on=True) == 1
    assert "took too long" in server.out.getvalue()
    assert server.told

    Store(server.root / "updates", server.root / STATUS_FILE).save(State(phase=Phase.ROLLBACK_FAILED))
    assert server.turns(on=True) == 1
    assert (server.env, server.machine.asked, server.told) == (ENV, [], True)
    # What you turn off always goes
    assert server.turns(on=False) == 0
    assert server.state == []


def test_containers_that_don_t_start_are_left_out_of_the_next_update(server: Server) -> None:
    server.machine.failing = "up"
    assert server.turns(on=True) == 1
    assert "no such image" in server.out.getvalue()
    assert server.told
    assert server.env == f"{ENV}COMPOSE_PROFILES=\n"
    assert server.machine.asked[-1][2] == "rm"


def test_what_a_container_put_in_the_place_of_its_answer_is_neither_followed_nor_written(
    server: Server, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    (server.root / FAILED).symlink_to(elsewhere)
    server.machine.failing = "up"
    assert server.turns(on=True) == 1
    assert not elsewhere.exists()


def test_the_stack_runs_as_it_should_only_with_the_home_route_when_it_is_on() -> None:
    root, machine = Path("/srv/jess"), FakeMachine(stack_up=True)
    machine.write_file(root / "config" / ".env", b"COMPOSE_PROFILES=\n", user=0, group=0, mode=0o640)
    assert stack.running(machine, root)
    machine.write_file(root / "config" / ".env", b"COMPOSE_PROFILES=home-route\n", user=0, group=0, mode=0o640)
    assert not stack.running(machine, root)
