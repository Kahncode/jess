import logging
import os
import re
import sys
import time
import uuid
from collections.abc import Sequence
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import Request
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from structlog.contextvars import bound_contextvars
from structlog.typing import Processor

from shared.core.config import AppEnvironment, Settings
from shared.core.log_masking import BodyCapture, mask_secrets
from shared.core.request_context import request_context

REQUEST_ID_HEADER = "X-Request-ID"
_PRIVATE_STATE = "keep_out_of_log"
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")

_HEALTH_PATHS = ("/health", "/ready")

# A line per request, connection step or query: only their warnings and errors are logged, at any log level
QUIET_LIBRARIES = ("asyncio", "httpcore", "httpx", "httpx2", "psycopg", "urllib3")
# Uvicorn installs its own handlers on these, they are removed so that its lines go through ours
_UVICORN_LOGGERS = ("uvicorn", "uvicorn.access", "uvicorn.error")

_logging_configured: bool = False


def configure_logging(settings: Settings) -> None:
    """Configure logging from the settings, once: colored console output in the local environment, JSON elsewhere."""
    global _logging_configured  # noqa: PLW0603
    if _logging_configured:
        return

    _logging_configured = True

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        configure_structlog(
            json_logs=settings.app_environment != AppEnvironment.LOCAL,
        )
    )

    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())
    for name in QUIET_LIBRARIES:
        logging.getLogger(name).setLevel(logging.WARNING)
    for name in _UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    # RequestIDLoggerMiddleware logs the requests. This one would repeat them, with the secrets of the query string
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def configure_structlog(*, json_logs: bool, extra_processors: Sequence[Processor] = ()) -> logging.Formatter:
    """
    Send structlog's output to the standard `logging`, and return the formatter to set on the handler.

    Logs of other libraries go through the same processors as ours, so they have the same format and the `request_id`.
    `extra_processors` run last before the JSON rendering, they are not used for the console.
    """
    shared: list[Processor] = [
        # Add what is bound to the current context, such as the request_id
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        # Perform %-style formatting.
        structlog.stdlib.PositionalArgumentsFormatter(),
        # If the "stack_info" key in the event dict is true, remove it and
        # render the current stack trace in the "stack" key.
        structlog.processors.StackInfoRenderer(),
    ]
    renderer: Processor
    if json_logs:
        shared += _json_processors(extra_processors)
        renderer = structlog.processors.JSONRenderer()
    else:
        shared.append(structlog.processors.TimeStamper(fmt="%Y-%m-%d %H:%M:%S", utc=False))
        # FORCE_COLOR keeps the colors when the output is piped, e.g. by a process manager
        force_colors = bool(os.getenv("FORCE_COLOR"))
        colors = not os.getenv("NO_COLOR") and (force_colors or sys.stdout.isatty())
        renderer = structlog.dev.ConsoleRenderer(
            colors=colors,
            force_colors=force_colors,
            # structlog's default prints each frame's local variables, which can hold a secret's value or a key
            exception_formatter=structlog.dev.RichTracebackFormatter(show_locals=False),
        )

    structlog.configure(
        processors=[
            # If log level is too low, abort pipeline and throw away log entry.
            structlog.stdlib.filter_by_level,
            *shared,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
    )


def _json_processors(extra_processors: Sequence[Processor]) -> list[Processor]:
    return [
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        # Render exc_info with its traceback into the "exception" key.
        structlog.processors.format_exc_info,
        # If some value is in bytes, decode it to a Unicode str.
        structlog.processors.UnicodeDecoder(),
        structlog.processors.CallsiteParameterAdder(
            {
                structlog.processors.CallsiteParameter.FILENAME,
                structlog.processors.CallsiteParameter.FUNC_NAME,
                structlog.processors.CallsiteParameter.LINENO,
            }
        ),
        *extra_processors,
    ]


# Pure ASGI middleware to assign request_id and logger, and log one line per request
class RequestIDLoggerMiddleware:
    """
    Logs "Request completed" with the method, path, query parameters, headers, status and time of each request.

    With `log_full`, JSON bodies up to 8 KiB are included. Values that look like secrets are masked, see `log_masking`.
    Successful health checks are not logged, nor the query and bodies of a request marked with `keep_out_of_log`.
    """

    def __init__(self, app: ASGIApp, *, log_full: bool = True) -> None:
        self.app = app
        self.log_full = log_full

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        connection = HTTPConnection(scope)

        # Keep the caller's request ID, so one ID follows a call across services. It ends up in the logs and in our
        # outgoing calls, so anything but a short and plain value is replaced
        request_id = connection.headers.get(REQUEST_ID_HEADER, "")
        if not _VALID_REQUEST_ID.fullmatch(request_id):
            request_id = str(uuid.uuid4())
        connection.state.request_id = request_id
        connection.state.logger = structlog.stdlib.get_logger().bind(request_id=request_id)

        # Every log line of this request has the ID, including those of other libraries. A WebSocket keeps one ID for as
        # long as it is open, and is not logged itself
        with bound_contextvars(request_id=request_id):
            if scope["type"] == "http":
                await self._handle_request(Request(scope), receive, send)
            else:
                await self.app(scope, receive, send)

    async def _handle_request(self, request: Request, receive: Receive, send: Send) -> None:
        start_time = time.perf_counter()
        status_code = 500  # What the client gets if the app raises before it responds
        processing_time_ms: int | None = None
        request_body = BodyCapture(request.headers)
        response_body = BodyCapture(Headers())

        async def receive_wrapper() -> Message:
            message = await receive()
            if message["type"] == "http.request":
                request_body.add(message.get("body", b""))
            return message

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, processing_time_ms, response_body
            if message["type"] == "http.response.start":
                status_code = message["status"]
                processing_time_ms = _elapsed_ms(start_time)
                response_body = BodyCapture(Headers(raw=message["headers"]))
                # Inject request_id into response headers
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request.state.request_id
            elif message["type"] == "http.response.body":
                response_body.add(message.get("body", b""))
            await send(message)

        try:
            await self.app(request.scope, receive_wrapper, send_wrapper)
        finally:
            # IMPORTANT NOTE: This is logged once the app has fully returned (body streamed, background tasks done), but
            # processing_time is measured up to the start of the response, i.e. the time taken to produce it.
            if not request.url.path.endswith(_HEALTH_PATHS) or status_code >= HTTPStatus.BAD_REQUEST:
                http_request: dict[str, Any] = {
                    "method": request.method,
                    "url": request.url.path,
                    "query_params": mask_secrets(dict(request.query_params)),
                    "headers": mask_secrets(dict(request.headers)),
                }
                private = getattr(request.state, _PRIVATE_STATE, False)
                if private:
                    del http_request["query_params"]
                http_response: dict[str, Any] = {
                    "status_code": status_code,
                    "processing_time": _elapsed_ms(start_time) if processing_time_ms is None else processing_time_ms,
                    "size": response_body.size,
                }
                if self.log_full and not private:
                    http_request["body"] = request_body.value()
                    http_response["body"] = response_body.value()
                request.state.logger.info("Request completed", http_request=http_request, http_response=http_response)


def keep_out_of_log(request: Request) -> None:
    """A route's dependency: its request is logged without what was asked and answered, such as your contacts."""
    setattr(request.state, _PRIVATE_STATE, True)


def _elapsed_ms(start_time: float) -> int:
    return int((time.perf_counter() - start_time) * 1000)


# always returns a logger, without context if necessary
def get_logger(request: Request | None = None) -> structlog.stdlib.BoundLogger:
    if request:
        return request.state.logger
    try:
        ctx_request = request_context.get()
    except LookupError:
        return structlog.stdlib.get_logger()
    else:
        # No logger is bound if the app does not use RequestIDLoggerMiddleware
        return getattr(ctx_request.state, "logger", None) or structlog.stdlib.get_logger()


def get_request_id(request: Request | None = None) -> str | None:
    if request:
        return getattr(request.state, "request_id", None)
    try:
        ctx_request = request_context.get()
    except LookupError:
        return None
    else:
        return getattr(ctx_request.state, "request_id", None)


async def forward_request_id(request: Any) -> None:  # noqa: ANN401
    """
    HTTPX request hook: send the current request ID to the service being called, so its logs can be matched with ours.

    Use it on every client that calls another of our services:
    `httpx.AsyncClient(event_hooks={"request": [forward_request_id]})`
    """
    if request_id := get_request_id():
        request.headers.setdefault(REQUEST_ID_HEADER, request_id)
