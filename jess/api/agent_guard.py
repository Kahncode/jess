"""
The guard of a request under `/api` that comes with a key, one of your other agents' (tech §1.20).

- **A key, or a session, never both:** with an `Authorization: Bearer` header, the cookie isn't read.
- **An allowlist:** only the routes marked `@open_to_agents` are there. Any other address answers 404, as one that doesn't
  exist, whatever the key and the method.
- **Asked each time:** a key removed, replaced or ended answers 401 from the next request on.
- **Its transaction is the agent's** (`jess.db.agent`): the items of its spaces alone, and the commands of its rights.
- **Idempotency:** a write needs an `Idempotency-Key`, as yours do. Each key has its own: one can't replay another's.
- **Origin:** an agent isn't a page. A request with an `Origin` other than Jess's own is refused.
- **Limit:** past `agents.requests_per_minute`, 429 with `Retry-After`.
"""

import hashlib
from collections.abc import Callable
from http import HTTPStatus

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from jess.api import idempotency
from jess.api.captured import read_body, replay, run_captured
from jess.api.guard import (
    AGENT_STATE,
    SAFE_METHODS,
    USER_STATE,
    Right,
    agents_right,
    later_answer,
    matched_route,
    refusal,
)
from jess.api.web_app import is_api
from jess.api.write_transaction import WRITE_SESSION_STATE
from jess.commands.agent_keys.letting_in import let_in
from jess.commands.captures.files import MEGABYTE
from jess.db.agent import Agent
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from shared.core.logging import keep_out_of_log

_BEARER = "bearer "
_MOST_MB = 1


def token_of(request: Request) -> str | None:
    """The key a request comes with; None: it comes with none."""
    given = request.headers.get("authorization", "")
    return given[len(_BEARER) :].strip() if given[: len(_BEARER)].lower() == _BEARER else None


def no_key() -> Response:
    response = refusal(HTTPStatus.UNAUTHORIZED, "no_key", "This key opens nothing: it was removed, replaced or ended")
    response.headers["WWW-Authenticate"] = "Bearer"
    return response


def idempotency_key(agent: Agent, given: str) -> str:
    """The key's own, whatever another agent or you send."""
    return f"agent:{agent.key_id}:{hashlib.sha256(given.encode()).hexdigest()}"


def _has(agent: Agent, right: Right) -> bool:
    rights = {"any": True, "read": agent.can_read, "add": agent.can_add, "update": agent.can_update} | {
        "talk": agent.can_talk
    }
    return rights[right]


class _AnswerError(Exception):
    """Ends the write's transaction, rolled back, with this answer."""

    def __init__(self, response: Response) -> None:
        super().__init__()
        self.response = response


class AgentGuard:
    def __init__(self, app: ASGIApp, *, origin: str, updating: Callable[[], Response]) -> None:
        self.app, self.origin, self.updating = app, origin, updating

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not is_api(scope["path"]):
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        if (token := token_of(request)) is None:
            await self.app(scope, receive, send)
            return
        # Your tasks, and the key
        keep_out_of_log(request)
        try:
            response = await self._answer(request, token, send)
        except _AnswerError as answer:
            response = answer.response
        except idempotency.KeyReusedError as reused:
            response = refusal(HTTPStatus.UNPROCESSABLE_CONTENT, "idempotency_key_reused", str(reused))
        except JessIsUpdatingError:
            response = self.updating()
        if response is not None:
            await response(scope, receive, send)

    async def _answer(self, request: Request, token: str, send: Send) -> Response | None:
        route = matched_route(request.scope)
        right = None if route is None else agents_right(route.endpoint)
        if right is None:
            return refusal(HTTPStatus.NOT_FOUND, "not_found", "Not Found")
        if request.headers.get("origin", self.origin) != self.origin:
            return refusal(HTTPStatus.FORBIDDEN, "origin", "An agent asks from no other site")
        database: Database = request.app.state.database
        if request.method not in SAFE_METHODS:
            body = await read_body(request, _MOST_MB * MEGABYTE)
            if body is None:
                return refusal(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large", f"Over {_MOST_MB} MB")
            async with database.transaction() as session:
                response = await self._write(session, request, token, right, body)
            if route is not None and (later := later_answer(route.endpoint)) is not None:
                return await later(request, bytes(response.body))
            return response
        async with database.transaction() as session:
            await self._enter(session, request, token, right)
        await self.app(request.scope, request.receive, send)
        return None

    async def _enter(self, session: AsyncSession, request: Request, token: str, right: Right) -> Agent:
        """Make the transaction and the request the agent's, if its key opens this route."""
        if (found := await let_in(session, token)) is None:
            raise _AnswerError(no_key())
        user_id, agent = found
        if (refused := request.app.state.agent_limit.refused(agent.key_id)) is not None:
            raise _AnswerError(refused)
        if not _has(agent, right):
            if right == "talk":
                # As if it weren't there: Jess never says that it could
                raise _AnswerError(refusal(HTTPStatus.NOT_FOUND, "not_found", "Not Found"))
            raise _AnswerError(refusal(HTTPStatus.FORBIDDEN, "not_for_agents", f"This key may not {right}"))
        request.scope.setdefault("state", {}).update({USER_STATE: user_id, AGENT_STATE: agent})
        return agent

    async def _write(self, session: AsyncSession, request: Request, token: str, right: Right, body: bytes) -> Response:
        agent = await self._enter(session, request, token, right)
        given = request.headers.get(idempotency.IDEMPOTENCY_HEADER, "")
        if not 0 < len(given) <= idempotency.MAX_KEY_LENGTH:
            detail = f"Writes need an {idempotency.IDEMPOTENCY_HEADER} header, of 1 to 255 characters"
            raise _AnswerError(refusal(HTTPStatus.BAD_REQUEST, "idempotency_key", detail))
        key, hashed = idempotency_key(agent, given), idempotency.request_hash(request, body)
        if (stored := await idempotency.claim(session, key, hashed)) is not None:
            return Response(stored.body, stored.status_code, media_type=stored.content_type)
        scope = request.scope
        scope["state"][WRITE_SESSION_STATE] = session
        captured = await run_captured(self.app, scope, replay(body, request.receive))
        if captured.status_code >= HTTPStatus.BAD_REQUEST:
            raise _AnswerError(captured.response())
        answer = idempotency.StoredResponse(captured.status_code, captured.content_type(), bytes(captured.body))
        await idempotency.store(session, key, hashed, answer)
        return captured.response()
