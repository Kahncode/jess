"""
The credentials of your accounts and your models stay in the vault (tech §1.5, §1.18).

None is outside `secrets`: not in an environment, a setting, a file mounted in a container, or a recent log. They are
known by the form their service gives them, so one is found under any name. The message says where, never what.

In the files, only text is searched. Not in `vault/`, whose values are encrypted, nor in `db/`, `index/` and `backups/`,
which are databases' own and compressed: what `index/` holds is in `data/` too. Nor in `imports/`: a dump may well hold
keys, which code takes out before a model reads any of it, and it is deleted after a time (tech §4.8).
"""

import re
from dataclasses import dataclass
from pathlib import Path

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context

_CONFIG = ("config", "config/secrets")
_NOT_SEARCHED = ("vault", "db", "index", "backups", "imports")


@dataclass(frozen=True)
class _Credential:
    id: str
    name: str
    pattern: re.Pattern[str]
    fix: str


# A client secret, an access token, a refresh token, a Google Maps key
_GOOGLE = _Credential(
    "google-credentials",
    "Google token, client secret or key",
    re.compile(r"GOCSPX-[\w-]{20,}|\bya29\.[\w.-]{20,}|\b1//0[\w-]{20,}|\bAIza[\w-]{35}"),
    "Remove it there, then revoke it: for a client secret or a Google Maps key, make a new one in your Google app; for "
    "a token, remove Jess's access at https://myaccount.google.com/connections. Then sign in again, or give the new "
    "one, in Settings, Connections.",
)
_MODELS = _Credential(
    "model-credentials",
    "model key",
    re.compile(r"\bsk-(?:or|ant|proj|svcacct)-[\w-]{20,}"),
    "Remove it there, delete the key where you made it (https://openrouter.ai/settings/keys, "
    "https://platform.openai.com/api-keys or https://platform.claude.com/settings/keys), then give Jess a new one in "
    "Settings, Tools and models.",
)
# As `secrets` writes it in the vault (jess_secrets/push/key.py)
_PUSH = _Credential(
    "push-credentials",
    "key that signs your notifications",
    re.compile(r"\bjess-push-[\w-]{43}"),
    "Remove it there, and report it: Jess never writes it outside the vault.",
)


@check(_GOOGLE.id, group="security")
def google_credentials(context: Context) -> list[Result]:
    return _outside_the_vault(context, _GOOGLE)


@check(_MODELS.id, group="security")
def model_credentials(context: Context) -> list[Result]:
    return _outside_the_vault(context, _MODELS)


@check(_PUSH.id, group="security")
def push_credentials(context: Context) -> list[Result]:
    return _outside_the_vault(context, _PUSH)


def _outside_the_vault(context: Context, credential: _Credential) -> list[Result]:
    places: list[str] = []
    for container in context.jess_containers():
        names = [name for name, value in container.environment.items() if credential.pattern.search(value)]
        places += [f"{container.name}'s environment ({name})" for name in sorted(names)]
        if credential.pattern.search(context.host.logs(container.name)):
            places.append(f"{container.name}'s log")
    files = {file for path in _searched(context) for file in context.host.texts_with(path, _in_bytes(credential))}
    places += [str(file) for file in sorted(files)]
    if places:
        message = f"A {credential.name} is outside the vault: in {', '.join(places)}."
        return [Result(credential.id, Status.FAILURE, message, credential.fix)]
    message = f"No {credential.name} in an environment, config/, a file mounted in a container or a recent log."
    return [Result(credential.id, Status.PASS, message)]


def _in_bytes(credential: _Credential) -> re.Pattern[bytes]:
    return re.compile(credential.pattern.pattern.encode(), re.ASCII)


def _searched(context: Context) -> set[Path]:
    """The settings, and what the containers can read of the host."""
    settings = {file for folder in _CONFIG for file in context.host.list_files(context.root / folder)}
    mounted = {path for container in context.jess_containers() for path in container.mounts}
    closed = [context.root / name for name in _NOT_SEARCHED]
    return settings | {path for path in mounted if not any(path.is_relative_to(each) for each in closed)}
