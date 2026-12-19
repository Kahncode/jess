"""The `jess` command on the server. More subcommands (install, update, status) come in later milestones."""

import argparse
import os
import sys
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

DEFAULT_ROOT = "/srv/jess"
DEFAULT_PROJECT = "jess"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jess", description="Install, update and check Jess on this server.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('jess-host')}")
    commands = parser.add_subparsers(dest="command")
    doctor = commands.add_parser("doctor", help="check this server; exits 1 on a failure, never on a warning")
    doctor.add_argument("--security", action="store_true", required=True, help="run the security self-check")
    doctor.add_argument("--json", action="store_true", help="print the results as JSON, for the updater")
    doctor.add_argument(
        "--root",
        type=Path,
        default=Path(os.environ.get("JESS_ROOT", DEFAULT_ROOT)),
        help=f"Jess's folder (default: $JESS_ROOT, or {DEFAULT_ROOT})",
    )
    doctor.add_argument("--project", default=DEFAULT_PROJECT, help="the Compose project's name (default: %(default)s)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        from jess_host.doctor.run import doctor  # noqa: PLC0415 - each command imports only what it runs
        from jess_host.doctor.system import SystemHost  # noqa: PLC0415

        return doctor(root=args.root, project=args.project, host=SystemHost(), as_json=args.json, out=sys.stdout)
    parser.print_help()
    return 0
