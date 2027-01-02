"""
Signing in (tech §1.9, §1.18): Jess's address is HTTPS, and only the routes of signing in answer without a session.

Those are the five that come before a session: the options and the answer of signing in and of a setup code, and
whether the instance is fresh, so the app opens the onboarding's first step. Beside them, the web app's manifest, which
is Jess's own without a session (tech §1.19).

Each route the app lists is called on the published port without a session, with the headers a browser's write has
(the address as its `Origin`, the CSRF header, an idempotency key), so only the missing session can refuse it: anything
but 401 is a failure. A public route the doctor doesn't expect is one too.
"""

import re
import uuid
from urllib.parse import urlsplit

from jess_host.doctor.core import Result, Status, check, could_not_check
from jess_host.doctor.facts import ApiRoute, Container, Context, FactUnavailableError, is_loopback

# The only routes open without a session: the options and the answer of signing in and of a setup code, whether the
# instance is fresh, and the web app's manifest
PUBLIC_ROUTES = frozenset(
    {
        ("GET", "/api/setup"),
        ("POST", "/api/sign-in/options"),
        ("POST", "/api/sign-in"),
        ("POST", "/api/setup/options"),
        ("POST", "/api/setup"),
        ("GET", "/api/manifest.webmanifest"),
    }
)
API_PORT = "8080/tcp"
_PARAMETER = re.compile(r"\{[^}]+\}")
# Stands for any id in a path: no row has it
_NO_SUCH_ID = "00000000-0000-0000-0000-000000000000"
_SIGNED_OUT = 401
_FIX_ADDRESS = (
    "Set JESS_ADDRESS=https://<server>.<tailnet>.ts.net in config/.env (`sudo jess install` writes it), then "
    "recreate the API with `docker compose up --detach`."
)


@check("address", group="security")
def address(context: Context) -> list[Result]:
    value = context.env_file().get("JESS_ADDRESS", "")
    if not value:
        message = f"{context.config / '.env'} names no JESS_ADDRESS: passkeys have no address to be bound to."
        return [Result("address", Status.FAILURE, message, _FIX_ADDRESS)]
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname:
        message = f"Jess's address, {value}, isn't HTTPS: the session cookie and the passkeys need it."
        return [Result("address", Status.FAILURE, message, _FIX_ADDRESS)]
    return [Result("address", Status.PASS, f"Jess's address is {value}.")]


@check("api-sessions", group="security")
def api_sessions(context: Context) -> list[Result]:
    api = _api(context.jess_containers())
    base = f"http://127.0.0.1:{_port(api)}"
    origin = context.env_file().get("JESS_ADDRESS", "")
    results: list[Result] = []
    routes = context.host.api_routes(api.name)
    for route in routes:
        if route.public:
            if (route.method, route.path) not in PUBLIC_ROUTES:
                results.append(_open(route, "is declared public"))
            continue
        try:
            status = context.host.http_status(route.method, base + _fill(route.path), *_request(route, origin))
        except FactUnavailableError as error:
            # The routes found open before it are still told
            results.append(could_not_check("api-sessions", error))
            break
        if status != _SIGNED_OUT:
            results.append(_open(route, f"answers {status} without a session, not 401"))
    if not results:
        message = f"All {len(routes)} API routes but the {len(PUBLIC_ROUTES)} open before sign-in need a session."
        results.append(Result("api-sessions", Status.PASS, message))
    return results


def _api(containers: list[Container]) -> Container:
    for container in containers:
        if re.search(r"[-_]api[-_]\d+$", container.name):
            return container
    msg = "Jess's api container isn't there: start Jess first"
    raise FactUnavailableError(msg)


def _port(api: Container) -> int:
    for port in api.ports:
        if port.container_port == API_PORT and is_loopback(port.host_ip):
            return port.host_port
    msg = f"{api.name} publishes no port for {API_PORT} on 127.0.0.1"
    raise FactUnavailableError(msg)


def _fill(path: str) -> str:
    return _PARAMETER.sub(_NO_SUCH_ID, path)


def _request(route: ApiRoute, origin: str) -> tuple[dict[str, str], bytes | None]:
    if route.method in {"GET", "HEAD", "OPTIONS"}:
        return {"Accept": "application/json"}, None
    headers = {
        "Content-Type": "application/json",
        "Origin": origin,
        "X-Jess-CSRF": "1",
        "Idempotency-Key": f"doctor-{uuid.uuid4()}",
    }
    return headers, b"{}"


def _open(route: ApiRoute, what: str) -> Result:
    return Result(
        f"api-sessions:{route.method} {route.path}",
        Status.FAILURE,
        f"{route.method} {route.path} {what}: anyone on the tailnet could use it.",
        "Remove `@public` from the route, or fix the API's guard (jess/api/guard.py), then release a fix.",
    )
