"""
The service `jess` calls on the `secrets` network. A value goes in through a secure field, never out.

It opens secure fields, deletes a secret, sends requests with one (the broker), says what happened to each, writes the
nightly snapshot of what it keeps, copies the local backups to your bucket (`off_site`), deletes the old ones there after your yes
(`cleanup`), pings the heartbeat service (`heartbeat`), checks the recovery kit's code, and checks the passkey that
confirms going back to a time (`approvals`). It signs in to Google accounts and keeps their tokens (`google`), and asks
what is publicly known of a domain (`domains`).

Every request but `GET /health` needs the service credential, `Authorization: Bearer <token>`, from the Compose secret
`secrets_token` that only `jess` and `secrets` mount: any other caller is refused with 401, whatever the address. While
the vault can't be opened, `/health` says why and every other route answers 503.

Requests are logged without their bodies, and a refused body is answered without what it held, so a value never
reaches a log or comes back out.
"""

import hmac
import shutil
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

import httpx2
from fastapi import FastAPI, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, SecretStr
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Receive, Scope, Send

from jess_secrets.approvals import Approvals, add_approvals
from jess_secrets.broker import Broker, new_client
from jess_secrets.broker_routes import add_broker
from jess_secrets.bucket import save_bucket
from jess_secrets.cleanup import Cleaner, add_cleanup
from jess_secrets.domains import Domains, add_domains
from jess_secrets.elsewhere import mounts
from jess_secrets.errors import InvalidValueError, NotBackedUpError, State
from jess_secrets.fields import Fields, NewClient, NewSecret, NewSetup, NewValue
from jess_secrets.google import oauth
from jess_secrets.google.access import AccessTokens
from jess_secrets.google.maps import save_key
from jess_secrets.google.routes import add_send_probe, add_sign_ins
from jess_secrets.google.sign_ins import SignIns
from jess_secrets.heartbeat import FILE as HEARTBEAT_FILE
from jess_secrets.heartbeat import Heartbeats
from jess_secrets.off_site import OffSite
from jess_secrets.refusals import add_refusals
from jess_secrets.settings import GoogleSettings, OpenRouterSettings, RelyingParty
from jess_secrets.vault import Vault
from shared.backups import nightly_file
from shared.core.logging import RequestIDLoggerMiddleware, get_logger
from shared.heartbeat_contract import Heartbeat, HeartbeatView, Sign
from shared.secrets_contract import (
    MAX_VALUE_BYTES,
    BucketView,
    CheckCode,
    Held,
    Kind,
    OpenedField,
    OpenField,
    OpenReplacement,
    OpenSetup,
    RecoveryKit,
    Saved,
    SecretEvent,
)

HEALTH_PATH = "/health"


class Health(BaseModel):
    status: str = "ok"
    vault: str
    # Why the vault can't be opened: key_missing, wrong_key or damaged
    reason: State | None = None


def create_app(  # noqa: PLR0913 - what the service runs with
    vault: Vault,
    token: SecretStr,
    backups: Path,
    client: httpx2.AsyncClient | None = None,
    rp: RelyingParty | None = None,
    *,
    google: GoogleSettings | None = None,
    openrouter: OpenRouterSettings | None = None,
) -> FastAPI:
    """
    The service.

    `backups`: the local ones. `client` is what sends outside: tests give their own. `rp`: Jess's address, which passkeys
    are bound to and Google sends the browser back to. `google`, `openrouter`: others than their own, in the end-to-end
    tests' stack alone.
    """
    client = client or new_client(mounts(google, openrouter))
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
    tokens, fields = AccessTokens(vault, client), Fields(vault)
    page = str(google.sign_in) if google else oauth.ADDRESS
    sign_ins = SignIns(vault, tokens, rp.origin if rp else None, page)
    _add_field_routes(app, fields, _Setups(client, sign_ins))
    _add_setup_fields(app, fields)
    add_sign_ins(app, sign_ins, fields)
    add_send_probe(app, vault, tokens)
    _add_bucket(app, off_site)
    add_cleanup(app, cleaner)
    _add_heartbeat(app, heartbeats)
    _add_kit_routes(app, vault)
    add_approvals(app, Approvals(vault, rp))
    add_broker(app, Broker(vault, client, tokens))
    add_domains(app, Domains(client))
    add_refusals(app)

    app.add_middleware(_ServiceCredential, token=token)
    # Outermost, so refused requests are logged too; without bodies, which hold values
    app.add_middleware(RequestIDLoggerMiddleware, log_full=False)
    return app


