"""
Jess without its vault, and the reconnect checklist (tech §2.8, level 4; §6.1).

Jess's API, its worker's pass and the real `secrets` service, on a vault whose key is wrong, then on a new one.
"""

import io
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands.backups import off_site
from jess.commands.secrets import reconnect
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.secret_events import record_pass
from jess_secrets.crypto import new_key
from jess_secrets.errors import State
from jess_secrets.key_file import read_key, replace_key, write_key
from jess_secrets.main import create_key, new_vault
from jess_secrets.settings import SecretsSettings, ServiceSettings, VaultSettings
from jess_secrets.vault import Vault
from shared.forward_contract import ForwardRequest
from shared.secrets_contract import VALUE_MEDIA_TYPE, Kind
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.fake_bucket import BUCKET, FakeBucket
from tests.secrets_service import HOST, client_of, details, service

GOOD = "sk-good"
_BUCKET = FakeBucket()
VALUE_HEADERS = {"Origin": ADDRESS, "X-Jess-CSRF": "1", "Content-Type": VALUE_MEDIA_TYPE}


def _files(root: Path) -> SecretsSettings:
    for name in ("vault", "vault-key"):
        (root / name).mkdir(parents=True)
    return SecretsSettings.model_construct(
        vault=VaultSettings(
            file=root / "vault" / "vault.db", key_file=root / "vault-key" / "master.key", backups=root / "backups"
        ),
        service=ServiceSettings(token_file=root / "token"),
    )


def _outside(request: httpx2.Request) -> httpx2.Response:
    if request.url.host == BUCKET.address:
        return _BUCKET(request)
    return httpx2.Response(200 if request.headers["authorization"] == f"Bearer {GOOD}" else 401)


async def _try_key(client: SecretsClient, user: UUID, secret: SecretView) -> bool:
    request = ForwardRequest(
        user=user, connection=secret.connection, secret_id=secret.id, method="GET", url=f"https://{HOST}/key"
    )
    return (await client.forward(request)).status == 200


@dataclass
class Jess:
    app: FastAPI
    api: AsyncClient
    database: Database
    user: UUID
    files: SecretsSettings
    folder: Path
    clients: list[SecretsClient] = field(default_factory=list[SecretsClient])

    def start_secrets(self) -> Vault:
        """`secrets` starts, with the vault and the key on disk."""
        assert create_key(self.files) == 0
        vault = Vault.open(self.files.vault.file, read_key(self.files.vault.key_file))
        self.app.state.secrets = client_of(service(vault, _outside), self.folder)
        self.clients.append(self.app.state.secrets)
        return vault

    async def look(self) -> None:
        await record_pass(self.database, self.app.state.secrets)

    async def ready(self, connection: str = "openrouter") -> bool:
        async with self.database.transaction(user_id=self.user) as session:
            return await reconnect.needs_secret(connection, "the key").present(session)

    async def states(self) -> dict[str, str]:
        listed = (await self.api.get("/api/secrets")).json()
        return {
            each["name"]: "back" if each["back_at"] else "missing" if each["missing_since"] else "" for each in listed
        }

    async def open_field(self, secret_id: UUID) -> Response:
        return await self.api.post(f"/api/secrets/{secret_id}/fields", headers=write_headers(), json={})

    async def enter(self, secret_id: UUID, value: str) -> dict[str, Any]:
        return await self._save(await self.open_field(secret_id), value)

    async def set_up_bucket(self) -> dict[str, Any]:
        opened = await self.api.post("/api/backups/bucket/fields", headers=write_headers())
        return await self._save(opened, BUCKET.model_dump_json())

    async def _save(self, opened: Response, value: str) -> dict[str, Any]:
        saved = await self.api.post(opened.json()["path"], headers=VALUE_HEADERS, content=value.encode())
        assert saved.status_code == 200, saved.text
        return saved.json()

    async def try_it(self, secret_id: UUID) -> Response:
        return await self.api.post(f"/api/secrets/{secret_id}/try", headers=write_headers())

    async def kit_card(self) -> UUID | None:
        week = (await self.api.get("/api/decisions")).json()["this_week"]
        return next((card["id"] for card in week if card["kind"] == "recovery_kit.save"), None)

    async def save_kit(self, vault: Vault) -> None:
        code = vault.write_kit("").split()[-1]
        checked = await self.api.post("/api/recovery-kit/check", headers=write_headers(), json={"check_code": code})
        assert checked.status_code == 200


