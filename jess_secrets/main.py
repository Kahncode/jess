"""
`python -m jess secrets [serve | create-key | recovery-kit | rotate-key | new-vault | healthcheck]`: the commands of the `secrets` container.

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
- `healthcheck`: exit 0 when `/health` answers on the service's port, the container's health check.
"""

import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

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

_HEALTH_TIMEOUT_SECONDS = 3
_MAX_KIT_CHARACTERS = 64 * 1024


def main(command: str) -> int:
    settings = SecretsSettings.load()
    if command == "healthcheck":
        return healthcheck(settings)
    # These configure no logging: the first prints the master key where logs would go
    if command == "recovery-kit":
        return recovery_kit(settings, sys.stdin, sys.stdout, sys.stderr)
    if command == "rotate-key":
        return rotate_key(settings, sys.stderr)
    if command == "new-vault":
        return new_vault(settings, sys.stderr)
    configure_logging(settings)
    if command == "create-key":
        return create_key(settings)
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
        uvicorn.run(
            create_app(vault, token, settings.vault.backups),
            host=service.host,
            port=service.port,
            loop=UVICORN_LOOP,
            log_config=None,
        )
    return 0


def _service_token(path: Path) -> SecretStr | None:
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return SecretStr(token) if token else None


def healthcheck(settings: SecretsSettings) -> int:
    url = f"http://127.0.0.1:{settings.service.port}/health"
    try:
        with urllib.request.urlopen(url, timeout=_HEALTH_TIMEOUT_SECONDS) as response:
            return 0 if response.status == 200 else 1  # noqa: PLR2004
    except OSError:
        return 1
