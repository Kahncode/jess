"""
Where `secrets` sends the credentials it holds (tech §1.5, §1.18).

Google's go to Google itself, the model key to OpenRouter itself and notifications to the browsers' push services, not to
the end-to-end tests' fake ones.
"""

import re

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context

# What makes `secrets` take another address for Google, OpenRouter or the push services: the setting itself (jess_secrets.settings, whatever its case),
# the environment that allows it, or another config file than the image's
_ELSEWHERE = re.compile(r"(google|openrouter|push)(__.*)?", re.IGNORECASE)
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
            "Settings that can send your Google sign-ins, your OpenRouter key or your notifications elsewhere than to "
            f"Google, OpenRouter and your browsers' push services are on: {', '.join(places)}."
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