@pytest.fixture
async def jess(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Jess]:
    monkeypatch.setattr(reconnect, "TESTS", {"openrouter": _try_key, "backups": off_site.bucket_works})
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    app = create_app(settings)
    await app.state.secrets.close()
    async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as client:
        jess = Jess(app, client, database, user_id, _files(tmp_path / "srv é"), tmp_path)
        yield jess
    for each in jess.clients:
        await each.close()
    await app.state.database.close()


async def _with_a_wrong_key(jess: Jess) -> tuple[UUID, UUID, bytes]:
    """A key and the bucket's saved, with the kit, then the vault under a wrong key. Also the right one."""
    vault = jess.start_secrets()
    key = vault.store(user=jess.user, details=details(), value=GOOD)
    bucket = vault.store(
        user=jess.user,
        details=details("backups", Kind.BUCKET_KEY, name="Backup bucket key"),
        value=BUCKET.model_dump_json(),
    )
    await jess.look()
    await jess.save_kit(vault)
    right = read_key(jess.files.vault.key_file)
    assert right is not None
    assert await jess.ready()
    replace_key(jess.files.vault.key_file, new_key())
    assert jess.start_secrets().state is State.WRONG_KEY
    await jess.look()
    return key, bucket, right


async def test_with_a_wrong_key_jess_answers_and_every_secret_is_to_bring_back(jess: Jess) -> None:
    key, _, right = await _with_a_wrong_key(jess)
    await jess.look()

    assert await jess.states() == {"OpenRouter key": "missing", "Backup bucket key": "missing"}
    assert (await jess.api.get("/api/vault")).json() == {"state": "cannot_open"}
    assert not await jess.ready()
    refused = await jess.open_field(key)
    assert (refused.status_code, refused.json()["error"]) == (503, "vault_cannot_open")
    entries = [entry["summary"] for entry in (await jess.api.get("/api/activity")).json()["entries"]]
    assert len([entry for entry in entries if "2 keys" in entry]) == 1

    # The right key is found: everything is as it was, with nothing to enter
    replace_key(jess.files.vault.key_file, right)
    jess.start_secrets()
    await jess.look()
    assert (await jess.states(), await jess.ready()) == ({"OpenRouter key": "", "Backup bucket key": ""}, True)


async def test_a_vault_that_does_not_answer_lost_nothing(jess: Jess) -> None:
    jess.start_secrets().store(user=jess.user, details=details(), value=GOOD)
    await jess.look()
    jess.app.state.secrets._token_file = Path("nowhere")  # noqa: SLF001

    with pytest.raises(Exception, match="doesn't answer"):
        await jess.look()

    assert (await jess.states(), await jess.ready()) == ({"OpenRouter key": ""}, True)
    assert (await jess.api.get("/api/vault")).json() == {"state": "unavailable"}


