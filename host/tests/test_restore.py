"""`jess restore` on a fake new server: what it brings back, when it stops, and that it never touches a Jess there is."""

import io
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from install_fakes import REPOSITORY, FakeMachine
from jess_host.install.run import Options, Session
from jess_host.recovery_kit import recovery_kit
from jess_host.restore import system
from jess_host.restore.flow import restore
from jess_host.restore.ports import Found, Release
from jess_host.restore.system import NewServer, read_kit
from jess_host.update.ports import UpdateError
from test_install import Answers

ROOT = Path("/srv/jess é")
VERSION = "0.2.0"
ADDRESS = "https://jess-host.example.ts.net"
KIT = "Jess recovery kit\nMaster key: invented-key\nCheck code: abcd"
SETUP_CODE = ("/usr/local/bin/jess", "setup-code", "--root", str(ROOT))


@dataclass
class FakeServer:
    """Each step finds the server as the step before left it."""

    machine: FakeMachine
    made_by: Release = field(default_factory=lambda: Release(VERSION, ADDRESS))
    state: Found = Found.NOTHING
    fails: str | None = None
    kits: list[str] = field(default_factory=list)
    paused: bool = True
    backed_up: bool = False

    def _step(self, name: str) -> None:
        if self.fails == name:
            msg = f"{name} failed"
            raise UpdateError(msg)

    def found(self) -> Found:
        return self.state

    def begin(self) -> None:
        self.state = Found.HALF_FETCHED

    def look(self, kit: str) -> None:
        assert self.state is Found.HALF_FETCHED
        self.kits.append(kit)
        self._step("look")

    def release(self) -> Release:
        assert self.state is not Found.NOTHING
        return self.made_by

    def bring_back(self, kit: str) -> None:
        assert self.machine.image_present
        assert not self.machine.stack_up
        self._step("bring_back")
        self.kits.append(kit)
        self.state = Found.IN_PLACE

    def resume(self) -> None:
        assert self.machine.stack_up
        self._step("resume")
        self.paused = False

    def full_backup(self) -> None:
        self._step("full_backup")
        self.backed_up = True

    def end(self) -> None:
        self.state = Found.JESS


def run(server: FakeServer, answers: Answers | None = None) -> tuple[int, str]:
    out = io.StringIO()
    options = Options(root=ROOT, version=VERSION, repository=REPOSITORY)
    session = Session(options, server.machine, answers or Answers(), lambda _repository, _digest: None, out)
    return restore(session, server, lambda: KIT), out.getvalue()


def test_an_empty_server_runs_jess_with_the_last_backup() -> None:
    server = FakeServer(FakeMachine())

    code, output = run(server)

    assert code == 0, output
    assert (server.state, server.paused, server.backed_up) == (Found.JESS, False, True)
    assert server.machine.serve["Web"]
    assert ("systemctl", "enable", "jess-update.service") in server.machine.commands
    assert server.machine.members["jess"] == ["ana"]
    # The passkeys of before work at this address: no other way in is made
    assert SETUP_CODE not in server.machine.commands
    assert "invented-key" not in output
    assert not [argv for argv in server.machine.commands if "invented-key" in " ".join(argv)]


def test_at_another_address_it_gives_a_code_for_a_new_passkey() -> None:
    server = FakeServer(FakeMachine(), Release(VERSION, "https://the-old-one.example.ts.net"))

    code, output = run(server)

    assert code == 0
    assert "the-old-one" in output
    assert SETUP_CODE in server.machine.commands


def test_backups_of_another_release_stop_it_with_the_command_to_run() -> None:
    server = FakeServer(FakeMachine(), Release("0.3.1", ADDRESS))

    code, output = run(server)

    assert (code, server.machine.stack_up, server.state) == (1, False, Found.HALF_FETCHED)
    assert "jess@v0.3.1#subdirectory=host' jess restore" in output


def test_what_the_bucket_calls_a_release_is_never_printed_as_a_command() -> None:
    server = FakeServer(FakeMachine(), Release("1'; reboot #", ADDRESS))

    code, output = run(server)

    assert code == 1
    assert "reboot" not in output


@pytest.mark.parametrize("fails", ["look", "bring_back", "resume"])
def test_run_again_after_a_failure_it_finishes(fails: str) -> None:
    server = FakeServer(FakeMachine(), fails=fails)
    code, output = run(server)
    assert (code, f"{fails} failed" in output) == (1, True)
    asked = len(server.kits)

    server.fails = None
    code, output = run(server)

    assert code == 0, output
    assert (server.state, server.paused) == (Found.JESS, False)
    # Once the database is in place, neither the kit nor the bucket is needed again
    assert (len(server.kits) == asked) == (fails == "resume")


