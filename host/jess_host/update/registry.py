"""
The release tags of Jess's image repository.

From the registry's own API (the OCI distribution API): GHCR, or a mirror. Anonymous: a registry that asks for a token gets one for pulling only, as `docker pull` would.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from jess_host.update.ports import UpdateError

TIMEOUT_SECONDS = 30
PAGE = 1000
_CHALLENGE = re.compile(r'(\w+)="([^"]*)"')
_NEXT = re.compile(r"<([^>]+)>\s*;\s*rel=\"?next\"?")
_LOCAL = {"localhost", "127.0.0.1", "[::1]"}

Open = Callable[[urllib.request.Request], Any]


def _open(request: urllib.request.Request) -> Any:  # noqa: ANN401 - urllib's response
    return urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS)  # noqa: S310 - the scheme is chosen below


def tags(repository: str, *, open_url: Open = _open) -> list[str]:
    host, _, name = repository.partition("/")
    # As Docker does, a registry on this machine is spoken to over plain HTTP; any other only over HTTPS
    scheme = "http" if host.rsplit(":", 1)[0] in _LOCAL else "https"
    url: str | None = f"{scheme}://{host}/v2/{name}/tags/list?n={PAGE}"
    token: str | None = None
    found: list[str] = []
    while url is not None:
        try:
            body, link = _get(url, token, open_url)
        except urllib.error.HTTPError as error:
            if error.code != 401 or token is not None:  # noqa: PLR2004 - Unauthorized
                raise _failed(repository, f"{error.code} {error.reason}") from error
            token = _token(error.headers.get("WWW-Authenticate", ""), repository, open_url)
            continue
        except (OSError, ValueError) as error:
            raise _failed(repository, str(error)) from error
        found += [tag for tag in body.get("tags") or [] if isinstance(tag, str)]
        url = urllib.parse.urljoin(url, link) if link else None
    return found


def _get(url: str, token: str | None, open_url: Open) -> tuple[dict[str, Any], str | None]:
    headers = {"Accept": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    with open_url(urllib.request.Request(url, headers=headers)) as response:  # noqa: S310 - http(s) only
        body = json.loads(response.read())
        next_page = _NEXT.search(response.headers.get("Link") or "")
    return body, next_page.group(1) if next_page else None


def _token(challenge: str, repository: str, open_url: Open) -> str:
    """A pull token from the realm the registry names, as its 401 asks."""
    if not challenge.lower().startswith("bearer "):
        raise _failed(repository, "the registry asks for a sign-in")
    fields = dict(_CHALLENGE.findall(challenge))
    realm = fields.pop("realm", "")
    if not realm.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        raise _failed(repository, f"the registry's token service isn't HTTPS: {realm!r}")
    query = urllib.parse.urlencode({key: value for key, value in fields.items() if key in {"service", "scope"}})
    try:
        with open_url(urllib.request.Request(f"{realm}?{query}")) as response:  # noqa: S310 - checked above
            answer = json.loads(response.read())
    except (OSError, ValueError) as error:
        raise _failed(repository, f"no token: {error}") from error
    token = answer.get("token") or answer.get("access_token")
    if not isinstance(token, str):
        raise _failed(repository, "the token service gave no token")
    return token


def _failed(repository: str, reason: str) -> UpdateError:
    return UpdateError(f"Can't list the releases of {repository}: {reason}")
