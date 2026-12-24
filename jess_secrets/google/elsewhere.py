"""
Google's hosts answered by another address, for the end-to-end tests' stack alone (`SecretsSettings.google`).

Requests are made, checked and recorded as for Google itself; only the connection goes elsewhere, with the host it was
meant for in `Host`. None of them can reach Google then.
"""

import httpx2
from pydantic import HttpUrl

from jess_secrets.google.allowlist import CALENDAR_HOST, PEOPLE_HOST
from jess_secrets.google.oauth import TOKEN_HOST
from shared.maps_contract import PLACES_HOST, ROUTES_HOST

_HOSTS = (CALENDAR_HOST, PEOPLE_HOST, TOKEN_HOST, PLACES_HOST, ROUTES_HOST)


class _Elsewhere(httpx2.AsyncHTTPTransport):
    def __init__(self, address: HttpUrl) -> None:
        super().__init__(trust_env=False)
        self._address = httpx2.URL(str(address))

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        to = self._address
        request.url = request.url.copy_with(scheme=to.scheme, host=to.host, port=to.port)
        return await super().handle_async_request(request)


def answered_by(address: HttpUrl) -> dict[str, httpx2.AsyncBaseTransport]:
    """The client's `mounts` that send what is for Google to this address."""
    return {f"all://{host}": _Elsewhere(address) for host in _HOSTS}