async def test_in_a_new_vault_a_key_is_back_only_once_its_service_takes_it(
    jess: Jess, monkeypatch: pytest.MonkeyPatch
) -> None:
    key, bucket, _ = await _with_a_wrong_key(jess)
    assert new_vault(jess.files, io.StringIO()) == 0
    vault = jess.start_secrets()
    await jess.look()
    assert await jess.states() == {"OpenRouter key": "missing", "Backup bucket key": "missing"}

    await jess.enter(key, "sk-mistyped")
    await jess.look()
    refused = await jess.try_it(key)
    assert (refused.status_code, refused.json()["error"], await jess.ready()) == (422, "key_refused", False)

    saved = await jess.enter(key, GOOD)
    # The same secret, for the same places
    assert (saved["id"], saved["allowed_hosts"]) == (str(key), [HOST])
    with monkeypatch.context() as untested:
        untested.setattr(reconnect, "TESTS", {})
        assert (await jess.try_it(key)).json()["error"] == "no_test"
    assert not await jess.ready()
    assert (await jess.try_it(key)).status_code == 200
    await jess.look()
    assert (await jess.states(), await jess.ready()) == (
        {"OpenRouter key": "back", "Backup bucket key": "missing"},
        True,
    )

    # The bucket's key is in the kit: a new version to save, though this vault's first was
    await jess.save_kit(vault)
    assert await jess.kit_card() is None
    saved = await jess.set_up_bucket()
    await jess.look()
    assert await jess.kit_card() is not None
    # The same secret, for where the bucket is now; its setup tested it, so it is back at once
    assert (saved["id"], saved["allowed_hosts"]) == (str(bucket), [BUCKET.address])
    assert await jess.states() == {"OpenRouter key": "back", "Backup bucket key": "back"}
    assert await jess.ready("backups")


async def test_the_new_vaults_kit_is_asked_for_though_the_old_ones_was_saved(jess: Jess) -> None:
    await jess.save_kit(jess.start_secrets())
    await jess.look()
    replace_key(jess.files.vault.key_file, new_key())
    assert new_vault(jess.files, io.StringIO()) == 0
    jess.start_secrets()

    await jess.look()

    assert await jess.kit_card() is not None


async def test_a_lost_secret_deleted_leaves_the_checklist(jess: Jess) -> None:
    key, _, _ = await _with_a_wrong_key(jess)
    assert new_vault(jess.files, io.StringIO()) == 0
    jess.start_secrets()

    assert (await jess.api.delete(f"/api/secrets/{key}", headers=write_headers())).status_code == 200

    assert await jess.states() == {"Backup bucket key": "missing"}


@pytest.mark.parametrize("problem", ["wrong-key", "key-missing", "damaged"])
def test_a_new_vault_keeps_the_old_one_which_opens_again_once_put_back(tmp_path: Path, problem: str) -> None:
    files = _files(tmp_path / "srv é")
    file, key_file = files.vault.file, files.vault.key_file
    write_key(key_file, key := new_key())
    user = UUID("01900000-0000-7000-8000-000000000001")
    secret_id = Vault.open(file, key).store(user=user, details=details(), value=GOOD)
    if problem == "damaged":
        file.write_bytes(b"not a vault" * 100)
    else:
        key_file.unlink()
    if problem == "wrong-key":
        write_key(key_file, new_key())
    # Left by a crash: SQLite would apply it to the new vault
    journal = file.with_name("vault.db-journal")
    journal.write_bytes(b"left by a crash")
    before = file.read_bytes()

    assert new_vault(files, io.StringIO()) == 0

    fresh = Vault.open(file, read_key(key_file))
    assert (fresh.state, fresh.held(user), read_key(key_file) == key) == (State.OPEN, [], False)
    (old,) = (path for path in file.parent.glob("vault.db.*") if not path.name.endswith("-journal"))
    assert old.read_bytes() == before
    assert not journal.exists()
    assert len(list(key_file.parent.glob("master.key.*"))) == (0 if problem == "key-missing" else 1)
    if problem != "damaged":
        old.with_name(f"{old.name}-journal").unlink(missing_ok=True)
        old.replace(file)
        assert Vault.open(file, key).use(secret_id, user=user, connection="openrouter").value == GOOD


def test_a_vault_that_opens_is_never_set_aside(tmp_path: Path) -> None:
    files, err = _files(tmp_path / "srv é"), io.StringIO()
    assert create_key(files) == 0
    key = read_key(files.vault.key_file)
    Vault.open(files.vault.file, key)

    assert new_vault(files, err) == 1

    assert "the vault opens" in err.getvalue()
    assert read_key(files.vault.key_file) == key
    assert [path.name for path in files.vault.file.parent.iterdir()] == ["vault.db"]
