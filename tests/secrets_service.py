"""The `secrets` service for tests: the real one over ASGI, sending to a stand-in for the outside, or its events alone."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
from fastapi import FastAPI
from pydantic import HttpUrl, SecretStr

from jess.commands.secrets.client import SecretsClient
from jess.settings import SecretsSettings
from jess_secrets.api import Proxy, create_app
from jess_secrets.vault import Vault
from shared.secrets_contract import Added, Happened, Kind, SecretDetails, SecretEvent, Used

TOKEN = "the-service-credential"  # noqa: S105 - the tests' own
HOST = "openrouter.ai"


def details(connection: str = "openrouter", kind: Kind = Kind.API_KEY, **given: Any) -> SecretDetails:  # noqa: ANN401
    values: dict[str, Any] = {
        "name": "OpenRouter key",
        "purpose": "For my models",
        "standalone": True,
        "allowed_hosts": [HOST],
        "get_again": "OpenRouter, Keys, Create key",
    }
    return SecretDetails.model_validate(values | {"connection": connection, "kind": kind} | given)


def service(
    vault: Vault,
    outside: Callable[[httpx2.Request], httpx2.Response] | None = None,
    backups: Path = Path("no backups folder"),
    proxy: Proxy | None = None,
    home_exit: Path | None = None,
) -> FastAPI:
    """`outside` answers what the broker sends; with none, sending fails. `proxy`: the sandbox's. `home_exit`: the folder shared with that container."""
    transport = httpx2.MockTransport(outside or (lambda _: httpx2.Response(500)))
    origin = "https://jess.test"  # tests/config.yaml's address
    client = httpx2.AsyncClient(transport=transport)
    return create_app(vault, SecretStr(TOKEN), backups, client, origin, proxy=proxy, home_exit=home_exit)


def client_of(app: FastAPI, folder: Path) -> SecretsClient:
    """Jess's client, calling this service."""
    token_file = folder / "secrets_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    settings = SecretsSettings(url=HttpUrl("http://secrets:8082"), token_file=token_file)
    return SecretsClient(settings, httpx2.ASGITransport(app))


SECRET_ID = uuid.uuid7()
RUN = UUID("01900000-0000-7000-8000-0000000000aa")


def _event(seq: int, user: UUID, happened: Happened) -> SecretEvent:
    at = datetime(2026, 12, 20, 9, seq, tzinfo=UTC)
    return SecretEvent(seq=seq, id=uuid.uuid7(), user=user, secret_id=SECRET_ID, at=at, happened=happened)


def added(user: UUID) -> SecretEvent:
    return _event(1, user, Added(secret=details()))


def used(user: UUID) -> SecretEvent:
    return _event(2, user, Used(connection="openrouter", run=RUN, host=HOST))


class FakeVault(SecretsClient):
    """Events only, with no service behind."""

    def __init__(self, waiting: list[SecretEvent]) -> None:
        super().__init__(SecretsSettings())
        self.waiting = waiting

    async def events(self, after: int) -> list[SecretEvent]:
        return [event for event in self.waiting if event.seq > after]

    async def forget_events(self, up_to: int) -> None:
        self.waiting = [event for event in self.waiting if event.seq > up_to]


def a_yes(user: UUID, host: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """To one thing on a website: the grant, as Jess passes it on, and the claim of its effect."""
    same = {"action": "website.act", "target": f"https://{host}/", "version": None, "digest": "0" * 64}
    grant = same | {"id": str(uuid7()), "user": str(user), "connection": "jess", "expires_at": "2999-01-01T00:00:00Z"}
    about = {"reaches_others": True, "undoable": False, "tainted": True, "answers_you": False}
    return grant, same | about | {"space": str(uuid7()), "grant": grant["id"]}
