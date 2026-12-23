"""The vault master key: its checks at every start, and never a new key over existing data (tech §6.1)."""

import os
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

import pytest
from httpx2 import ASGITransport, AsyncClient
from pydantic import SecretStr

from jess_secrets.api import create_app
from jess_secrets.crypto import new_key
from jess_secrets.errors import State
from jess_secrets.key_file import KeyFileError, read_key, write_key
from jess_secrets.main import create_key, serve
from jess_secrets.settings import SecretsSettings
from jess_secrets.vault import Vault
from tests.secrets_service import details

USER = UUID("01900000-0000-7000-8000-000000000001")


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SecretsSettings:
    root = tmp_path / "jess é"
    for folder in ("vault", "vault-key", "secrets"):
        (root / folder).mkdir(parents=True)
    (root / "secrets" / "secrets_token").write_text("service-credential", encoding="utf-8")
    config = root / "config.yaml"
    config.write_text(
        f'app_name: "Jess secrets (tests)"\napp_version: "0.0.0+test"\napp_environment: "local"\n'
        f'vault:\n  file: "{root / "vault" / "vault.db"}"\n  key_file: "{root / "vault-key" / "master.key"}"\n'
        f'  backups: "{root / "vault"}"\n'
        f'service:\n  token_file: "{root / "secrets" / "secrets_token"}"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("CONFIG_YAML_PATH", str(config))
    return SecretsSettings.load()


def _symlink(path: Path) -> None:
    target = path.with_name("elsewhere.key")
    write_key(target, new_key())
    path.symlink_to(target)


def _fifo(path: Path) -> None:
    os.mkfifo(path, 0o600)


def _key_with_mode(mode: int) -> Callable[[Path], None]:
    def make(path: Path) -> None:
        write_key(path, new_key())
        path.chmod(mode)

    return make


def _not_a_key(path: Path) -> None:
    path.write_bytes(b"not a key\n")
    path.chmod(0o400)


@pytest.mark.parametrize(
    "make",
    [_symlink, _key_with_mode(0o440), _key_with_mode(0o404), _key_with_mode(0o600 | 0o010), _fifo, _not_a_key],
    ids=["symlink", "group-readable", "others-readable", "group-executable", "fifo", "not-a-key"],
)
def test_a_key_file_that_fails_a_check_is_refused(tmp_path: Path, make: Callable[[Path], None]) -> None:
    path = tmp_path / "master é.key"
    make(path)

    with pytest.raises(KeyFileError):
        read_key(path)


def test_a_key_file_owned_by_another_user_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "master é.key"
    write_key(path, key := new_key())

    assert read_key(path) == key
    with pytest.raises(KeyFileError):
        read_key(path, owner=os.geteuid() + 1)


def test_secrets_does_not_start_with_a_key_file_that_fails_a_check(settings: SecretsSettings) -> None:
    _symlink(settings.vault.key_file)

    assert serve(settings) == 1
    assert create_key(settings) == 1


async def test_the_key_is_made_on_the_first_start_only_and_never_over_stored_values(settings: SecretsSettings) -> None:
    key_file = settings.vault.key_file
    assert create_key(settings) == 0
    key = read_key(key_file)
    assert key is not None
    assert create_key(settings) == 0
    assert read_key(key_file) == key
    Vault.open(settings.vault.file, key).store(user=USER, details=details("openrouter"), value="sk-1")

    key_file.unlink()
    assert create_key(settings) == 0

    assert not os.path.lexists(key_file)  # noqa: ASYNC240 - a file of the test's own folder
    vault = Vault.open(settings.vault.file, read_key(key_file))
    assert vault.state is State.KEY_MISSING
    async with AsyncClient(
        transport=ASGITransport(create_app(vault, SecretStr("t"), key_file.parent)), base_url="http://s"
    ) as client:
        health = await client.get("/health")
        body = {"user": str(USER), "secret": details().model_dump(mode="json")}
        refused = await client.post("/fields", headers={"Authorization": "Bearer t"}, json=body)
    assert health.json() == {"status": "ok", "vault": "cannot_open", "reason": "key_missing"}
    assert (refused.status_code, refused.json()) == (503, {"error": "vault_cannot_open", "reason": "key_missing"})


def test_a_vault_that_cant_be_read_never_gets_a_new_key(settings: SecretsSettings) -> None:
    settings.vault.file.write_bytes(b"not a database" * 100)

    assert create_key(settings) == 0

    assert not os.path.lexists(settings.vault.key_file)
