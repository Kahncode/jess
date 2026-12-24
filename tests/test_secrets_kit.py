"""The recovery kit and the vault's new master key: the kit restores the vault, and no interruption loses a value."""

import io
import json
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from uuid import UUID

import pytest
import uvicorn

from jess_secrets import api, main, rotation, store
from jess_secrets.crypto import new_key
from jess_secrets.errors import DamagedSecretError, InvalidValueError, State
from jess_secrets.key_file import read_key, replace_key, write_key
from jess_secrets.kit import WrongCodeError
from jess_secrets.main import recovery_kit, rotate_key, serve
from jess_secrets.settings import SecretsSettings, ServiceSettings, VaultSettings
from jess_secrets.vault import Vault
from shared.secrets_contract import Kind
from tests.secrets_service import details

USER = UUID("01900000-0000-7000-8000-000000000001")
BUCKET = {"address": "storage.example.com", "name": "jess-backups", "key_id": "K004", "key": "bucket-secret"}


@dataclass
class Server:
    """The vault's folder and the key's, as `secrets` and its one-shots mount them."""

    settings: SecretsSettings
    values: dict[UUID, str]

    @property
    def files(self) -> tuple[Path, Path]:
        return self.settings.vault.file, self.settings.vault.key_file

    def vault(self) -> Vault:
        file, key_file = self.files
        return Vault.open(file, read_key(key_file))

    def held(self) -> dict[UUID, str]:
        vault = self.vault()
        return {each: vault.use(each, user=USER, connection="openrouter").value for each in self.values}

    def kit(self, last: str = "") -> str:
        out, err = io.StringIO(), io.StringIO()
        assert recovery_kit(self.settings, io.StringIO(last), out, err) == 0, err.getvalue()
        return out.getvalue()


def _settings(root: Path) -> SecretsSettings:
    for name in ("vault", "vault-key"):
        (root / name).mkdir(parents=True)
    return SecretsSettings.model_construct(
        vault=VaultSettings(
            file=root / "vault" / "vault.db", key_file=root / "vault-key" / "master.key", backups=root / "backups"
        ),
        service=ServiceSettings(token_file=root / "token"),
    )


@pytest.fixture
def server(tmp_path: Path) -> Server:
    settings = _settings(tmp_path / "jess é")
    write_key(settings.vault.key_file, new_key())
    server = Server(settings, {})
    vault = server.vault()
    server.values = {vault.store(user=USER, details=details(), value=value): value for value in ("sk-1", "sk-2")}
    return server


def _code(kit: str) -> str:
    return kit.splitlines()[-1].removeprefix("Check code: ")


def _facts(kit: str) -> dict[str, str]:
    return dict(line.split(": ", 1) for line in kit.splitlines() if ": " in line)


def test_the_kit_and_a_copy_of_the_vault_restore_it_on_another_server(server: Server, tmp_path: Path) -> None:
    kit = server.kit()

    other = Server(_settings(tmp_path / "another é"), server.values)
    other.settings.vault.key_file.write_text(_facts(kit)["Vault key"], encoding="utf-8")
    other.settings.vault.key_file.chmod(0o400)
    other.settings.vault.file.write_bytes(server.settings.vault.file.read_bytes())

    assert other.held() == server.values
    # The version saved is still the current one
    assert other.kit(kit) == kit


def test_only_the_current_versions_code_marks_the_kit_saved(server: Server) -> None:
    vault = server.vault()
    with pytest.raises(WrongCodeError):
        vault.check_code("")
    first = server.kit()
    assert vault.recovery_kit().saved_at is None

    saved = vault.check_code(_code(first).lower())
    assert (saved.version, saved.saved_at is not None) == (1, True)
    # Shown again: the same kit, still saved
    assert server.kit(first) == first
    assert vault.recovery_kit() == saved

    # Its file is gone: its code can't be known again, so another version is made
    second = server.kit()
    assert (vault.recovery_kit().version, vault.recovery_kit().saved_at) == (2, None)
    with pytest.raises(WrongCodeError):
        vault.check_code(_code(first))
    assert vault.recovery_kit().saved_at is None
    assert vault.check_code(_code(second)).saved_at is not None
    assert _code(second).encode() not in server.settings.vault.file.read_bytes()


def test_a_bucket_added_changed_or_removed_makes_a_new_version_that_holds_it(server: Server) -> None:
    vault = server.vault()
    vault.check_code(_code(server.kit()))
    with pytest.raises(InvalidValueError):
        vault.store(user=USER, details=details("backups", Kind.BUCKET_KEY), value="the key alone")

    bucket = vault.store(user=USER, details=details("backups", Kind.BUCKET_KEY), value=json.dumps(BUCKET))
    assert (vault.recovery_kit().version, vault.recovery_kit().saved_at) == (2, None)
    facts = _facts(server.kit())
    assert [facts[f"Bucket {name}"] for name in ("address", "name", "key ID", "key")] == list(BUCKET.values())

    vault.replace(bucket, json.dumps(BUCKET | {"key": "bucket-again"}), user=USER)
    assert _facts(server.kit())["Bucket key"] == "bucket-again"
    vault.delete(bucket, user=USER)
    assert vault.recovery_kit().version == 4
    assert "Bucket" not in server.kit()


