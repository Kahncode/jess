"""The updater's calls outside the host: the registry's tags, the admin API's token, the timer, the folders."""

import http.server
import json
import threading
from collections.abc import Iterator, Sequence
from contextlib import nullcontext
from pathlib import Path

import pytest
from install_fakes import FakeMachine
from jess_host.install import apparmor, layout
from jess_host.install.machine import Completed, InstallError
from jess_host.update import api, registry, timer
from jess_host.update.folders import repair
from jess_host.update.images import parse_images
from jess_host.update.ports import Answer, Mode, Pause, Release, UpdateError
from jess_host.update.system import SystemInstance

TOKEN = "an-updater-token-of-the-test"  # noqa: S105 - invented
PULL_TOKEN = "a-pull-token"  # noqa: S105 - invented
# What the admin API received for updates: method, path and JSON body
RECEIVED: list[tuple[str, str, object]] = []


class Handler(http.server.BaseHTTPRequestHandler):
    """A registry that wants a pull token and pages its tags, and the admin API, which wants the updater's token."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base class's name
        pass

    def _answer(self, code: int, body: object, headers: dict[str, str] | None = None) -> None:
        self.send_response(code)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self) -> None:
        port = self.headers["Host"].rsplit(":", 1)[1]
        authorization = self.headers.get("Authorization")
        if self.path.startswith("/token?"):
            assert "scope=repository%3Ajess%3Apull" in self.path
            self._answer(200, {"token": PULL_TOKEN})
        elif self.path.startswith("/v2/jess/tags/list") and authorization != f"Bearer {PULL_TOKEN}":
            challenge = f'Bearer realm="http://127.0.0.1:{port}/token",service="test",scope="repository:jess:pull"'
            self._answer(401, {}, {"WWW-Authenticate": challenge})
        elif self.path == f"/v2/jess/tags/list?n={registry.PAGE}":
            self._answer(200, {"tags": ["0.1.0", "latest"]}, {"Link": '</v2/jess/tags/list?last=latest>; rel="next"'})
        elif self.path == "/v2/jess/tags/list?last=latest":
            self._answer(200, {"tags": ["0.2.0"]})
        else:
            self.do_POST()

    def do_POST(self) -> None:
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            self._answer(401, {"detail": "The updater's token is required"})
        elif self.path.startswith("/admin/updates/"):
            length = int(self.headers.get("Content-Length") or 0)
            RECEIVED.append((self.command, self.path, json.loads(self.rfile.read(length)) if length else None))
            self._answer(200, {"mode": "ask", "answer": "install", "recorded": True})
        else:
            self._answer(200, {"pause": "read_only", "changed_at": "2026-12-19T03:00:00Z", "running_jobs": 0})


@pytest.fixture(scope="module")
def port() -> Iterator[int]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def test_the_tags_come_from_every_page_with_a_pull_token(port: int) -> None:
    assert registry.tags(f"127.0.0.1:{port}/jess") == ["0.1.0", "latest", "0.2.0"]


def test_the_admin_api_gets_the_token_and_a_refusal_never_shows_it(port: int, tmp_path: Path) -> None:
    token_file = tmp_path / "secrets é" / "updater_token"
    token_file.parent.mkdir()
    token_file.write_text(f"{TOKEN}\n", encoding="utf-8")
    assert api.Admin(port, token_file).status("/read-only", "POST").pause is Pause.READ_ONLY

    token_file.write_text("a-wrong-token-of-the-test\n", encoding="utf-8")
    with pytest.raises(UpdateError) as refused:
        api.Admin(port, token_file).call("POST", "/resume")
    assert "401" in str(refused.value)
    assert "a-wrong-token" not in str(refused.value)


def test_updates_that_ask_first_go_through_the_admin_api_with_the_token(port: int, tmp_path: Path) -> None:
    token_file = tmp_path / "secrets é" / "updater_token"
    token_file.parent.mkdir()
    token_file.write_text(f"{TOKEN}\n", encoding="utf-8")
    updates = api.Updates(api.Admin(port, token_file))
    target = Release("0.2.0", f"ghcr.io/kahncode/jess@sha256:{'2' * 64}")
    result: dict[str, str | None] = {"id": "an id", "outcome": "updated", "version": "0.2.0", "reason": None}

    assert updates.mode() is Mode.ASK
    updates.offer(target, "0.1.0", "Features\n- faster")
    assert updates.answer(target) is Answer.INSTALL
    updates.report(result)

    assert RECEIVED[-4:] == [
        ("GET", "/admin/updates/mode", None),
        (
            "POST",
            "/admin/updates/offers",
            {"version": "0.2.0", "image": target.image, "running_version": "0.1.0", "notes": "Features\n- faster"},
        ),
        ("GET", f"/admin/updates/offers/0.2.0?image=ghcr.io%2Fkahncode%2Fjess%40sha256%3A{'2' * 64}", None),
        ("POST", "/admin/updates/results", result),
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("nightly", None),
        ("15m", 15),
        ("2h", 120),
        ("5m", 5),
        ("4m", InstallError),
        ("often", InstallError),
    ],
)
def test_the_update_setting_is_nightly_or_every_5_minutes_or_more(
    value: str | None, expected: int | type[Exception] | None
) -> None:
    if isinstance(expected, type):
        with pytest.raises(expected):
            timer.minutes(value)
    else:
        assert timer.minutes(value) == expected


def test_a_shared_folder_with_the_wrong_owner_or_mode_is_repaired_and_reported() -> None:
    root = Path("/srv/jess é")
    machine = FakeMachine(users={"root": (0, 0), "jess": (990, 990)}, groups={"root": 0, "jess": 990})
    ids = layout.ids(machine)
    for spec in layout.FOLDERS:
        machine.folders[root / spec.relative] = (ids.uid(spec.user), ids.gid(spec.group), spec.mode)  # type: ignore[assignment]
    machine.folders[root / "data"] = (0, 990, 0o775)

    fixed = repair(machine, root)

    assert machine.folders[root / "data"] == (990, 990, 0o2770)
    assert fixed == [f"Fix the owner and mode of {root / 'data'}"]
    assert repair(machine, root) == []


def test_the_sandbox_s_profile_is_loaded_again_when_it_isn_t_and_replaced_when_it_changed() -> None:
    machine = FakeMachine(users={"root": (0, 0), "jess": (990, 990)}, groups={"root": 0, "jess": 990})
    machine.write_file(apparmor.ENABLED, b"Y\n", user=0, group=0, mode=0o444)
    root = Path("/srv/jess é")
    machine.tools.discard("apparmor_parser")
    with pytest.raises(UpdateError, match="install apparmor"):
        repair(machine, root)

    machine.tools.add("apparmor_parser")
    machine.files.pop(apparmor.TARGET)
    repair(machine, root)
    assert machine.files[apparmor.TARGET].content == apparmor.SOURCE.read_bytes()
    assert repair(machine, root) == []

    del machine.files[apparmor.LOADED]  # unloaded since
    assert len(repair(machine, root)) == 1
    machine.files[apparmor.TARGET].content = b"an older release's"
    assert len(repair(machine, root)) == 2
    assert repair(machine, root) == []


def test_only_the_repository_s_images_with_a_digest_are_listed() -> None:
    digest = "sha256:" + "a" * 64
    lines = [
        {"Repository": "ghcr.io/kahncode/jess", "Tag": "0.2.0", "Digest": digest},
        {"Repository": "ghcr.io/kahncode/jess", "Tag": "<none>", "Digest": digest},
        {"Repository": "ghcr.io/kahncode/jess", "Tag": "dev", "Digest": "<none>"},
        {"Repository": "ghcr.io/kahncode/jess-other", "Tag": "1", "Digest": "sha256:" + "b" * 64},
    ]
    listed = "\n".join(json.dumps(line) for line in lines)

    [image] = parse_images(listed, "ghcr.io/kahncode/jess")

    assert image.digest == digest
    assert image.references == ("ghcr.io/kahncode/jess:0.2.0", f"ghcr.io/kahncode/jess@{digest}")


@pytest.mark.parametrize(
    ("stderr", "fails"),
    [("Error response from daemon: No such image: x", False), ("conflict: image is being used", True)],
    ids=["already-gone", "in-use"],
)
def test_an_image_reference_already_gone_counts_as_removed(
    stderr: str,
    fails: bool,  # noqa: FBT001
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Refusing(FakeMachine):
        def run(self, argv: Sequence[str], **_: object) -> Completed:  # noqa: ARG002
            return Completed(1, "", stderr)

    instance = SystemInstance(tmp_path)
    monkeypatch.setattr(instance, "machine", Refusing())

    with pytest.raises(UpdateError) if fails else nullcontext():
        instance.remove_image("ghcr.io/kahncode/jess@sha256:" + "a" * 64)


@pytest.mark.parametrize("interrupted_at", [None, 1, 2, 3], ids=lambda at: f"rename-{at}" if at else "whole")
def test_no_snapshot_has_the_vault_s_master_key_and_a_rollback_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interrupted_at: int | None
) -> None:
    root, snapshot = tmp_path / "jess é", tmp_path / "snapshot é"
    config = root / "config"
    (config / "vault-key").mkdir(parents=True, mode=0o700)
    (config / "vault-key" / "master.key").write_text("the only key", encoding="utf-8")
    (config / ".env").write_text("JESS_IMAGE=old\n", encoding="utf-8")
    config.chmod(0o750)
    instance = SystemInstance(root)

    instance.copy_config(snapshot)
    assert [path.name for path in snapshot.rglob("*")] == [".env"]
    assert snapshot.stat().st_mode == config.stat().st_mode

    (config / ".env").write_text("JESS_IMAGE=new\n", encoding="utf-8")
    if interrupted_at is not None:
        _interrupt_rename(monkeypatch, interrupted_at)
        with pytest.raises(KeyboardInterrupt):
            instance.restore_config(snapshot)
        monkeypatch.undo()
        # The next start repairs the folders first
        (config / "vault-key").mkdir(parents=True, exist_ok=True)
    instance.restore_config(snapshot)

    assert (config / "vault-key" / "master.key").read_text(encoding="utf-8") == "the only key"
    assert (config / ".env").read_text(encoding="utf-8") == "JESS_IMAGE=old\n"
    assert [path.name for path in root.iterdir()] == ["config"]


def _interrupt_rename(monkeypatch: pytest.MonkeyPatch, at: int) -> None:
    rename, calls = Path.rename, 0

    def interrupted(self: Path, target: Path) -> Path:
        nonlocal calls
        calls += 1
        if calls == at:
            raise KeyboardInterrupt
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", interrupted)
