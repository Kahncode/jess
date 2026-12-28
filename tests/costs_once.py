"""
What most tests would pay for again, though none is about it: left out, by `costs_once` in `tests/conftest.py`.
"""

import sqlite3
from typing import Any

import pytest
import structlog

from jess.settings import JessSettings
from shared.core.logging import configure_logging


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
