import io
import json
import logging
from collections.abc import Iterator

import httpx2 as httpx
import pytest
import structlog
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient

from shared.core.logging import (
    RequestIDLoggerMiddleware,
    configure_structlog,
    forward_request_id,
    get_logger,
    get_request_id,
)
from shared.core.request_context import RequestContextMiddleware

LIBRARY = "some.library"
UUID_LENGTH = 36


@pytest.fixture
def output() -> Iterator[io.StringIO]:
    """Stream of a temporary root handler, the logging configuration is restored after the test."""
    config = structlog.get_config()
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    stream = io.StringIO()
    root.handlers[:] = [logging.StreamHandler(stream)]
    root.setLevel(logging.INFO)
    yield stream
    root.handlers[:] = handlers
    root.setLevel(level)
    structlog.configure(**config)


def set_up(*, json_logs: bool) -> None:
    logging.getLogger().handlers[0].setFormatter(configure_structlog(json_logs=json_logs))


def build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIDLoggerMiddleware)
    app.add_middleware(RequestContextMiddleware)

    @app.get("/library")
    def library() -> None:
        logging.getLogger(LIBRARY).info("from a %s", "library")

    @app.websocket("/ws")
    async def websocket(ws: WebSocket) -> None:
        await ws.accept()
        logging.getLogger(LIBRARY).info("from a library")
        get_logger().info("from us")
        await ws.send_text(get_request_id() or "")
        await ws.close()

    @app.get("/call")
    async def call() -> dict[str, str | None]:
        """Call another service, which answers with the request ID it received."""
        other_service = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"received": request.headers.get("X-Request-ID")})
        )
        async with httpx.AsyncClient(
            transport=other_service, event_hooks={"request": [forward_request_id]}
        ) as http_client:
            return (await http_client.get("http://other-service/")).json()

    return app


def test_json_logs_of_libraries_have_the_request_id(output: io.StringIO) -> None:
    set_up(json_logs=True)
    with TestClient(build_app()) as client:
        client.get("/library", headers={"X-Request-ID": "rid-1"})
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    line = next(line for line in lines if line["logger"] == LIBRARY)
    assert line["event"] == "from a library"
    assert line["level"] == "info"
    assert line["request_id"] == "rid-1"


@pytest.mark.parametrize("supplied", ["rid-1", None])
def test_websocket_logs_have_the_request_id(output: io.StringIO, supplied: str | None) -> None:
    set_up(json_logs=True)
    headers = {"X-Request-ID": supplied} if supplied else {}
    with TestClient(build_app()) as client, client.websocket_connect("/ws", headers=headers) as ws:
        request_id = ws.receive_text()
    assert request_id == supplied if supplied else len(request_id or "") == UUID_LENGTH
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    ids = {line["event"]: line.get("request_id") for line in lines}
    assert ids["from a library"] == ids["from us"] == request_id


def test_json_exception_is_one_line(output: io.StringIO) -> None:
    set_up(json_logs=True)
    try:
        raise ValueError("boom")  # noqa: EM101, TRY301
    except ValueError:
        structlog.stdlib.get_logger().exception("failed")
    (line,) = output.getvalue().splitlines()
    assert "ValueError: boom" in json.loads(line)["exception"]


@pytest.mark.parametrize(("variable", "colored"), [("FORCE_COLOR", True), ("NO_COLOR", False)])
def test_console_colors(output: io.StringIO, monkeypatch: pytest.MonkeyPatch, variable: str, *, colored: bool) -> None:
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv(variable, "1")
    set_up(json_logs=False)
    structlog.stdlib.get_logger().info("hello", key="value")
    assert "hello" in output.getvalue()
    assert ("\x1b[" in output.getvalue()) is colored


def test_request_id_is_forwarded_to_other_services() -> None:
    with TestClient(build_app()) as client:
        assert client.get("/call", headers={"X-Request-ID": "rid-2"}).json() == {"received": "rid-2"}
        generated = client.get("/call")
    assert generated.json() == {"received": generated.headers["X-Request-ID"]}


@pytest.mark.parametrize("bad", ["x" * 129, "a b", 'a"}{"level":"error'])
def test_unsafe_request_id_is_replaced(bad: str) -> None:
    with TestClient(build_app()) as client:
        request_id = client.get("/library", headers={"X-Request-ID": bad}).headers["X-Request-ID"]
    assert request_id != bad
    assert len(request_id) == UUID_LENGTH
