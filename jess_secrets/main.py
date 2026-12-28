"""
`python -m jess secrets [serve | create-key | recovery-kit | rotate-key | new-vault | expect-passkey | fetch | write-rules | mail-rules | create-egress-keys | egress-rules | push-rules]`: the commands of the `secrets` container.

- `serve` (the default): check the key file, open the vault and serve `jess_secrets.api`. A key file that fails its
  checks, or no service credential, stops it with exit code 1. A missing or wrong key, or a damaged vault, doesn't:
  it serves in the "vault can't be opened" mode, which `/health` reports, so Jess starts without its secrets
  (tech §2.8, level 4).
- `create-key`: the one-shot step before `serve`, the only one that mounts the key's folder read-write. It writes a
  new master key when there is none and the vault holds no encrypted value: on the first start only. When values
  exist and the key is missing, it never writes one, so a lost key can't silently orphan the vault (tech §6.1).
- `recovery-kit`: the recovery kit, on the standard output, for `jess recovery-kit` on the host, which gives the last one
  it wrote on the standard input (`jess_secrets.kit`).
- `rotate-key`: a new master key, in a one-shot container of its own while `serve` is stopped, for `jess rotate-key`
  (`jess_secrets.rotation`).
- `new-vault`: a new, empty vault in the place of one that can't be opened, which is kept beside it, for
  `jess new-vault` on the host, in the same one-shot container (`jess_secrets.fresh`).
- `expect-passkey`: the next passkey created may confirm going back to a time, for `jess setup-code` on the host
  (`jess_secrets.passkeys`).
- `fetch`: backups brought back from the bucket, in a one-shot container of its own, for `jess go-back`,
  `jess restore` and its monthly test on the host (`jess_secrets.fetch`).
- `write-rules`: whether this release's broker refuses each write to a calendar it must, as JSON, for
  `jess doctor --security` (`jess_secrets.google.probe`). It needs neither the vault nor the network.
- `mail-rules`: the same of what it must refuse to a mailbox (`jess_secrets.google.mail_probe`).
- `create-egress-keys`: the one-shot step that makes the proxy's certificate authority and the key of the runs' tokens,
  on the first start (`jess_secrets.egress.keys`).
- `egress-rules`: whether `secrets` refuses a run each way out of the sandbox it must, as JSON, for the same check
  (`jess_secrets.egress.probe`).
- `push-rules`: whether `secrets` keeps the notifications' key to itself and sends them to push services alone, as JSON,
  for the same check (`jess_secrets.push.probe`).
"""

import asyncio
import json
import sqlite3
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from pydantic import SecretStr

from jess_secrets.crypto import new_key
from jess_secrets.errors import DamagedSecretError, State, VaultClosedError, VaultError
from jess_secrets.fresh import VaultOpensError, start_again
from jess_secrets.key_file import KeyFileError, read_key, write_key
from jess_secrets.rotation import rotate
from jess_secrets.settings import SecretsSettings
from jess_secrets.store import has_encrypted_values, vault_lock
from jess_secrets.vault import Vault
from shared.core.logging import configure_logging, get_logger
from shared.secrets_contract import Bucket

if TYPE_CHECKING:
    from jess_secrets.api import Proxy

# Where a one-shot of `fetch` has the folder to fill
FETCHED = Path("/fetched")
_MAX_KIT_CHARACTERS = 64 * 1024


def main(command: str) -> int:
    settings = SecretsSettings.load()
    # These configure no logging: the first prints the master key where logs would go
    unlogged: dict[str, Callable[[], int]] = {
        "recovery-kit": lambda: recovery_kit(settings, sys.stdin, sys.stdout, sys.stderr),
        "rotate-key": lambda: rotate_key(settings, sys.stderr),
        "new-vault": lambda: new_vault(settings, sys.stderr),
        "expect-passkey": lambda: expect_passkey(settings, sys.stderr),
        "fetch": lambda: fetch(settings, FETCHED, sys.stdin, sys.stdout, sys.stderr),
        "write-rules": lambda: write_rules(sys.stdout),
        "mail-rules": lambda: mail_rules(sys.stdout),
        "egress-rules": lambda: egress_rules(sys.stdout),
        "push-rules": lambda: push_rules(sys.stdout),
    }
    if command in unlogged:
        return unlogged[command]()
    configure_logging(settings)
    if command == "create-key":
        return create_key(settings)
    if command == "create-egress-keys":
        return create_egress_keys(settings)
    return serve(settings)