@pytest.mark.parametrize(("state", "yes"), [(Found.JESS, True), (Found.NOTHING, False)])
def test_where_jess_is_or_without_a_yes_it_changes_nothing(state: Found, yes: bool) -> None:  # noqa: FBT001
    server = FakeServer(FakeMachine(), state=state)

    code, _ = run(server, Answers(yes=yes))

    assert (code, server.state, server.machine.writes) == (1, state, [])


@pytest.mark.parametrize("there", ["db/18", "data/notes", "vault/vault.db"])
def test_a_server_with_anything_of_jess_is_not_a_new_one(tmp_path: Path, there: str) -> None:
    root = tmp_path / "srv jess é"
    for folder in ("db", "data", "vault", "backups/db", "updates"):
        (root / folder).mkdir(parents=True)
    server = NewServer(root)
    assert server.found() is Found.NOTHING

    (root / there).write_text("here", encoding="utf-8")
    assert server.found() is Found.JESS


def test_starting_again_clears_only_what_a_restore_cut_short_brought(tmp_path: Path) -> None:
    root = tmp_path / "srv jess é"
    for folder in ("db", "data", "vault", "backups/db", "updates"):
        (root / folder).mkdir(parents=True)
    server = NewServer(root)
    server.begin()
    (root / "data" / ".git").mkdir()
    (root / "backups" / "db" / "wal_005").mkdir()
    assert server.found() is Found.HALF_FETCHED

    server.begin()

    assert (list((root / "data").iterdir()), list((root / "backups" / "db").iterdir())) == ([], [])
    (root / "db" / "18").mkdir()
    assert server.found() is Found.IN_PLACE


def test_the_kit_is_read_from_all_that_the_recovery_kit_command_prints(tmp_path: Path) -> None:
    printed, errors = io.StringIO(), io.StringIO()
    assert recovery_kit(tmp_path, printed, errors, lambda argv, _: subprocess.CompletedProcess(argv, 0, KIT, "")) == 0
    saved = tmp_path / "kit é.txt"
    saved.write_text(printed.getvalue(), encoding="utf-8")
    assert printed.getvalue() != KIT

    assert read_kit(saved, io.StringIO()) == KIT


SOURCE = "a" * 64


@dataclass
class FakeBackups:
    """What the one-shots of the stack would do: `secrets-fetch` brings `fetched`."""

    fetched: Path

    def one_shot(self, *_: object, **__: object) -> str:
        for name in ("vault.db", "heartbeat.json", "master.key"):
            (self.fetched / name).write_text(name, encoding="utf-8")
        (self.fetched / "db").mkdir()
        (self.fetched / "sources").mkdir()
        (self.fetched / "sources" / SOURCE).write_text("a contract", encoding="utf-8")
        (self.fetched / "data" / "lfs").mkdir(parents=True)
        (self.fetched / "data" / "lfs" / SOURCE).write_text("a picture", encoding="utf-8")
        return '{"backup": "base_1"}'

    def move(self, *_: object) -> None: ...
    def remove(self, *_: object) -> None: ...
    def restore(self, *_: object) -> None: ...

    def restore_files(self, bundle: Path, objects: Path | None) -> None:  # noqa: ARG002
        assert objects is not None
        assert (objects / SOURCE).read_text(encoding="utf-8") == "a picture"


def test_the_heartbeats_addresses_and_the_files_come_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "srv jess é"
    for folder in ("vault", "config/vault-key", "updates/restoring", "backups/sources", "backups/data"):
        (root / folder).mkdir(parents=True)
    server, me = NewServer(root), (os.getuid(), os.getgid())
    monkeypatch.setattr(server, "_backups", lambda: FakeBackups(root / "updates" / "restoring" / "fetched"))
    monkeypatch.setattr(server, "_jess", lambda: me)
    monkeypatch.setattr(system, "give_to_postgres", lambda *_: None)

    server.bring_back(KIT)

    assert sorted(path.name for path in (root / "vault").iterdir()) == ["heartbeat.json", "vault.db"]
    assert (root / "vault" / "heartbeat.json").stat().st_mode & 0o777 == 0o600
    assert (root / "backups" / "sources" / SOURCE).read_text(encoding="utf-8") == "a contract"
    assert (root / "backups" / "data" / "lfs" / SOURCE).is_file()
