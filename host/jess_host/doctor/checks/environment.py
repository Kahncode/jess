"""No password, token or key in a container's environment: secrets are mounted files (tech §1.2, §1.18)."""

import re

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context

# Names that say they hold a secret. A name ending in _FILE, _PATH or _DIR holds where the secret is, not the secret
_SECRET_NAME = re.compile(
    r"PASSWORD|PASSWD|SECRET|TOKEN|CREDENTIAL|(API|PRIVATE|ACCESS|MASTER|VAULT|BUCKET)_*KEY", re.IGNORECASE
)
_LOCATION_NAME = re.compile(r"_(FILE|PATH|DIR)$", re.IGNORECASE)
# A URL with a password in it: scheme://user:password@host
_URL_WITH_PASSWORD = re.compile(r"://[^/\s:@]+:[^/\s@]+@")
# The folders of config/ that hold secrets: Compose's secret files, the vault's master key, and those of the sandbox's
# proxy, whose public halves have no place there either
_SECRET_FOLDERS = ("secrets", "vault-key", "egress-keys", "run-tokens")
# Shorter secret files are not searched for: they would match by chance
_MIN_SECRET_LENGTH = 8


@check("environment-secrets", group="security")
def environment_secrets(context: Context) -> list[Result]:
    secrets = _secret_values(context)
    results: list[Result] = []
    for container in context.jess_containers():
        names = sorted(name for name, value in container.environment.items() if holds_secret(name, value, secrets))
        result_id = f"environment-secrets:{container.name}"
        if names:
            results.append(
                Result(
                    result_id,
                    Status.FAILURE,
                    f"{container.name} has a secret in its environment: {', '.join(names)}.",
                    "Pass it as a secret file instead (`secrets:` in config/compose.yaml, read from /run/secrets/), "
                    "then recreate the container with `docker compose up --detach`.",
                )
            )
        else:
            results.append(Result(result_id, Status.PASS, f"{container.name} has no secret in its environment."))
    return results


def _secret_values(context: Context) -> list[str]:
    """What the secret files hold, so a secret is found under any name."""
    values: list[str] = []
    for path in (file for name in _SECRET_FOLDERS for file in context.host.list_files(context.config / name)):
        value = (context.host.read_text(path) or "").strip()
        if len(value) >= _MIN_SECRET_LENGTH:
            values.append(value)
    return values


def holds_secret(name: str, value: str, secrets: list[str]) -> bool:
    if not value:
        return False
    if any(secret in value for secret in secrets) or _URL_WITH_PASSWORD.search(value):
        return True
    return bool(_SECRET_NAME.search(name)) and not _LOCATION_NAME.search(name)
