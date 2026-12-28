"""
What most tests would pay for again, though none is about it: worked out once for a run, or left out.

Each takes the patches of the run, from `costs_once` in `tests/conftest.py`.
"""

import sqlite3
from typing import Any

import pytest
import structlog
from fastapi import FastAPI
from sqlalchemy.dialects.postgresql.psycopg import PGDialectAsync_psycopg
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from jess.api import main
from jess.db import database
from jess.settings import JessSettings
from shared.core.logging import configure_logging


def share_routes(patched: pytest.MonkeyPatch) -> None:
    """
    Every app of a run shares its routes: they depend on the code alone, and a request brings its own app.

    FastAPI works them all out again at each new app's first request, 0.3 seconds of CPU in most tests of the API.
    """
    first = FastAPI()
    main.add_routes(first)
    # Without the first app's own, such as /docs
    own = len(FastAPI().router.routes)

    def add_routes(app: FastAPI) -> None:
        app.router.routes.extend(first.router.routes[own:])
        app.exception_handlers.update(first.exception_handlers)

    patched.setattr(main, "add_routes", add_routes)


def share_statements(patched: pytest.MonkeyPatch) -> None:
    """
    Every engine of a run shares its compiled statements: a test's new one would compile hundreds again.

    SQLAlchemy keeps them by dialect, which each engine has its own of. All are the same here: one server, and the
    settings of `Database` alone.
    """
    patched.setattr(PGDialectAsync_psycopg, "__eq__", lambda one, other: type(one) is type(other))
    patched.setattr(PGDialectAsync_psycopg, "__hash__", lambda one: hash(type(one)))
    compiled: dict[Any, Any] = {}

    def create(*args: Any, **options: Any) -> AsyncEngine:  # noqa: ANN401
        return create_async_engine(*args, **options, execution_options={"compiled_cache": compiled})

    patched.setattr(database, "create_async_engine", create)


def vaults_not_waiting_for_the_disk(patched: pytest.MonkeyPatch) -> None:
    """SQLite's files reach the disk when they may, as those of the tests' PostgreSQL: none outlives a power cut."""
    connect = sqlite3.connect

    def connected(*args: Any, **kwargs: Any) -> sqlite3.Connection:  # noqa: ANN401
        connection = connect(*args, **kwargs)
        connection.execute("PRAGMA synchronous = OFF")
        return connection

    patched.setattr(sqlite3, "connect", connected)


def plain_tracebacks() -> None:
    """The log's tracebacks are plain text: drawn as in a developer's console, each took up to a second of CPU."""
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(structlog.dev, "RichTracebackFormatter", lambda **_: structlog.dev.plain_traceback)
        # Once per process: the apps the tests make keep it
        configure_logging(JessSettings.load())
