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
- **Relayed:** a write declared `@relayed` passes its body on unread, a secret's value to the vault. The guard doesn't
  read it, and it takes no idempotency key, which would store a hash of it: the route applies once by itself.
- **Streamed:** an answer that `@streamed` declares passes as it comes, and nothing of it or of the request is stored. It
  takes no idempotency key: such a route changes nothing of Jess's but what it costs.
- **Unlogged:** the request log keeps neither the query nor the bodies of a route declared `@unlogged`, even when the
  guard refuses the request.

An address no route matches is left to the router, which answers 404 or 405.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any

from fastapi.routing import RouteContext, iter_route_contexts
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from jess.api import idempotency
from jess.api.sessions import SESSION_COOKIE, signed_in_user
from jess.api.web_app import is_api
from jess.commands.captures.files import MAX_RECORDING_BYTES, MEGABYTE
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from jess.db.user import set_user
from shared.core.logging import keep_out_of_log

CSRF_HEADER = "X-Jess-CSRF"
CSRF_VALUE = "1"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Keys of the request's state: the signed-in user, and the write's open transaction (jess.api.dependencies)
USER_STATE = "user_id"
WRITE_SESSION_STATE = "write_session"
# The most of a body too large that is read all the same: the largest `sources.max_file_mb` there is, and some more
_HEARD_OUT = 210 * MEGABYTE
_PUBLIC = "__jess_public__"
_RELAYED = "__jess_relayed__"
_STREAMED = "__jess_streamed__"
_UNLOGGED = "__jess_unlogged__"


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


def _matched_route(scope: Scope) -> RouteContext | None:
    # Every route, those of included routers too
    for route in iter_route_contexts(scope["app"].router.routes):
        match, _ = route.matches(scope)
        if match is Match.FULL:
            return route
    return None


def _error(status: HTTPStatus, error: str, detail: str) -> JSONResponse:
    return JSONResponse({"error": error, "detail": detail}, status_code=status)


_UNAUTHORIZED = ("signed_out", "Sign in first")


@dataclass
class _Captured:
    status_code: int = 500
    headers: list[tuple[bytes, bytes]] = field(default_factory=list)
    body: bytearray = field(default_factory=bytearray)

    def content_type(self) -> str | None:
        return next((v.decode("latin-1") for k, v in self.headers if k.lower() == b"content-type"), None)

    def response(self) -> Response:
        response = Response(bytes(self.body), status_code=self.status_code)
        response.raw_headers = self.headers
        return response


@dataclass(frozen=True)
class _Write:
    request: Request
    key: str
    hashed: bytes
    # The request's body, already read, replayed to the route
    receive: Receive


class _AnswerError(Exception):
    """Ends the write's transaction, rolled back, with this answer."""

    def __init__(self, response: Response) -> None:
        super().__init__()
        self.response = response


def _roll_back(response: Response) -> None:
    raise _AnswerError(response)


