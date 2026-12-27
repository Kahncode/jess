"""
Google's and OpenRouter's hosts answered by other addresses, for the end-to-end tests' stack alone.

`SecretsSettings.google` and `SecretsSettings.openrouter` say which.

Requests are made, checked and recorded as for the service itself; only the connection goes elsewhere, with the host it
was meant for in `Host`. None of them can reach the service then.
"""

from collections.abc import Iterable

import httpx2
from pydantic import HttpUrl

from jess_secrets.domains import DNS_HOST, REGISTRIES_HOST
from jess_secrets.google.allowlist import CALENDAR_HOST, GMAIL_HOST, PEOPLE_HOST
from jess_secrets.google.oauth import TOKEN_HOST
from jess_secrets.settings import GoogleSettings, OpenRouterSettings
from shared.maps_contract import PLACES_HOST, ROUTES_HOST
from shared.models_contract import MODELS_HOST

_GOOGLE_HOSTS = (CALENDAR_HOST, PEOPLE_HOST, GMAIL_HOST, TOKEN_HOST, PLACES_HOST, ROUTES_HOST)
# Nothing answers for them there: a domain can't be checked, and no test asks the internet
_DOMAINS_HOSTS = (DNS_HOST, REGISTRIES_HOST)


class _Elsewhere(httpx2.AsyncHTTPTransport):
    def __init__(self, address: HttpUrl) -> None:
        super().__init__(trust_env=False)
        self._address = httpx2.URL(str(address))

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        to = self._address
        request.url = request.url.copy_with(scheme=to.scheme, host=to.host, port=to.port)
        return await super().handle_async_request(request)


def mounts(
    google: GoogleSettings | None, openrouter: OpenRouterSettings | None
) -> dict[str, httpx2.AsyncBaseTransport]:
    """The client's `mounts` that send what is for each service given to its address."""
    return (_answered_by(google.address, (*_GOOGLE_HOSTS, *_DOMAINS_HOSTS)) if google else {}) | (
        _answered_by(openrouter.address, (MODELS_HOST,)) if openrouter else {}
    )


def _answered_by(address: HttpUrl, hosts: Iterable[str]) -> dict[str, httpx2.AsyncBaseTransport]:
    return {f"all://{host}": _Elsewhere(address) for host in hosts}
