"""
Google's credentials stay where they belong (tech §1.5, §1.18).

- No token or client secret outside `secrets`: not in an environment, a file or a log. They are known by the form Google
  gives them, so one is found under any name. The message says where, never what.
- `secrets` sends them to Google itself, and the model key to OpenRouter itself, not to the end-to-end tests' fake ones.
"""

import re

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context

# A client secret, an access token, a refresh token
_CREDENTIAL = re.compile(r"GOCSPX-[\w-]{20,}|\bya29\.[\w.-]{20,}|\b1//0[\w-]{20,}")
_FOLDERS = ("config", "config/secrets")
_FIX = (
    "Remove it there, then revoke it: for a client secret, make a new one in your Google app; for a token, remove "
    "Jess's access at https://myaccount.google.com/connections. Then sign in again in Settings, Connections."
)


@check("google-credentials", group="security")
def google_credentials(context: Context) -> list[Result]:
    places: list[str] = []
    for container in context.jess_containers():
        names = [name for name, value in container.environment.items() if _CREDENTIAL.search(value)]
        places += [f"{container.name}'s environment ({name})" for name in sorted(names)]
        if _CREDENTIAL.search(context.host.logs(container.name)):
            places.append(f"{container.name}'s log")
    for file in (file for folder in _FOLDERS for file in context.host.list_files(context.root / folder)):
        if _CREDENTIAL.search(context.host.read_text(file) or ""):
            places.append(str(file))
    if places:
        message = f"A Google token or client secret is outside the vault: in {', '.join(places)}."
        return [Result("google-credentials", Status.FAILURE, message, _FIX)]
    message = "No Google token or client secret in an environment, config/ or a recent log."
    return [Result("google-credentials", Status.PASS, message)]


# What makes `secrets` take another address for Google or OpenRouter: the setting itself (jess_secrets.settings, whatever its case),
# the environment that allows it, or another config file than the image's
_ELSEWHERE = re.compile(r"(google|openrouter)(__.*)?", re.IGNORECASE)
_PRODUCTION = "prod"
_IMAGE_CONFIG = re.compile(r"/app/\w+/config/config\.prod(\.\w+)?\.yaml")


def _is_the_tests_own(name: str, value: str) -> bool:
    if name.upper() == "APP_ENVIRONMENT":
        return value != _PRODUCTION
    if name.upper() == "CONFIG_YAML_PATH":
        return not _IMAGE_CONFIG.fullmatch(value)
    return _ELSEWHERE.fullmatch(name) is not None


@check("google-address", group="security")
def google_address(context: Context) -> list[Result]:
    """Sign-ins go to Google itself, and the model key to OpenRouter: only the end-to-end tests' stack has fake ones."""
    places = [
        f"{container.name} ({name})"
        for container in context.jess_containers()
        for name, value in sorted(container.environment.items())
        if _is_the_tests_own(name, value)
    ]
    if places:
        message = (
            "Settings that can send your Google sign-ins or your OpenRouter key elsewhere than to Google and OpenRouter "
            f"are on: {', '.join(places)}."
        )
        fix = (
            "Remove them from config/compose.yaml, recreate the containers with `docker compose up --detach`, then "
            "remove Jess's access at https://myaccount.google.com/connections and sign in again, and make a new key at "
            "OpenRouter in place of the one there is."
        )
        return [Result("google-address", Status.FAILURE, message, fix)]
    return [
        Result("google-address", Status.PASS, "Google sign-ins go to Google itself, and the model key to OpenRouter.")
    ]
