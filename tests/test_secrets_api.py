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
from structlog.testing import capture_logs

from jess_secrets.crypto import new_key
from jess_secrets.fields import FIELD_SECONDS, FieldClosedError, Fields, NewSecret
from jess_secrets.vault import Vault
from shared.core.logging import configure_structlog
from shared.secrets_contract import MAX_VALUE_BYTES
from tests.secrets_service import TOKEN, details, service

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
    transport = ASGITransport(service(vault))
    async with AsyncClient(transport=transport, base_url="http://secrets:8082") as client:
        yield client


NEW = {"user": str(USER), "secret": details().model_dump(mode="json")}


async def _open(client: AsyncClient, path: str = "/fields", **body: object) -> str:
    opened = await client.post(path, headers=JESS, json=body or NEW)
    assert opened.status_code == 201
    return f"/fields/{opened.json()['token']}"


async def test_a_value_goes_through_a_field_once_and_a_new_one_through_another(
    client: AsyncClient, vault: Vault
) -> None:
    field = await _open(client)
    saved = await client.post(field, headers=JESS, content=b"sk-first")
    secret_id = UUID(saved.json()["id"])
    again = await client.post(field, headers=JESS, content=b"sk-again")
    assert (again.status_code, again.json()) == (410, {"error": "field_closed"})

    replacing = await _open(client, f"/secrets/{secret_id}/fields", user=str(USER))
    assert (await client.post(replacing, headers=JESS, content=b"sk-second")).json() == {"id": str(secret_id)}
    secret = vault.use(secret_id, user=USER, connection="openrouter")
    assert (secret.value, secret.allowed_hosts) == ("sk-second", {"openrouter.ai"})

    assert (await client.delete(f"/secrets/{secret_id}?user={USER}", headers=JESS)).status_code == 204
    events = (await client.get("/events", headers=JESS)).json()
    assert [event["happened"]["what"] for event in events] == ["added", "replaced", "removed"]
    assert (await client.delete(f"/events?up_to={events[1]['seq']}", headers=JESS)).status_code == 204
    assert (await client.get("/events", headers=JESS)).json() == events[2:]


@pytest.mark.parametrize(
    "content", [b"", b" \n", b"\xff\xfe", b"x" * (MAX_VALUE_BYTES + 1)], ids=["empty", "blank", "not-text", "too-long"]
)
async def test_what_is_not_a_value_is_refused_and_the_field_stays_open(client: AsyncClient, content: bytes) -> None:
    field = await _open(client)

    assert (await client.post(field, headers=JESS, content=content)).json() == {"error": "invalid_value"}
    assert (await client.post(field, headers=JESS, content=b"sk-1")).status_code == 200


async def test_a_field_closes_after_its_time(vault: Vault) -> None:
    now = [0.0]
    fields = Fields(vault, clock=lambda: now[0])
    opened = fields.open(NewSecret(USER, details()))
    now[0] = FIELD_SECONDS

    with pytest.raises(FieldClosedError):
        fields.take(opened.token, b"sk-late")


async def test_another_users_secret_is_not_found(client: AsyncClient, vault: Vault) -> None:
    secret_id = vault.store(user=USER, details=details(), value="sk-1")

    for refused in (
        await client.post(f"/secrets/{secret_id}/fields", headers=JESS, json={"user": UNKNOWN}),
        await client.delete(f"/secrets/{secret_id}?user={UNKNOWN}", headers=JESS),
        await client.delete(f"/secrets/{UNKNOWN}?user={USER}", headers=JESS),
    ):
        assert (refused.status_code, refused.json()) == (404, {"error": "not_found"})


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer not-the-credential"}, {"Authorization": TOKEN}, {"Authorization": f"Basic {TOKEN}"}],
    ids=["none", "wrong", "no-scheme", "basic"],
)
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/fields"),
        ("POST", "/fields/token"),
        ("POST", "/forward"),
        ("GET", "/events"),
        ("DELETE", f"/secrets/{UNKNOWN}?user={USER}"),
        ("GET", "/unknown"),
    ],
)
async def test_any_caller_without_the_service_credential_is_refused(
    client: AsyncClient, headers: dict[str, str], method: str, path: str
) -> None:
    response = await client.request(method, path, headers=headers, json=NEW)

    assert (response.status_code, response.json()) == (401, {"error": "unauthorized"})


async def test_health_answers_without_the_credential(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.json() == {"status": "ok", "vault": "open", "reason": None}


async def test_no_value_reaches_a_log_or_an_answer(
    client: AsyncClient, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    values = ["sk-stored-4f1d", "sk-again-9c2e", "sk-refused-7a3b", "sk-extra-2b8c"]
    caplog.set_level(logging.DEBUG)
    with capture_logs() as events:
        field = await _open(client)
        answers = [
            await client.post(field, headers=JESS, content=values[0].encode()),
            await client.post(field, headers=JESS, content=values[1].encode()),
            await client.post(field, content=values[2].encode()),
            # A value in a place that isn't for one
            await client.post("/fields", headers=JESS, json=NEW | {"value": values[3]}),
            await client.get("/events", headers=JESS),
        ]

    assert [answer.status_code for answer in answers] == [200, 410, 401, 422, 200]
    assert len([event for event in events if event["event"] == "Request completed"]) == len(answers) + 1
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
        vault.store(user=USER, details=details(), value=value)
    except sqlite3.OperationalError:
        logger.exception("Exception in ASGI application")

    logged = output.getvalue()
    assert "OperationalError" in logged
    assert [secret for secret in (value, repr(key)[2:14]) if secret in logged] == []
