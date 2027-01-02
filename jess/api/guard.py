"""
The guard of every route under `/api` (tech §1.9, §1.16).

- **Sign-in:** a route needs a sign-in session unless it is declared `@public`; without one it answers 401. The
  request's transaction then acts for the session's user (`jess.db.user`).
- **CSRF:** a write (any method but GET, HEAD and OPTIONS) needs the `X-Jess-CSRF: 1` header, which another site
  can't send: the session cookie is SameSite=Strict too.
- **Origin:** a write needs the `Origin` header browsers send, naming Jess's address (`web.address`): a request from
  any other origin is refused, public routes included.
- **Idempotency:** a signed-in write needs an `Idempotency-Key` (`jess.api.idempotency`). It runs in a transaction the
  guard opens, which the route's `Session` shares: the key and its response commit with the write. An answer of 400 or
  more rolls it back.
- **Size:** a signed-in write's body over the largest recording's or file's size answers 413.
- **Files:** the body of a write declared `@takes_file` has no limit but the disk's room: it is streamed there
  (`jess.api.uploads`), once its sender is known to be signed in.
- **Relayed:** a write declared `@relayed` passes its body on unread, a secret's value to the vault. The guard doesn't
  read it, and it takes no idempotency key, which would store a hash of it: the route applies once by itself.
- **Streamed:** an answer that `@streamed` declares passes as it comes, and nothing of it or of the request is stored. It
  takes no idempotency key: such a route changes nothing of Jess's but what it costs.
- **Shown once:** the answer of a write declared `@shown_once` holds a secret, such as a new key: it isn't stored, and the
  same request sent again answers 409 `shown_once`.
- **Agents:** a route declared `@open_to_agents` takes the key of one of your other agents, and no session. A request with
  a key is `jess.api.agent_guard`'s.
- **Unlogged:** the request log keeps neither the query nor the bodies of a route declared `@unlogged`, even when the
  guard refuses the request.

An address no route matches is left to the router, which answers 404 or 405.
"""

from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Any, Literal

from fastapi.routing import RouteContext, iter_route_contexts
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Match
from starlette.types import ASGIApp, Receive, Scope, Send

from jess.api import idempotency
from jess.api.captured import read_body, replay
from jess.api.sessions import SESSION_COOKIE, signed_in_user
from jess.api.uploads import UPLOAD_STATE, is_upload, receive_file
from jess.api.web_app import is_api
from jess.api.write_transaction import UNAUTHORIZED, USER_STATE, Write, commit_write, refusal
from jess.commands.captures.files import MAX_RECORDING_BYTES, MEGABYTE
from jess.commands.layer import CommandError
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from shared.core.logging import keep_out_of_log

CSRF_HEADER = "X-Jess-CSRF"
CSRF_VALUE = "1"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# The agent let in with its key, in place of a session (jess.api.agent_guard)
AGENT_STATE = "agent"
type Right = Literal["any", "read", "add", "update", "talk"]
type LaterAnswer = Callable[[Request, bytes], Awaitable[Response]]
_PUBLIC = "__jess_public__"
_RELAYED = "__jess_relayed__"
_STREAMED = "__jess_streamed__"
_UNLOGGED = "__jess_unlogged__"
_SHOWN_ONCE = "__jess_shown_once__"
_AGENTS = "__jess_open_to_agents__"
_ANSWERS_LATER = "__jess_answers_later__"


def public[F: Callable[..., Any]](endpoint: F) -> F:
    """Declare a route under `/api` open without a session. Put it below the route's decorator."""
    setattr(endpoint, _PUBLIC, True)
    return endpoint


def is_public(endpoint: Callable[..., Any] | None) -> bool:
    return getattr(endpoint, _PUBLIC, False)


def relayed[F: Callable[..., Any]](endpoint: F) -> F:
    """Declare a write whose body the guard must not read, a secret's value. Put it below the route's decorator."""
    setattr(endpoint, _RELAYED, True)
    return endpoint


def streamed[F: Callable[..., Any]](endpoint: F) -> F:
    """Declare a POST that changes nothing and whose answer must not be stored. Put it below the route's decorator."""
    setattr(endpoint, _STREAMED, True)
    return endpoint


def unlogged[F: Callable[..., Any]](endpoint: F) -> F:
    """Declare a route whose query and bodies are private, such as your contacts. Put it below the route's decorator."""
    setattr(endpoint, _UNLOGGED, True)
    return endpoint


def shown_once[F: Callable[..., Any]](endpoint: F) -> F:
    """Declare a write whose answer holds a secret, shown once: it is never stored, nor logged. Below the decorator."""
    setattr(endpoint, _SHOWN_ONCE, True)
    return unlogged(endpoint)


def open_to_agents(right: Right) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    Open a route to the keys of your other agents that have this right, and to them alone (tech §1.20).

    Every other route answers a key as if it didn't exist. `tests/test_agent_reach.py` lists all that are open.
    """

    def mark(endpoint: Callable[..., Any]) -> Callable[..., Any]:
        setattr(endpoint, _AGENTS, right)
        return endpoint

    return mark


def answers_later(answer: LaterAnswer) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    For an agent's write whose work goes on once it is committed: `answer` waits for what comes of it, from its response.

    The same request sent again gets what came of the first one, which ran once. Put it below `@open_to_agents`.
    """

    def mark(endpoint: Callable[..., Any]) -> Callable[..., Any]:
        setattr(endpoint, _ANSWERS_LATER, answer)
        return endpoint

    return mark