class ApiGuard:
    def __init__(self, app: ASGIApp, *, origin: str, updating: Callable[[], Response]) -> None:
        self.app = app
        # Jess's address, as browsers send it in `Origin`
        self.origin = origin
        self.updating = updating

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        route = _matched_route(scope) if scope["type"] == "http" and is_api(scope["path"]) else None
        if route is None:
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        if getattr(route.endpoint, _UNLOGGED, False):
            keep_out_of_log(request)
        write = request.method not in SAFE_METHODS
        if write and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
            response = _error(HTTPStatus.FORBIDDEN, "csrf", f"Writes need the {CSRF_HEADER} header")
        elif write and request.headers.get("origin") != self.origin:
            response = _error(HTTPStatus.FORBIDDEN, "origin", "Writes come only from Jess's own address")
        elif is_public(route.endpoint):
            await self.app(scope, receive, send)
            return
        elif write and not (getattr(route.endpoint, _RELAYED, False) or getattr(route.endpoint, _STREAMED, False)):
            response = await self._write(request, scope, receive)
        else:
            response = await self._pass(request, scope, receive, send)
        if response is not None:
            await response(scope, receive, send)

    async def _pass(self, request: Request, scope: Scope, receive: Receive, send: Send) -> Response | None:
        database: Database = scope["app"].state.database
        try:
            async with database.transaction() as session:
                user_id = await signed_in_user(session, request.cookies.get(SESSION_COOKIE))
        except JessIsUpdatingError:
            return self.updating()
        if user_id is None:
            return _error(HTTPStatus.UNAUTHORIZED, *_UNAUTHORIZED)
        scope.setdefault("state", {})[USER_STATE] = user_id
        await self.app(scope, receive, send)
        return None

    async def _write(self, request: Request, scope: Scope, receive: Receive) -> Response:
        key = request.headers.get(idempotency.IDEMPOTENCY_HEADER, "")
        if not 0 < len(key) <= idempotency.MAX_KEY_LENGTH:
            detail = f"Writes need an {idempotency.IDEMPOTENCY_HEADER} header, of 1 to 255 characters"
            return _error(HTTPStatus.BAD_REQUEST, "idempotency_key", detail)
        limit = max(MAX_RECORDING_BYTES, scope["app"].state.settings.sources.max_file_mb * MEGABYTE)
        if (body := await _read(request, limit)) is None:
            detail = f"Over the {limit // MEGABYTE} MB a request may have"
            return _error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large", detail)
        write = _Write(request, key, idempotency.request_hash(request, body), _replay(body, receive))
        database: Database = scope["app"].state.database
        try:
            async with database.transaction() as session:
                response, commit = await self._write_in(session, write)
                if not commit:
                    _roll_back(response)
        except _AnswerError as answer:
            return answer.response
        except idempotency.KeyReusedError as error:
            return _error(HTTPStatus.UNPROCESSABLE_CONTENT, "idempotency_key_reused", str(error))
        except JessIsUpdatingError:
            return self.updating()
        return response

    async def _write_in(self, session: AsyncSession, write: _Write) -> tuple[Response, bool]:
        """The write's answer, and whether its transaction commits."""
        user_id = await signed_in_user(session, write.request.cookies.get(SESSION_COOKIE))
        if user_id is None:
            return _error(HTTPStatus.UNAUTHORIZED, *_UNAUTHORIZED), False
        await set_user(session, user_id)
        if (stored := await idempotency.claim(session, write.key, write.hashed)) is not None:
            return Response(stored.body, stored.status_code, media_type=stored.content_type), False
        scope = write.request.scope
        scope.setdefault("state", {}).update({USER_STATE: user_id, WRITE_SESSION_STATE: session})
        captured = await self._run(scope, write.receive)
        if captured.status_code >= HTTPStatus.BAD_REQUEST:
            return captured.response(), False
        stored = idempotency.StoredResponse(captured.status_code, captured.content_type(), bytes(captured.body))
        await idempotency.store(session, write.key, write.hashed, stored)
        return captured.response(), True

    async def _run(self, scope: Scope, receive: Receive) -> _Captured:
        """Run the route, keeping its answer until the transaction commits."""
        captured = _Captured()

        async def keep(message: Message) -> None:
            if message["type"] == "http.response.start":
                captured.status_code = message["status"]
                captured.headers = list(message.get("headers", []))
            elif message["type"] == "http.response.body":
                captured.body.extend(message.get("body", b""))

        await self.app(scope, receive, keep)
        return captured


async def _read(request: Request, limit: int) -> bytes | None:
    """
    The request's body; None when it is too large, which is known without holding it all.

    What is over is heard out and thrown away, as far as any file may go: a browser cut off while it sends sees a
    network that failed, never the 413, and would send it again.
    """
    body, came = bytearray(), 0
    async for chunk in request.stream():
        came += len(chunk)
        if came <= limit:
            body += chunk
        elif came > _HEARD_OUT:
            break
        else:
            body.clear()
    return bytes(body) if came <= limit else None


def _replay(body: bytes, receive: Receive) -> Callable[[], Awaitable[Message]]:
    """The request's body, already read, then the client's messages, such as a disconnect."""
    sent = False

    async def replay() -> Message:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return replay
