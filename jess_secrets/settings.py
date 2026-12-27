"""
The settings of `secrets`.

From the YAML file `CONFIG_YAML_PATH` names, as for Jess (shared.core.config): jess_secrets/config/config.prod.yaml in
the image. None has a default that could open the vault to anyone.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Self

from pydantic import Field, HttpUrl, model_validator

from shared.core.app_environment import AppEnvironment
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


class EgressSettings(Section):
    """The way out of the sandbox (tech §1.4)."""

    # The credential the proxy calls with. Missing or empty: no run gets a way out
    token_file: Path
    # Where the key that signs the runs' tokens is, made by `create-egress-keys`
    signing_key_folder: Path
    # The proxy's folder and the sandbox's, which that step alone mounts here
    proxy_folder: Path
    sandbox_folder: Path


class WebSettings(Section):
    # Jess's address, JESS_ADDRESS in config/.env, as for `jess` (jess/settings.py). None: nothing can be confirmed with
    # a passkey, which is bound to it
    address: HttpUrl | None = None

    def relying_party(self) -> RelyingParty | None:
        if self.address is None or self.address.host is None:
            return None
        return RelyingParty(id=self.address.host, origin=str(self.address).rstrip("/"))


class GoogleSettings(Section):
    """Another Google than Google's own: the end-to-end tests' fake one."""

    # What answers for Google's hosts, as `secrets` reaches it
    address: HttpUrl
    # Its sign-in page, as the browser reaches it
    sign_in: HttpUrl


class OpenRouterSettings(Section):
    """Another OpenRouter than OpenRouter's own: the end-to-end tests' fake one."""

    # What answers for OpenRouter's host, as `secrets` reaches it
    address: HttpUrl


class PushSettings(Section):
    """Another push service than the browsers' own: the end-to-end tests' fake one."""

    # What answers for the push services' hosts, as `secrets` reaches it
    address: HttpUrl


class SecretsSettings(Settings):
    web: WebSettings = WebSettings()
    # None, always outside the end-to-end tests' stack: Google itself, OpenRouter itself, the browsers' push services
    google: GoogleSettings | None = None
    openrouter: OpenRouterSettings | None = None
    push: PushSettings | None = None
    vault: VaultSettings
    service: ServiceSettings
    # None: no run gets a way out of the sandbox
    egress: EgressSettings | None = None

    @model_validator(mode="after")
    def _only_the_tests_have_fakes(self) -> Self:
        """Whoever answers for them gets the sign-ins, the model key or where your devices are: `secrets` doesn't start with one elsewhere."""
        if self.app_environment is AppEnvironment.TEST:
            return self
        for name in ("google", "openrouter", "push"):
            if getattr(self, name) is not None:
                msg = f"{name} is for the end-to-end tests' stack only: remove it"
                raise ValueError(msg)
        return self
