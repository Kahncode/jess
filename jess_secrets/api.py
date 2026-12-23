"""
The service `jess` calls on the `secrets` network: store, replace and delete a secret. Values go in, never out.

Every request but `GET /health` needs the service credential, `Authorization: Bearer <token>`, from the Compose secret
`secrets_token` that only `jess` and `secrets` mount: any other caller is refused with 401, whatever the address. Using
a secret is the vault's own (`Vault.use`), for its connection alone, and never answers with the value. While the vault
can't be opened, `/health` says why and every other route answers 503.

Requests are logged without their bodies, and a refused body is answered without what it held, so a value never
reaches a log or comes back out.
"""

import hmac
from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from jess_secrets.vault import Kind, SecretNotFoundError, State, Vault, VaultClosedError
from shared.core.logging import RequestIDLoggerMiddleware

HEALTH_PATH = "/health"
# A connection's id, as `jess` names it: plain, so it reads the same in the associated data and in the logs
Connection = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._:-]{0,127}$")]
# A value: a token, a key, a login as JSON. 64 KiB is more than any of them needs
Value = Annotated[SecretStr, Field(min_length=1, max_length=64 * 1024)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NewSecret(_Body):
    user: UUID
    connection: Connection
    kind: Kind
    value: Value


class NewValue(_Body):
    value: Value


class Stored(BaseModel):
    id: UUID


class Health(BaseModel):
    status: str = "ok"
    vault: str
    # Why the vault can't be opened: key_missing, wrong_key or damaged
    reason: State | None = None


def create_app(vault: Vault, token: SecretStr) -> FastAPI:
    app = FastAPI(title="Jess secrets", docs_url=None, redoc_url=None, openapi_url=None)
    _add_routes(app, vault)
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

    @app.post("/secrets", status_code=status.HTTP_201_CREATED)
    def store(body: NewSecret) -> Stored:
        secret_id = vault.store(
            user=body.user, connection=body.connection, kind=body.kind, value=body.value.get_secret_value()
        )
        return Stored(id=secret_id)

    @app.put("/secrets/{secret_id}", status_code=status.HTTP_204_NO_CONTENT)
    def replace(secret_id: UUID, body: NewValue) -> None:
        vault.replace(secret_id, body.value.get_secret_value())

    @app.delete("/secrets/{secret_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete(secret_id: UUID) -> None:
        vault.delete(secret_id)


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

    @app.exception_handler(SecretNotFoundError)
    async def _not_found(_request: Request, _error: SecretNotFoundError) -> JSONResponse:
        return JSONResponse({"error": "not_found"}, status_code=status.HTTP_404_NOT_FOUND)