def test_a_rotation_leaves_only_the_new_key_and_makes_a_new_kit(server: Server) -> None:
    file, key_file = server.files
    old, first = read_key(key_file), server.kit()
    server.vault().check_code(_code(first))

    assert rotate_key(server.settings, io.StringIO()) == 0

    assert read_key(key_file) != old
    assert server.held() == server.values
    assert Vault.open(file, old).state is State.WRONG_KEY
    kit = server.vault().recovery_kit()
    assert (kit.version, kit.saved_at) == (2, None)
    assert _facts(server.kit(first))["Vault key"] == key_file.read_text(encoding="utf-8").strip()
    assert [path.name for path in key_file.parent.iterdir()] == ["master.key"]


class _KilledError(BaseException):
    """The process stops there: no handler may catch it."""


def _killed(*_: object) -> None:
    raise _KilledError


def _then_killed(path: Path, key: bytes) -> None:
    replace_key(path, key)
    raise _KilledError


@pytest.mark.parametrize(
    ("step", "stop", "replaced"),
    [("prepare_key_check", _killed, False), ("replace_key", _killed, False), ("replace_key", _then_killed, True)],
    ids=["encrypting", "before-the-key-file", "after-the-key-file"],
)
def test_an_interrupted_rotation_leaves_every_value_readable_with_the_key_file_there(
    server: Server,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
    stop: Callable[..., None],
    replaced: bool,  # noqa: FBT001
) -> None:
    old = read_key(server.settings.vault.key_file)
    with monkeypatch.context() as patch:
        patch.setattr(rotation, step, stop)
        with pytest.raises(_KilledError):
            rotation.rotate(*server.files)

    assert (read_key(server.settings.vault.key_file) == old) is not replaced
    assert server.held() == server.values
    assert server.vault().recovery_kit().version == (2 if replaced else 1)

    # What is saved since is kept by the next rotation too, which works
    server.values |= {server.vault().store(user=USER, details=details(), value="sk-3"): "sk-3"}
    rotation.rotate(*server.files)
    assert server.held() == server.values


@pytest.mark.parametrize("killed", [False, True], ids=["completed", "killed-after-the-key-file"])
def test_secrets_started_during_a_rotation_opens_the_vault_with_the_key_file_it_leaves(
    server: Server,
    monkeypatch: pytest.MonkeyPatch,
    killed: bool,  # noqa: FBT001
) -> None:
    server.settings.service.token_file.write_text("service-credential", encoding="utf-8")
    at_the_lock, served = Event(), list[State]()

    def lock(path: Path) -> AbstractContextManager[None]:
        at_the_lock.set()
        return store.vault_lock(path)

    def create_app(vault: Vault, _token: object, _backups: Path, *, rp: object, google: object) -> None:  # noqa: ARG001
        served.append(vault.state)

    monkeypatch.setattr(main, "vault_lock", lock)
    monkeypatch.setattr(api, "create_app", create_app)
    monkeypatch.setattr(uvicorn, "run", lambda *_, **__: None)

    with ThreadPoolExecutor(1) as threads:

        def replace_once_secrets_waits(path: Path, key: bytes) -> None:
            starting.append(threads.submit(serve, server.settings))
            assert at_the_lock.wait(5)
            (_then_killed if killed else replace_key)(path, key)

        starting = list[Future[int]]()
        monkeypatch.setattr(rotation, "replace_key", replace_once_secrets_waits)
        with pytest.raises(_KilledError) if killed else nullcontext():
            rotation.rotate(*server.files)
        assert starting[0].result(5) == 0

    assert served == [State.OPEN]
    assert server.held() == server.values


def test_a_rotation_is_refused_while_secrets_runs_or_with_a_damaged_value(server: Server) -> None:
    file, key_file = server.files
    old, err = read_key(key_file), io.StringIO()
    with store.vault_lock(file):
        assert rotate_key(server.settings, err) == 1
    assert "running" in err.getvalue()

    damaged = next(iter(server.values))
    with store.transaction(file) as db:
        db.execute("UPDATE secrets SET ciphertext = zeroblob(9) WHERE id = ?", (str(damaged),))
    with pytest.raises(DamagedSecretError):
        rotation.rotate(file, key_file)
    del server.values[damaged]
    assert (read_key(key_file), server.held()) == (old, server.values)
