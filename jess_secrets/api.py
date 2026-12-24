"""
The service `jess` calls on the `secrets` network. A value goes in through a secure field, never out.

It opens secure fields, deletes a secret, sends requests with one (the broker), says what happened to each, writes the
vault's nightly snapshot, copies the local backups to your bucket (`off_site`), deletes the old ones there after your yes
(`cleanup`), pings the heartbeat service (`heartbeat`), and checks the recovery kit's code.

Every request but `GET /health` needs the service credential, `Authorization: Bearer <token>`, from the Compose secret
`secrets_token` that only `jess` and `secrets` mount: any other caller is refused with 401, whatever the address. While
the vault can't be opened, `/health` says why and every other route answers 503.

Requests are logged without their bodies, and a refused body is answered without what it held, so a value never
reaches a log or comes back out.
"""

import hmac
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

import httpx2
from fastapi import FastAPI, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, SecretStr
from starlette.concurrency import run_in_threadpool

from jess_secrets.broker import Broker, NoAnswerError, RefusedAddressError, RefusedHeaderError, new_client
from jess_secrets.bucket import BucketRefusedError, save_bucket
from jess_secrets.cleanup import Cleaner
from jess_secrets.errors import (
    DamagedSecretError,
    InvalidValueError,
    NotBackedUpError,
    SecretHeldError,
    SecretNotFoundError,
    State,
    TooRecentError,
    VaultClosedError,
    VaultError,
    WrongConnectionError,
)
from jess_secrets.fields import FieldClosedError, Fields, NewSecret, NewSetup, NewValue
from jess_secrets.heartbeat import HeartbeatRefusedError, Heartbeats
from jess_secrets.kit import WrongCodeError
from jess_secrets.off_site import OffSite
from jess_secrets.vault import Vault
from shared.backups import nightly_file
from shared.core.logging import RequestIDLoggerMiddleware, get_logger
from shared.heartbeat_contract import HeartbeatView, Sign
from shared.secrets_contract import (
    MAX_VALUE_BYTES,
    BucketView,
    CheckCode,
    Cleanup,
    CleanupView,
    ForwardRequest,
    ForwardResponse,
    Held,
    Kind,
    OldBackups,
    OpenedField,
    OpenField,
    OpenReplacement,
    OpenSetup,
    RecoveryKit,
    Saved,
    SecretEvent,
)

HEALTH_PATH = "/health"
# The status and the `error` code of each refusal
_REFUSALS: dict[type[VaultError], tuple[int, str]] = {
    SecretNotFoundError: (status.HTTP_404_NOT_FOUND, "not_found"),
    FieldClosedError: (status.HTTP_410_GONE, "field_closed"),
    # Another field brought it back first
    SecretHeldError: (status.HTTP_410_GONE, "field_closed"),
    InvalidValueError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_value"),
    TooRecentError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "too_recent"),
    WrongCodeError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "wrong_code"),
    WrongConnectionError: (status.HTTP_403_FORBIDDEN, "wrong_connection"),
    RefusedAddressError: (status.HTTP_403_FORBIDDEN, "address_not_allowed"),
    RefusedHeaderError: (status.HTTP_403_FORBIDDEN, "header_not_allowed"),
    NoAnswerError: (status.HTTP_502_BAD_GATEWAY, "no_answer"),
    NotBackedUpError: (status.HTTP_503_SERVICE_UNAVAILABLE, "not_backed_up"),
    DamagedSecretError: (status.HTTP_503_SERVICE_UNAVAILABLE, "damaged_secret"),
}


class Health(BaseModel):
    status: str = "ok"
    vault: str
    # Why the vault can't be opened: key_missing, wrong_key or damaged
    reason: State | None = None


