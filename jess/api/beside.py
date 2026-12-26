"""An app served beside the API by the same process, on a port of its own that the tailnet proxy never reaches."""

import asyncio
import contextlib
import hashlib
import hmac
from collections.abc import AsyncIterator, Awaitable, Callable, Generator
from http import HTTPStatus
from pathlib import Path
from typing import Annotated

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from shared.core.logging import get_logger

_bearer = HTTPBearer(auto_error=False)


def token_digest(path: Path | None, *, of: str) -> bytes | None:
    """
    The token's SHA-256, or None when no token is configured: then every request is refused.

    `of`: whose it is, for the log.
    """
    try:
        token = path.read_text(encoding="utf-8").strip() if path else ""
    except OSError as error:
        get_logger().warning(f"{of} token can't be read: its API refuses every request", error=repr(error))
        return None
    if not token:
        get_logger().warning(f"No token is configured: {of} API refuses every request")
        return None
    return hashlib.sha256(token.encode()).digest()


def require_token(expected: bytes | None) -> Callable[..., Awaitable[None]]:
    """The dependency that lets in only who presents this token."""

    async def required(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> None:
        presented = hashlib.sha256(credentials.credentials.encode() if credentials else b"").digest()
        # Digests of equal length, compared in constant time: neither the token's content nor its length leaks
        if expected is None or not hmac.compare_digest(presented, expected):
            raise HTTPException(HTTPStatus.UNAUTHORIZED, "A token is required", headers={"WWW-Authenticate": "Bearer"})

    return required


class _Server(uvicorn.Server):
    """uvicorn's server, which leaves the stop signals to the app's: the app's lifespan stops this one."""

    def __init__(self, config: uvicorn.Config) -> None:
        super().__init__(config)
        self.ready = asyncio.Event()

    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None]:
        yield

    async def startup(self, sockets: list | None = None) -> None:  # pyright: ignore[reportMissingTypeArgument]
        await super().startup(sockets)
        self.ready.set()


async def _serve(server: _Server, name: str) -> None:
    try:
        await server.serve()
    except SystemExit as error:  # uvicorn exits when it can't listen, such as on a port already taken
        msg = f"{name} could not start"
        raise RuntimeError(msg) from error


@contextlib.asynccontextmanager
async def serve_beside(app: FastAPI, host: str, port: int, *, name: str) -> AsyncIterator[tuple[str, int]]:
    """Serve the app until the block ends, and give the address it listens on. Raise if it can't listen."""
    server = _Server(uvicorn.Config(app, host=host, port=port, lifespan="off", log_config=None))
    serving = asyncio.create_task(_serve(server, name))
    ready = asyncio.create_task(server.ready.wait())
    await asyncio.wait({serving, ready}, return_when=asyncio.FIRST_COMPLETED)
    if not server.ready.is_set():
        ready.cancel()
        await serving  # raises why it stopped
        msg = f"{name} stopped before it started"
        raise RuntimeError(msg)
    try:
        address, listened = server.servers[0].sockets[0].getsockname()[:2]
        yield address, listened
    finally:
        server.should_exit = True
        await serving
