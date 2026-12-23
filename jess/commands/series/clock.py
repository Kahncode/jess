"""The series' clock: the commands and the engine read the time here, so tests can set it."""

from datetime import UTC, datetime


def now() -> datetime:
    return datetime.now(UTC)