def later_answer(endpoint: Callable[..., Any] | None) -> LaterAnswer | None:
    return getattr(endpoint, _ANSWERS_LATER, None)


def agents_right(endpoint: Callable[..., Any] | None) -> Right | None:
    """The right that opens a route to a key; None: no key opens it."""
    return getattr(endpoint, _AGENTS, None)


def matched_route(scope: Scope) -> RouteContext | None:
    # Every route, those of included routers too
    for route in iter_route_contexts(scope["app"].router.routes):
        match, _ = route.matches(scope)
        if match is Match.FULL:
            return route
    return None


def _key(request: Request) -> str:
    return request.headers.get(idempotency.IDEMPOTENCY_HEADER, "")


def _no_key(request: Request) -> Response | None:
    if 0 < len(_key(request)) <= idempotency.MAX_KEY_LENGTH:
        return None
    detail = f"Writes need an {idempotency.IDEMPOTENCY_HEADER} header, of 1 to 255 characters"
    return refusal(HTTPStatus.BAD_REQUEST, "idempotency_key", detail)


class ApiGuard:
    def __init__(self, app: ASGIApp, *, origin: str, updating: Callable[[], Response]) -> None:
        self.app = app
        # Jess's address, as browsers send it in `Origin`
        self.origin = origin
        self.updating = updating

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        route = matched_route(scope) if scope["type"] == "http" and is_api(scope["path"]) else None
        if route is None:
            await self.app(scope, receive, send)
            return
        if AGENT_STATE in scope.get("state", {}):
            # Let in by `jess.api.agent_guard`, which checked all that this one does
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        if getattr(route.endpoint, _UNLOGGED, False):
            keep_out_of_log(request)
        if agents_right(route.endpoint) is not None:
            await refusal(HTTPStatus.UNAUTHORIZED, "no_key", "This address takes the key of an agent")(
                scope, receive, send
            )
            return
        write = request.method not in SAFE_METHODS
        if write and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
            response = refusal(HTTPStatus.FORBIDDEN, "csrf", f"Writes need the {CSRF_HEADER} header")
        elif write and request.headers.get("origin") != self.origin:
            response = refusal(HTTPStatus.FORBIDDEN, "origin", "Writes come only from Jess's own address")
        elif is_public(route.endpoint):
            await self.app(scope, receive, send)
            return
        elif write and not (getattr(route.endpoint, _RELAYED, False) or getattr(route.endpoint, _STREAMED, False)):
            shown_once = getattr(route.endpoint, _SHOWN_ONCE, False)
            write_it = self._write_file if is_upload(route.endpoint) else self._write
            response = await write_it(request, receive, shown_once=shown_once)
        else:
            response = await self._pass(request, scope, receive, send)
        if response is not None:
            await response(scope, receive, send)

    async def _pass(self, request: Request, scope: Scope, receive: Receive, send: Send) -> Response | None:
        if (refused := await self._let_in(request)) is not None:
            return refused
        await self.app(scope, receive, send)
        return None

    async def _let_in(self, request: Request) -> Response | None:
        """The signed-in user, in the request's state; the answer for anyone else."""
        database: Database = request.app.state.database
        try:
            async with database.transaction() as session:
                user_id = await signed_in_user(session, request.cookies.get(SESSION_COOKIE))
        except JessIsUpdatingError:
            return self.updating()
        if user_id is None:
            return refusal(HTTPStatus.UNAUTHORIZED, *UNAUTHORIZED)
        request.scope.setdefault("state", {})[USER_STATE] = user_id
        return None

    async def _write_file(self, request: Request, receive: Receive, *, shown_once: bool) -> Response:
        if (refused := _no_key(request) or await self._let_in(request)) is not None:
            return refused
        try:
            upload = await receive_file(request, request.app.state.settings.data.root)
        except CommandError as error:
            return refusal(HTTPStatus(error.status), error.code, str(error))
        request.scope["state"][UPLOAD_STATE] = upload.path
        try:
            hashed = idempotency.request_hash(request, upload.digest)
            return await commit_write(
                self.app, Write(request, _key(request), hashed, replay(b"", receive), shown_once), self.updating
            )
        finally:
            upload.path.unlink(missing_ok=True)

    async def _write(self, request: Request, receive: Receive, *, shown_once: bool) -> Response:
        if (refused := _no_key(request)) is not None:
            return refused
        limit = max(MAX_RECORDING_BYTES, request.app.state.settings.sources.max_file_mb * MEGABYTE)
        if (body := await read_body(request, limit)) is None:
            detail = f"Over the {limit // MEGABYTE} MB a request may have"
            return refusal(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large", detail)
        hashed = idempotency.request_hash(request, body)
        return await commit_write(
            self.app, Write(request, _key(request), hashed, replay(body, receive), shown_once), self.updating
        )
