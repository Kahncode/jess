import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field
from starlette.datastructures import Headers
from structlog.testing import capture_logs

from shared.core.log_masking import BodyCapture, is_secret_key, mask_secrets
from shared.core.logging import RequestIDLoggerMiddleware

SECRET = "hunter2"  # noqa: S105


class Login(BaseModel):
    user: str
    password: str = Field(min_length=12)


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.add_middleware(RequestIDLoggerMiddleware)

    @app.post("/login")
    def login(body: Login) -> dict[str, str]:
        return {"user": body.user, "accessToken": SECRET}

    @app.get("/health")
    def health() -> None: ...

    @app.get("/broken/health")
    def broken_health() -> None:
        raise RuntimeError

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    "key",
    ["access_token", "accessToken", "IDToken", "clientSecret", "X-API-Key", "Set-Cookie", "userPassword", "privateKey"],
)
def test_secret_keys(key: str) -> None:
    assert is_secret_key(key)


@pytest.mark.parametrize("key", ["user", "key", "author", "content-type", "x-request-id"])
def test_ordinary_keys(key: str) -> None:
    assert not is_secret_key(key)


def test_nested_secrets_are_masked_but_not_token_counts() -> None:
    value = {"input_tokens": 5, "tokens": [SECRET], "nested": [{"password": {"value": SECRET}, "name": "a"}]}
    assert mask_secrets(value) == {"input_tokens": 5, "tokens": "***", "nested": [{"password": "***", "name": "a"}]}


@pytest.mark.parametrize("password", [SECRET, SECRET * 3])
def test_no_secret_in_the_request_log(client: TestClient, password: str) -> None:
    """Covers the accepted request, and the rejected one whose 422 response repeats the password."""
    with capture_logs() as logs:
        response = client.post(
            f"/login?api_key={SECRET}&page=2",
            json={"user": "sam", "password": password},
            headers={"Authorization": f"Bearer {SECRET}", "Cookie": f"session={SECRET}", "X-API-Key": SECRET},
        )
    assert SECRET in response.text  # the client's response is untouched
    (log,) = logs
    assert SECRET not in json.dumps(log)
    assert log["http_request"]["query_params"] == {"api_key": "***", "page": "2"}
    assert log["http_request"]["body"] == {"user": "sam", "password": "***"}


def test_only_failed_health_checks_are_logged(client: TestClient) -> None:
    with capture_logs() as logs:
        client.get("/health")
        client.get("/broken/health")
    (log,) = logs
    assert log["http_request"]["url"] == "/broken/health"
    assert log["http_response"]["status_code"] == 500


@pytest.mark.parametrize(
    ("content_type", "body"),
    [("text/plain", b'{"a": 1}'), ("application/json", b"{"), ("application/json", b"[" * 4000 + b"]" * 4000)],
)
def test_bodies_that_are_not_valid_json_are_left_out(content_type: str, body: bytes) -> None:
    capture = BodyCapture(Headers({"content-type": content_type}))
    capture.add(body)
    assert capture.size == len(body)
    if content_type == "text/plain" or body == b"{":
        assert capture.value() is None
    else:
        capture.value()  # must not raise, however deep the nesting
