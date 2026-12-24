"""
No Google token or client secret outside `secrets` (tech §1.5, §1.18): not in an environment, a file or a log.

They are known by the form Google gives them, so one is found under any name. The message says where, never what.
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