class _ServiceCredential:
    """
    Refuse whoever isn't `jess`.

    Plain ASGI: Starlette's own base class ends an answer that was cut as if it were whole.
    """

    def __init__(self, app: ASGIApp, token: SecretStr) -> None:
        self._app = app
        self._expected = token.get_secret_value().encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self._may_pass(Request(scope)):
            await self._app(scope, receive, send)
            return
        refused = JSONResponse({"error": "unauthorized"}, status_code=status.HTTP_401_UNAUTHORIZED)
        await refused(scope, receive, send)

    def _may_pass(self, request: Request) -> bool:
        if (request.method, request.url.path) == ("GET", HEALTH_PATH):
            return True
        scheme, _, given = request.headers.get("authorization", "").partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(given.strip().encode(), self._expected)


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
        """
        Write tonight's snapshot of the vault, with the heartbeat's file, and delete the old ones.

        A vault that can't be opened deletes none.
        """
        now, heartbeat = datetime.now(UTC), vault.path.with_name(HEARTBEAT_FILE)
        try:
            with nightly_file(folder, "vault.db", now) as path:
                vault.write_snapshot(path)
            if heartbeat.exists():
                with nightly_file(folder, HEARTBEAT_FILE, now) as path:
                    shutil.copy(heartbeat, path)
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


def _add_heartbeat(app: FastAPI, heartbeats: Heartbeats) -> None:
    @app.get("/heartbeat")
    async def heartbeat() -> HeartbeatView | None:
        """Where each sign goes and when it last arrived. None: none is set up."""
        return await heartbeats.view()

    @app.put("/heartbeat", status_code=status.HTTP_204_NO_CONTENT)
    async def set_up(body: Heartbeat) -> None:
        """Save the two addresses, once a test ping reached each."""
        await heartbeats.save(body)

    @app.post("/heartbeat/alive", status_code=status.HTTP_204_NO_CONTENT)
    async def alive() -> None:
        """
        The worker's checks pass: say that Jess is running, at the address kept here.

        It takes nothing, so no caller chooses where the ping goes. The other sign is sent by the copy alone.
        """
        await heartbeats.send(Sign.ALIVE)


@dataclass(frozen=True)
class _Setups:
    """What saves a value of its own kind."""

    client: httpx2.AsyncClient
    sign_ins: SignIns


def _add_field_routes(app: FastAPI, fields: Fields, setups: _Setups) -> None:
    @app.post("/fields", status_code=status.HTTP_201_CREATED)
    async def open_field(body: OpenField) -> OpenedField:
        return fields.open(NewSecret(body.user, body.secret, body.id))

    @app.post("/secrets/{secret_id}/fields", status_code=status.HTTP_201_CREATED)
    async def open_replacement(secret_id: UUID, body: OpenReplacement) -> OpenedField:
        return fields.open(NewValue(body.user, secret_id, body.expires_at))

    @app.post("/fields/{token}")
    async def save(token: str, request: Request) -> Saved:
        """The value is the body, as it is: no JSON to parse, so nothing to repeat in an error."""
        content = bytearray()
        async for chunk in request.stream():
            content += chunk
            if len(content) > MAX_VALUE_BYTES:
                raise InvalidValueError
        purpose, value = await run_in_threadpool(fields.take, token, bytes(content))
        if isinstance(purpose, NewClient):
            save_client = setups.sign_ins.save_client
            return Saved(id=await run_in_threadpool(save_client, purpose.account, value, purpose.secret_id))
        if not isinstance(purpose, NewSetup):
            return Saved(id=await run_in_threadpool(fields.save, purpose, value))
        if purpose.kind is Kind.MAPS_KEY:
            return Saved(id=await save_key(fields.vault, setups.client, purpose.user, value, purpose.secret_id))
        return Saved(id=await save_bucket(fields.vault, setups.client, purpose.user, value, purpose.secret_id))


def _add_setup_fields(app: FastAPI, fields: Fields) -> None:
    @app.post("/bucket/fields", status_code=status.HTTP_201_CREATED)
    async def open_bucket(body: OpenSetup) -> OpenedField:
        return fields.open(NewSetup(body.user, Kind.BUCKET_KEY, body.id))

    @app.post("/maps-key/fields", status_code=status.HTTP_201_CREATED)
    async def open_maps_key(body: OpenSetup) -> OpenedField:
        return fields.open(NewSetup(body.user, Kind.MAPS_KEY, body.id))


def _add_kit_routes(app: FastAPI, vault: Vault) -> None:
    """The recovery kit's version and its check code. The kit itself is written on the host alone (D62)."""

    @app.get("/recovery-kit")
    def recovery_kit() -> RecoveryKit:
        return vault.recovery_kit()

    @app.post("/recovery-kit/check")
    def check(body: CheckCode) -> RecoveryKit:
        return vault.check_code(body.check_code)