def create_app(vault: Vault, token: SecretStr, backups: Path, client: httpx2.AsyncClient | None = None) -> FastAPI:
    """The service. `backups`: the local ones. `client` is what sends outside: tests give their own."""
    client = client or new_client()
    heartbeats = Heartbeats(vault, client)
    off_site = OffSite(vault, client, backups, copied=heartbeats.after_copy)
    cleaner = Cleaner(vault, client)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        await off_site.stop()
        await cleaner.stop()
        await client.aclose()

    app = FastAPI(title="Jess secrets", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    _add_routes(app, vault)
    _add_backups(app, vault, backups / "vault")
    _add_field_routes(app, Fields(vault), client, heartbeats)
    _add_bucket(app, off_site)
    _add_cleanup(app, cleaner)
    _add_heartbeat(app, heartbeats)
    _add_kit_routes(app, vault)
    _add_broker(app, Broker(vault, client))
    _add_errors(app)

    @app.middleware("http")
    async def _service_credential(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if (request.method, request.url.path) == ("GET", HEALTH_PATH) or _is_jess(request, token):
            return await call_next(request)
        return JSONResponse({"error": "unauthorized"}, status_code=status.HTTP_401_UNAUTHORIZED)

    # Outermost, so refused requests are logged too; without bodies, which hold values
    app.add_middleware(RequestIDLoggerMiddleware, log_full=False)
    return app


def _is_jess(request: Request, token: SecretStr) -> bool:
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    expected = token.get_secret_value().encode()
    return scheme.lower() == "bearer" and hmac.compare_digest(given.strip().encode(), expected)


def _add_routes(app: FastAPI, vault: Vault) -> None:
    @app.get(HEALTH_PATH)
    def health() -> Health:
        if vault.state is State.OPEN:
            return Health(vault="open")
        return Health(vault="cannot_open", reason=vault.state)

    @app.get("/secrets")
    def held(user: UUID) -> list[Held]:
        """Which secrets the vault holds, never what they are."""
        return vault.held(user)

    @app.delete("/secrets/{secret_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete(secret_id: UUID, user: UUID) -> None:
        vault.delete(secret_id, user=user)

    @app.get("/events")
    def events(after: Annotated[int, Query(ge=0)] = 0) -> list[SecretEvent]:
        """What happened since that one, in order, a page at most."""
        return vault.events(after)

    @app.delete("/events", status_code=status.HTTP_204_NO_CONTENT)
    def forget(up_to: Annotated[int, Query(ge=1)]) -> None:
        """`jess` recorded the events up to this one."""
        vault.forget_events(up_to)


def _add_backups(app: FastAPI, vault: Vault, folder: Path) -> None:
    @app.post("/backup", status_code=status.HTTP_204_NO_CONTENT)
    def back_up() -> None:
        """Write tonight's snapshot of the vault, and delete the old ones. A vault that can't be opened deletes none."""
        try:
            with nightly_file(folder, "vault.db", datetime.now(UTC)) as path:
                vault.write_snapshot(path)
        except (OSError, sqlite3.Error) as error:
            get_logger().error("The vault's snapshot failed", problem=str(error))
            raise NotBackedUpError from None


def _add_bucket(app: FastAPI, off_site: OffSite) -> None:
    @app.get("/bucket")
    async def bucket(user: UUID) -> BucketView:
        """The backup bucket, never its key, and what reached it."""
        return await off_site.view(user)

    @app.post("/bucket/copy")
    async def copy(user: UUID) -> BucketView:
        """Copy what changed to the bucket. The answer comes at the end of the copy, or sooner when it takes long."""
        return await off_site.copy(user)


def _add_cleanup(app: FastAPI, cleaner: Cleaner) -> None:
    @app.post("/bucket/old")
    async def old(body: Cleanup) -> OldBackups:
        """How many backups a cleanup would delete, and what that frees. It deletes nothing."""
        return await cleaner.look(body)

    @app.post("/bucket/cleanup")
    async def delete(body: Cleanup) -> CleanupView:
        """Delete them. The answer comes at the end, or sooner when it takes long: asked again, it says how it went."""
        return await cleaner.delete(body)


def _add_heartbeat(app: FastAPI, heartbeats: Heartbeats) -> None:
    @app.get("/heartbeat")
    async def heartbeat(user: UUID) -> HeartbeatView:
        """When each sign last arrived, never the addresses."""
        return await heartbeats.view(user)

    @app.post("/heartbeat/alive", status_code=status.HTTP_204_NO_CONTENT)
    async def alive(user: UUID) -> None:
        """The worker's checks pass: say that Jess is running. The other sign is sent by the copy alone."""
        await heartbeats.send(user, Sign.ALIVE)


def _add_field_routes(app: FastAPI, fields: Fields, client: httpx2.AsyncClient, heartbeats: Heartbeats) -> None:
    @app.post("/fields", status_code=status.HTTP_201_CREATED)
    async def open_field(body: OpenField) -> OpenedField:
        return fields.open(NewSecret(body.user, body.secret, body.id))

    @app.post("/secrets/{secret_id}/fields", status_code=status.HTTP_201_CREATED)
    async def open_replacement(secret_id: UUID, body: OpenReplacement) -> OpenedField:
        return fields.open(NewValue(body.user, secret_id, body.expires_at))

    @app.post("/bucket/fields", status_code=status.HTTP_201_CREATED)
    async def open_bucket(body: OpenSetup) -> OpenedField:
        return fields.open(NewSetup(body.user, Kind.BUCKET_KEY, body.id))

    @app.post("/heartbeat/fields", status_code=status.HTTP_201_CREATED)
    async def open_heartbeat(body: OpenSetup) -> OpenedField:
        return fields.open(NewSetup(body.user, Kind.HEARTBEAT_URL, body.id))

    @app.post("/fields/{token}")
    async def save(token: str, request: Request) -> Saved:
        """The value is the body, as it is: no JSON to parse, so nothing to repeat in an error."""
        content = bytearray()
        async for chunk in request.stream():
            content += chunk
            if len(content) > MAX_VALUE_BYTES:
                raise InvalidValueError
        purpose, value = await run_in_threadpool(fields.take, token, bytes(content))
        if not isinstance(purpose, NewSetup):
            return Saved(id=await run_in_threadpool(fields.save, purpose, value))
        if purpose.kind is Kind.HEARTBEAT_URL:
            return Saved(id=await heartbeats.save(purpose.user, value, purpose.secret_id))
        return Saved(id=await save_bucket(fields.vault, client, purpose.user, value, purpose.secret_id))


def _add_kit_routes(app: FastAPI, vault: Vault) -> None:
    """The recovery kit's version and its check code. The kit itself is written on the host alone (D62)."""

    @app.get("/recovery-kit")
    def recovery_kit() -> RecoveryKit:
        return vault.recovery_kit()

    @app.post("/recovery-kit/check")
    def check(body: CheckCode) -> RecoveryKit:
        return vault.check_code(body.check_code)


def _add_broker(app: FastAPI, broker: Broker) -> None:
    @app.post("/forward")
    async def forward(body: ForwardRequest) -> ForwardResponse:
        """The service's answer, whatever its status; a refusal has a code of its own."""
        return await broker.forward(body)


def _add_errors(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _invalid(_request: Request, error: RequestValidationError) -> JSONResponse:
        # Where and what, never the input: the input may be the value
        fields = [{"loc": list(item["loc"]), "type": item["type"]} for item in error.errors()]
        return JSONResponse({"error": "invalid", "fields": fields}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(VaultClosedError)
    async def _closed(_request: Request, error: VaultClosedError) -> JSONResponse:
        return JSONResponse(
            {"error": "vault_cannot_open", "reason": error.state}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE
        )

    @app.exception_handler(BucketRefusedError)
    @app.exception_handler(HeartbeatRefusedError)
    async def _test_failed(_request: Request, error: BucketRefusedError | HeartbeatRefusedError) -> JSONResponse:
        name = "bucket_refused" if isinstance(error, BucketRefusedError) else "heartbeat_refused"
        test = error.test.model_dump(mode="json")
        return JSONResponse({"error": name, "test": test}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(VaultError)
    async def _refused(_request: Request, error: VaultError) -> JSONResponse:
        code, name = _REFUSALS[type(error)]
        return JSONResponse({"error": name}, status_code=code)
