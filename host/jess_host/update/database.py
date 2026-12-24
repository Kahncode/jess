"""
The database's dump and restore.

They run inside the PostgreSQL container as its superuser, which connects only there
(deploy/postgres/pg_hba.conf). The dump streams to and from a file of the snapshot: it is never held in memory.
"""

import contextlib
import subprocess
from collections.abc import Sequence
from pathlib import Path

from jess_host.install.stack import compose
from jess_host.update.ports import UpdateError

TIMEOUT_SECONDS = 3600
DATABASE = "jess"
# In every dump of Jess's database: a dump without it isn't one
MARKER = "alembic_version"


def postgres_exec(root: Path, *argv: str) -> list[str]:
    return list(compose(root, "exec", "--no-TTY", "--user", "postgres", "postgres", *argv))


def run_command(argv: Sequence[str], *, stdin: Path | None = None, stdout: Path | None = None) -> str:
    """Run a command with a file as its input or output. Return its output otherwise; raise why it failed."""
    try:
        with contextlib.ExitStack() as files:
            source = files.enter_context(stdin.open("rb")) if stdin else subprocess.DEVNULL
            target = files.enter_context(stdout.open("wb")) if stdout else subprocess.PIPE
            completed = subprocess.run(  # noqa: S603 - arguments built here, no shell
                list(argv), stdin=source, stdout=target, stderr=subprocess.PIPE, timeout=TIMEOUT_SECONDS, check=False
            )
    except (OSError, subprocess.TimeoutExpired) as error:
        msg = f"`{_name(argv)}` didn't run: {error}"
        raise UpdateError(msg) from error
    if completed.returncode != 0:
        lines = completed.stderr.decode(errors="replace").strip().splitlines() or ["no message"]
        msg = f"`{_name(argv)}` failed: {lines[-1]}"
        raise UpdateError(msg)
    return completed.stdout.decode(errors="replace") if completed.stdout else ""


def _name(argv: Sequence[str]) -> str:
    return next((part for part in argv if part.startswith(("pg_", "psql"))), argv[0])


def dump(root: Path, path: Path) -> None:
    """With --create: the database's own owner and grants (CONNECT for the app account only) come back with it."""
    path.touch(mode=0o600)
    run_command(postgres_exec(root, "pg_dump", "--format", "custom", "--create", "--dbname", DATABASE), stdout=path)


def check(root: Path, path: Path) -> None:
    """The dump reads back: pg_restore lists its contents, Jess's tables among them."""
    listing = run_command(postgres_exec(root, "pg_restore", "--list"), stdin=path)
    if MARKER not in listing:
        msg = "pg_restore reads the dump, but Jess's tables aren't in it"
        raise UpdateError(msg)


def restore(root: Path, path: Path) -> None:
    """
    Drop the database, then create it again from the dump, as it was.

    Safe to run again after a failure: the database is dropped first each time.
    """
    drop = f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)"
    run_command(
        postgres_exec(
            root, "psql", "--no-psqlrc", "--set", "ON_ERROR_STOP=1", "--dbname", "postgres", "--command", drop
        )
    )
    run_command(postgres_exec(root, "pg_restore", "--create", "--exit-on-error", "--dbname", "postgres"), stdin=path)
