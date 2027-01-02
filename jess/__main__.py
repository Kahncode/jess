"""
`python -m jess <command>`: the image's entry point, and how to run Jess in development.

- `api [--reload]`: the API, served by uvicorn.
- `worker`: the job worker.
- `migrate <alembic command>`: the migrations, such as `migrate upgrade head`. Never run by `api` or `worker`.
- `healthcheck api|worker`: the container's health check, see `jess.healthcheck`.
- `routes`: the API's routes under /api as JSON, with whether each is public, for `jess doctor --security`.
- `setup-code`: a new setup code, which creates a passkey (`jess.access.command`). `jess setup-code` runs it on a server.
- `brain-search QUERY`: the pages that answer it as JSON, as the app finds them (`jess.commands.brain.command`).
- `send-probe`: whether each mailbox's sign-in could send mail, for `jess doctor --security` (`jess.send_probe`).
- `confined [PATH…]`: tries to get out of the process that reads files, for CI and for you (`jess.parsing.probe`).
- `sandbox-probe`: what a run in the `sandbox` container could reach, tried from inside runs, for `jess doctor --security`
  and CI (`jess.sandbox.probe`).
- `home-probe`: whether the route through your home still keeps out of your tailnet, for `jess doctor --security`
  (`jess.web.home.probe`).
- `data save|go-back TIME|return-to COMMIT|restore BUNDLE [OBJECTS]|objects BUNDLE`: the data repository while Jess is stopped, for
  the host tools (`jess.data_command`).
- `secrets [serve|create-key|recovery-kit|rotate-key|new-vault|fetch|write-rules|
  mail-rules|drive-rules|create-egress-keys|egress-rules|push-rules]`: the `secrets` container's process, which imports nothing of `jess` (`jess_secrets.main`).
- `backups [run|now|install-wal-g]`: the `backups` container's process, which imports nothing of `jess` either
  (`jess_backups.main`).
"""

import argparse
import os
import sys
from collections.abc import Sequence

# Files are group-readable and group-writable, so the host user's group can open what Jess writes (tech §1.14)
UMASK = 0o002
# The vault and its key stay owner-only (tech §1.14)
SECRETS_UMASK = 0o077
# The database's backups are read through the group, and written by PostgreSQL's user alone
BACKUPS_UMASK = 0o027
_UMASKS = {"secrets": SECRETS_UMASK, "backups": BACKUPS_UMASK}
SECRETS_ACTIONS = (
    "serve",
    "create-key",
    "recovery-kit",
    "rotate-key",
    "new-vault",
    "fetch",
    "write-rules",
    "mail-rules",
    "drive-rules",
    "create-egress-keys",
    "egress-rules",
    "push-rules",
)


def _api(*, reload: bool) -> None:
    import uvicorn  # noqa: PLC0415 - each command imports only what it runs

    from jess.settings import get_settings  # noqa: PLC0415
    from shared.core.event_loop import UVICORN_LOOP  # noqa: PLC0415

    api = get_settings().api
    uvicorn.run(
        "jess.api.main:create_app",
        factory=True,
        host=api.host,
        port=api.port,
        loop=UVICORN_LOOP,
        reload=reload,
        # Logging is Jess's own (shared.core.logging), uvicorn's lines go through it
        log_config=None,
    )