def create_key(settings: SecretsSettings) -> int:
    log = get_logger()
    path = settings.vault.key_file
    try:
        if read_key(path) is not None:
            log.info("The vault's key file is in place", key_file=str(path))
            return 0
    except KeyFileError as error:
        log.error("The vault's key file fails its checks", problem=str(error))  # noqa: TRY400 - no traceback needed
        return 1
    if has_encrypted_values(settings.vault.file):
        # Not a failure of this step: `secrets` starts and says the vault can't be opened
        log.error("The vault holds encrypted values and its key is missing: no new key is made", key_file=str(path))
        return 0
    write_key(path, new_key())
    log.info("Made the vault's master key: save it in the recovery kit", key_file=str(path))
    return 0


def create_egress_keys(settings: SecretsSettings) -> int:
    from jess_secrets.egress.keys import create_keys  # noqa: PLC0415 - for this command alone

    if (egress := settings.egress) is None:
        get_logger().error("The settings name no folder for the proxy's keys")
        return 1
    try:
        create_keys(egress.proxy_folder, egress.signing_key_folder, egress.sandbox_folder)
    except (KeyFileError, OSError) as error:
        get_logger().error("The proxy's keys can't be made", problem=str(error))
        return 1
    return 0


def recovery_kit(settings: SecretsSettings, last: TextIO, out: TextIO, err: TextIO) -> int:
    given = "" if last.isatty() else last.read(_MAX_KIT_CHARACTERS)
    try:
        with vault_lock(settings.vault.file):
            kit = Vault.open(settings.vault.file, read_key(settings.vault.key_file)).write_kit(given)
    except (KeyFileError, VaultError, OSError) as error:
        err.write(f"{_reason(error)}\n")
        return 1
    out.write(kit)
    out.flush()
    return 0


def rotate_key(settings: SecretsSettings, err: TextIO) -> int:
    return _alone(lambda: rotate(settings.vault.file, settings.vault.key_file), err)


def new_vault(settings: SecretsSettings, err: TextIO) -> int:
    return _alone(lambda: start_again(settings.vault.file, settings.vault.key_file), err)


def expect_passkey(settings: SecretsSettings, err: TextIO) -> int:
    from jess_secrets.passkeys import expect  # noqa: PLC0415 - WebAuthn, for the commands that need it

    try:
        with vault_lock(settings.vault.file):
            expect(settings.vault.file, datetime.now(UTC))
    except (VaultError, OSError, sqlite3.Error) as error:
        err.write(f"{_reason(error)}\n")
        return 1
    return 0


def fetch(settings: SecretsSettings, to: Path, asked: TextIO, out: TextIO, err: TextIO) -> int:
    from jess_secrets import fetch as fetching  # noqa: PLC0415 - the bucket, for the commands that need it
    from jess_secrets.broker import new_client  # noqa: PLC0415
    from jess_secrets.s3 import S3Error  # noqa: PLC0415

    def saved() -> tuple[Bucket, bytes | None]:
        with vault_lock(settings.vault.file):
            key = read_key(settings.vault.key_file)
            return Vault.open(settings.vault.file, key).bucket(), key

    async def run() -> fetching.Fetched:
        async with new_client() as client:
            return await fetching.fetch(fetching.Asked.model_validate_json(asked.read()), to, client, saved)

    try:
        found = asyncio.run(run())
    except S3Error as error:
        # S3's status and code, never the provider's words, which may quote what was sent
        err.write(f"the bucket refused, or didn't answer: {error}\n")
        return 1
    except (KeyFileError, VaultError, OSError) as error:
        err.write(f"{_reason(error)}\n")
        return 1
    out.write(found.model_dump_json() + "\n")
    return 0


