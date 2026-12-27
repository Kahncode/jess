"""
Who may call `secrets`: `jess` with the service credential, and the sandbox's proxy with one of its own.

Each opens its own routes and none of the other's: the proxy is told the values of a run's keys, which `jess` never is.
"""

import hmac

from fastapi import Request, status
from fastapi.responses import JSONResponse
from pydantic import SecretStr
from starlette.types import ASGIApp, Receive, Scope, Send

HEALTH_PATH = "/health"
PROXY_PATH = "/egress-proxy/"


class Callers:
    """
    Refuse whoever isn't one of the two.

    Plain ASGI: Starlette's own base class ends an answer that was cut as if it were whole.
    """

    def __init__(self, app: ASGIApp, jess: SecretStr, proxy: SecretStr | None) -> None:
        self._app = app
        self._jess = jess
        self._proxy = proxy

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self._may_pass(Request(scope)):
            await self._app(scope, receive, send)
            return
        refused = JSONResponse({"error": "unauthorized"}, status_code=status.HTTP_401_UNAUTHORIZED)
        await refused(scope, receive, send)

    def _may_pass(self, request: Request) -> bool:
        path = request.scope["path"]
        if (request.method, path) == ("GET", HEALTH_PATH):
            return True
        expected = self._proxy if path.startswith(PROXY_PATH) else self._jess
        if expected is None:
            return False
        scheme, _, given = request.headers.get("authorization", "").partition(" ")
        right = hmac.compare_digest(given.strip().encode(), expected.get_secret_value().encode())
        return scheme.lower() == "bearer" and right
