"""The service of `secrets`: Jess's credential or nothing, and values that never come back out (tech §1.2, §6.1)."""

import io
import logging
import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import closing
from pathlib import Path
from uuid import UUID

import pytest
import structlog
from httpx2 import ASGITransport, AsyncClient
from pydantic import SecretStr
from structlog.testing import capture_logs

from jess_secrets.api import create_app
from jess_secrets.crypto import new_key
from jess_secrets.vault import Kind, Vault
from shared.core.logging import configure_structlog

TOKEN = "the-service-credential"  # noqa: S105 - the tests' own
JESS = {"Authorization": f"Bearer {TOKEN}"}
USER = UUID("01900000-0000-7000-8000-000000000001")
UNKNOWN = "01900000-0000-7000-8000-0000000000ff"


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    folder = tmp_path / "vault é"
    folder.mkdir()
    return Vault.open(folder / "vault.db", new_key())


@pytest.fixture
async def client(vault: Vault) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(create_app(vault, SecretStr(TOKEN)))
    async with AsyncClient(transport=transport, base_url="http://secrets:8082") as client:
        yield client


def _new(value: str, connection: str = "openrouter") -> dict[str, str]:
    return {"user": str(USER), "connection": connection, "kind": "api_key", "value": value}


async def test_jess_stores_replaces_and_deletes_a_secret(client: AsyncClient, vault: Vault) -> None:
    stored = await client.post("/secrets", headers=JESS, json=_new("sk-first"))
    assert stored.status_code == 201
    secret_id = UUID(stored.json()["id"])

    replaced = await client.put(f"/secrets/{secret_id}", headers=JESS, json={"value": "sk-second"})
    assert replaced.status_code == 204
    assert vault.use(secret_id, user=USER, connection="openrouter") == "sk-second"

    assert (await client.delete(f"/secrets/{secret_id}", headers=JESS)).status_code == 204
    for gone in (
        await client.delete(f"/secrets/{secret_id}", headers=JESS),
        await client.put(f"/secrets/{UNKNOWN}", headers=JESS, json={"value": "sk-third"}),
    ):
        assert (gone.status_code, gone.json()) == (404, {"error": "not_found"})


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer not-the-credential"}, {"Authorization": TOKEN}, {"Authorization": f"Basic {TOKEN}"}],
    ids=["none", "wrong", "no-scheme", "basic"],
)
@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/secrets"), ("PUT", f"/secrets/{UNKNOWN}"), ("DELETE", f"/secrets/{UNKNOWN}"), ("GET", "/unknown")],
)
async def test_any_caller_without_the_service_credential_is_refused(
    client: AsyncClient, headers: dict[str, str], method: str, path: str
) -> None:
    response = await client.request(method, path, headers=headers, json=_new("sk-refused"))

    assert (response.status_code, response.json()) == (401, {"error": "unauthorized"})


async def test_health_answers_without_the_credential(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.json() == {"status": "ok", "vault": "open", "reason": None}


async def test_no_value_reaches_a_log_or_an_answer(
    client: AsyncClient, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    values = ["sk-stored-4f1d", "sk-replaced-9c2e", "sk-refused-7a3b", "sk-unknown-2b8c"]
    caplog.set_level(logging.DEBUG)
    with capture_logs() as events:
        stored = await client.post("/secrets", headers=JESS, json=_new(values[0]))
        answers = [
            stored,
            await client.put(f"/secrets/{stored.json()['id']}", headers=JESS, json={"value": values[1]}),
            # Refused bodies: a connection that isn't one, and a field too many
            await client.post("/secrets", headers=JESS, json=_new(values[2], connection="Not A Connection")),
            await client.post("/secrets", headers=JESS, json=_new(values[3]) | {"extra": values[3]}),
            await client.put(f"/secrets/{UNKNOWN}", headers=JESS, json={"value": values[3]}),
            await client.post("/secrets", json=_new(values[3])),
        ]

    assert [answer.status_code for answer in answers] == [201, 204, 422, 422, 404, 401]
    assert len([event for event in events if event["event"] == "Request completed"]) == len(answers)
    seen = repr(events) + caplog.text + "".join(capsys.readouterr()) + "".join(answer.text for answer in answers)
    assert [value for value in values if value in seen] == []


@pytest.fixture
def _logging_config() -> Iterator[None]:
    config = structlog.get_config()
    yield
    structlog.configure(**config)


@pytest.mark.usefixtures("_logging_config")
@pytest.mark.parametrize("json_logs", [True, False], ids=["json", "console"])
def test_no_value_reaches_the_traceback_of_an_unexpected_error(tmp_path: Path, *, json_logs: bool) -> None:
    key, value = new_key(), "sk-traceback-5e6f"
    vault = Vault.open(tmp_path / "vault.db", key)
    with closing(sqlite3.connect(tmp_path / "vault.db")) as db, db:
        db.execute("DROP TABLE secrets")
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(configure_structlog(json_logs=json_logs))
    logger = logging.Logger("uvicorn.error")  # noqa: LOG001 - the test's own, outside the global loggers
    logger.addHandler(handler)

    try:
        vault.store(user=USER, connection="openrouter", kind=Kind.API_KEY, value=value)
    except sqlite3.OperationalError:
        logger.exception("Exception in ASGI application")

    logged = output.getvalue()
    assert "OperationalError" in logged
    assert [secret for secret in (value, repr(key)[2:14]) if secret in logged] == []