def write_rules(out: TextIO) -> int:
    from jess_secrets.google.probe import probe  # noqa: PLC0415 - for this command alone

    out.write(json.dumps(asyncio.run(probe())) + "\n")
    return 0


def mail_rules(out: TextIO) -> int:
    from jess_secrets.google.mail_probe import probe  # noqa: PLC0415 - for this command alone

    out.write(json.dumps(asyncio.run(probe())) + "\n")
    return 0


def egress_rules(out: TextIO) -> int:
    from jess_secrets.egress.probe import probe  # noqa: PLC0415 - for this command alone

    out.write(json.dumps(probe()) + "\n")
    return 0


def push_rules(out: TextIO) -> int:
    from jess_secrets.push.probe import probe  # noqa: PLC0415 - for this command alone

    out.write(json.dumps(asyncio.run(probe())) + "\n")
    return 0


def _alone(change: Callable[[], None], err: TextIO) -> int:
    """Run what changes the vault's key while nothing else holds the vault, saying why when it can't."""
    try:
        change()
    except BlockingIOError:
        err.write("secrets is running: it must be stopped first\n")
        return 1
    except (KeyFileError, VaultError, OSError) as error:
        err.write(f"{_reason(error)}\n")
        return 1
    return 0


def _reason(error: Exception) -> str:
    if isinstance(error, VaultClosedError):
        return f"the vault can't be opened ({error.state})"
    if isinstance(error, VaultOpensError):
        return "the vault opens: there is nothing to start again"
    if isinstance(error, DamagedSecretError):
        return "a value in the vault is damaged: delete it in Jess, under Settings, Connections, then try again"
    return str(error) or type(error).__name__


def serve(settings: SecretsSettings) -> int:
    import uvicorn  # noqa: PLC0415 - only `serve` runs it

    from jess_secrets.api import create_app  # noqa: PLC0415
    from shared.core.event_loop import UVICORN_LOOP  # noqa: PLC0415

    log = get_logger()
    token = _service_token(settings.service.token_file)
    if token is None:
        log.error("No service credential: secrets won't start", token_file=str(settings.service.token_file))
        return 1
    service = settings.service
    # Held while it runs, and before the key is read: no rotation replaces the key it has in memory
    with vault_lock(settings.vault.file):
        try:
            key = read_key(settings.vault.key_file)
        except KeyFileError as error:
            log.error("The vault's key file fails its checks: secrets won't start", problem=str(error))  # noqa: TRY400
            return 1
        vault = Vault.open(settings.vault.file, key)
        if vault.state is not State.OPEN:
            log.error("The vault can't be opened: secrets runs without it", reason=vault.state)
        if settings.google is not None:
            log.warning(
                "Google is a fake one: this is the end-to-end tests' stack", address=str(settings.google.address)
            )
        if settings.openrouter is not None:
            log.warning(
                "OpenRouter is a fake one: this is the end-to-end tests' stack",
                address=str(settings.openrouter.address),
            )
        if settings.push is not None:
            log.warning("The push service is a fake one: this is the end-to-end tests' stack")
        rp = settings.web.relying_party()
        fakes = {"google": settings.google, "openrouter": settings.openrouter, "push": settings.push}
        uvicorn.run(
            create_app(vault, token, settings.vault.backups, rp=rp, proxy=_proxy(settings), **fakes),
            host=service.host,
            port=service.port,
            loop=UVICORN_LOOP,
            log_config=None,
        )
    return 0


def _proxy(settings: SecretsSettings) -> Proxy | None:
    from jess_secrets.api import Proxy  # noqa: PLC0415 - only `serve` runs it
    from jess_secrets.egress.keys import TOKENS_KEY  # noqa: PLC0415

    egress = settings.egress
    if egress is None or (credential := _service_token(egress.token_file)) is None:
        get_logger().warning("No credential for the sandbox's proxy: no run gets a way out")
        return None
    return Proxy(credential, egress.signing_key_folder / TOKENS_KEY)


def _service_token(path: Path) -> SecretStr | None:
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return SecretStr(token) if token else None