def _worker() -> None:
    from jess.settings import get_settings  # noqa: PLC0415
    from jess.worker.main import run_worker  # noqa: PLC0415
    from shared.core.event_loop import run  # noqa: PLC0415
    from shared.core.logging import configure_logging  # noqa: PLC0415

    settings = get_settings()
    configure_logging(settings)
    run(run_worker(settings))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m jess", description="Run a Jess process.")
    commands = parser.add_subparsers(dest="command", required=True)
    api = commands.add_parser("api", help="serve the API")
    api.add_argument("--reload", action="store_true", help="restart when the code changes (development)")
    commands.add_parser("worker", help="run the job worker")
    healthcheck = commands.add_parser("healthcheck", help="exit 0 if the API or the worker is healthy, 1 if not")
    healthcheck.add_argument("process", choices=["api", "worker"])
    commands.add_parser("routes", help="list the API's routes under /api as JSON, for the security self-check")
    commands.add_parser("setup-code", help="print a new setup code, which creates a passkey; it replaces the last one")
    search = commands.add_parser("brain-search", help="find pages of the brain, as JSON")
    search.add_argument("query")
    commands.add_parser("send-probe", help="say whether each mailbox's sign-in could send mail; nothing is sent")
    confined = commands.add_parser("confined", help="try to get out of the process that reads the files you add")
    confined.add_argument("paths", nargs="*", help="files this process can read, for that one to try")
    commands.add_parser("sandbox-probe", help="try to get out of a run in the sandbox, and say which rules hold")
    commands.add_parser("home-probe", help="try the route through your home, and say which of its rules hold")
    data = commands.add_parser("data", help="the data repository while Jess is stopped, for the host tools")
    data.add_argument("action", choices=["save", "go-back", "return-to", "restore", "objects"])
    data.add_argument("given", nargs="*", help="the time, the commit, or the bundle and the folder of its objects")
    secrets = commands.add_parser("secrets", help="run the secrets container: its vault and its service")
    secrets.add_argument("action", nargs="?", default="serve", choices=SECRETS_ACTIONS)
    backups = commands.add_parser("backups", help="run the backups container: the database's nightly full backup")
    backups.add_argument("action", nargs="?", default="run", choices=["run", "now", "install-wal-g"])
    migrate = commands.add_parser("migrate", help="run an Alembic command, such as `upgrade head`", add_help=False)
    migrate.add_argument("alembic_args", nargs=argparse.REMAINDER)
    return parser


def _told(args: argparse.Namespace) -> int:
    """The commands that print an answer, for the host tools."""
    from jess.settings import get_settings  # noqa: PLC0415

    match args.command:
        case "routes":
            from jess.api.listing import print_routes  # noqa: PLC0415

            return print_routes(sys.stdout)
        case "setup-code":
            from jess.access.command import print_setup_code  # noqa: PLC0415

            return print_setup_code(get_settings(), sys.stdout, sys.stderr)
        case "send-probe":
            from jess.send_probe import print_send_probe  # noqa: PLC0415

            return print_send_probe(get_settings(), sys.stdout)
        case "home-probe":
            from jess.web.home.probe import print_home_probe  # noqa: PLC0415
            from shared.core.event_loop import run  # noqa: PLC0415

            return run(print_home_probe(get_settings(), sys.stdout, sys.stderr))
        case "brain-search":
            from jess.commands.brain.command import print_search  # noqa: PLC0415

            return print_search(get_settings(), args.query, sys.stdout, sys.stderr)
        case _:
            from jess.data_command import main as data_main  # noqa: PLC0415

            return data_main(get_settings(), args.action, args.given, sys.stdout, sys.stderr)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    os.umask(_UMASKS.get(args.command, UMASK))
    match args.command:
        case "api":
            _api(reload=args.reload)
        case "worker":
            _worker()
        case "healthcheck":
            from jess.healthcheck import main as healthcheck_main  # noqa: PLC0415
            from jess.settings import get_settings  # noqa: PLC0415

            sys.exit(healthcheck_main(args.process, get_settings()))
        case "routes" | "setup-code" | "send-probe" | "home-probe" | "brain-search" | "data":
            sys.exit(_told(args))
        case "confined":
            from jess.parsing.probe import print_probe  # noqa: PLC0415
            from shared.core.event_loop import run  # noqa: PLC0415

            sys.exit(run(print_probe(args.paths, sys.stdout, sys.stderr)))
        case "sandbox-probe":
            from jess.sandbox.probe import print_probe  # noqa: PLC0415
            from jess.settings import get_settings  # noqa: PLC0415
            from shared.core.event_loop import run  # noqa: PLC0415

            sys.exit(run(print_probe(get_settings().sandbox, sys.stdout, sys.stderr)))
        case "secrets":
            from jess_secrets.main import main as secrets_main  # noqa: PLC0415

            sys.exit(secrets_main(args.action))
        case "backups":
            from jess_backups.main import main as backups_main  # noqa: PLC0415

            sys.exit(backups_main(args.action))
        case "migrate":
            from jess.migrate import main as migrate_main  # noqa: PLC0415

            migrate_main(args.alembic_args)


if __name__ == "__main__":
    main(sys.argv[1:])
