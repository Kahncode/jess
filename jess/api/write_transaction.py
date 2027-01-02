"""The transaction of a write under `/api`, which the guard opens: its idempotency key and its answer commit with it."""

from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive

from jess.api import idempotency
from jess.api.captured import run_captured
from jess.api.sessions import SESSION_COOKIE, signed_in_user
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from jess.db.user import set_user

# Keys of the request's state: the signed-in user, and the write's open transaction (jess.api.dependencies)
USER_STATE = "user_id"
WRITE_SESSION_STATE = "write_session"


def refusal(status: HTTPStatus, error: str, detail: str) -> JSONResponse:
    return JSONResponse({"error": error, "detail": detail}, status_code=status)


UNAUTHORIZED = ("signed_out", "Sign in first")


@dataclass(frozen=True)
class Write:
    request: Request
    key: str
    hashed: bytes
    # The request's body, already read, replayed to the route
    receive: Receive
    # Its answer holds a secret: sent again, it says that it was shown
    shown_once: bool = False


_SHOWN_ALREADY = idempotency.StoredResponse(
    HTTPStatus.CONFLICT,
    "application/json",
    b'{"error": "shown_once", "detail": "This was shown once already: make a new one"}',
)


class _AnswerError(Exception):
    """Ends the write's transaction, rolled back, with this answer."""

    def __init__(self, response: Response) -> None:
        super().__init__()
        self.response = response


def _roll_back(response: Response) -> None:
    raise _AnswerError(response)


async def commit_write(app: ASGIApp, write: Write, updating: Callable[[], Response]) -> Response:
    """Run the route in a transaction of the write's own, and answer once it is committed."""
    database: Database = write.request.app.state.database
    try:
        async with database.transaction() as session:
            response, commit = await _write_in(app, session, write)
            if not commit:
                _roll_back(response)
    except _AnswerError as answer:
        return answer.response
    except idempotency.KeyReusedError as error:
        return refusal(HTTPStatus.UNPROCESSABLE_CONTENT, "idempotency_key_reused", str(error))
    except JessIsUpdatingError:
        return updating()
    return response


async def _write_in(app: ASGIApp, session: AsyncSession, write: Write) -> tuple[Response, bool]:
    """The write's answer, and whether its transaction commits."""
    user_id = await signed_in_user(session, write.request.cookies.get(SESSION_COOKIE))
    if user_id is None:
        return refusal(HTTPStatus.UNAUTHORIZED, *UNAUTHORIZED), False
    await set_user(session, user_id)
    if (stored := await idempotency.claim(session, write.key, write.hashed)) is not None:
        return Response(stored.body, stored.status_code, media_type=stored.content_type), False
    scope = write.request.scope
    scope.setdefault("state", {}).update({USER_STATE: user_id, WRITE_SESSION_STATE: session})
    captured = await run_captured(app, scope, write.receive)
    if captured.status_code >= HTTPStatus.BAD_REQUEST:
        return captured.response(), False
    stored = idempotency.StoredResponse(captured.status_code, captured.content_type(), bytes(captured.body))
    if write.shown_once:
        stored = _SHOWN_ALREADY
    await idempotency.store(session, write.key, write.hashed, stored)
    return captured.response(), True
