"""
The settings of `secrets`.

From the YAML file `CONFIG_YAML_PATH` names, as for Jess (shared.core.config): jess_secrets/config/config.prod.yaml in
the image. None has a default that could open the vault to anyone.
"""

from dataclasses import dataclass
from pathlib import Path

from pydantic import Field, HttpUrl

from shared.core.config import Section, Settings


@dataclass(frozen=True)
class RelyingParty:
    """Jess's address, which passkeys are bound to: its host, and the whole of it."""

    id: str
    origin: str


class VaultSettings(Section):
    # The vault's SQLite file, in vault/ (tech §1.13)
    file: Path
    # The master key, in its own folder of config/, mounted read-only (tech §6.1)
    key_file: Path
    # The local backups (tech §2.8): the vault's snapshots go to vault/ in it, and the bucket gets all of it
    backups: Path


class ServiceSettings(Section):
    host: str = "127.0.0.1"
    port: int = Field(default=8082, ge=1, le=65535)
    # The file holding the credential `jess` calls with. Missing or empty: `secrets` doesn't start
    token_file: Path


class WebSettings(Section):
    # Jess's address, JESS_ADDRESS in config/.env, as for `jess` (jess/settings.py). None: nothing can be confirmed with
    # a passkey, which is bound to it
    address: HttpUrl | None = None

    def relying_party(self) -> RelyingParty | None:
        if self.address is None or self.address.host is None:
            return None
        return RelyingParty(id=self.address.host, origin=str(self.address).rstrip("/"))


class SecretsSettings(Settings):
    web: WebSettings = WebSettings()
    vault: VaultSettings
    service: ServiceSettings
