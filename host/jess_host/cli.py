"""The `jess` command on the server. More subcommands (update, status) come in later milestones."""

import argparse
import os
import sys
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from jess_host.image_signature import IMAGE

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
    _add_install(commands)
    return parser


def _add_install(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    install = commands.add_parser(
        "install",
        help="review this server, offer to fix its gaps, then install and start Jess",
        description="Review this server, offer to fix each gap (nothing changes without your yes), then install and "
        "start Jess, served over HTTPS on your tailnet only. Safe to run again: it fixes what differs.",
    )
    install.add_argument(
        "--release", help="the version to install, such as 0.2.0 (default: the release uvx installed this command from)"
    )
    install.add_argument("--root", type=Path, default=Path(DEFAULT_ROOT), help="Jess's folder (default: %(default)s)")
    install.add_argument(
        "--image",
        default=IMAGE,
        help="the image's repository (default: %(default)s); a mirror's images must still be signed by the release workflow",
    )
    install.add_argument("--dry-run", action="store_true", help="list what would change, and change nothing")
    install.add_argument(
        "--yes", action="store_true", help="answer yes to every question, except closing SSH to the internet"
    )
    install.add_argument("--decline-fixes", action="store_true", help="answer no to every fix the review offers")
    # Never the key itself: an argument is visible to every user of the server
    install.add_argument(
        "--auth-key-file", type=Path, help="sign in to Tailscale with the auth key in this file, instead of asking"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        from jess_host.doctor.run import doctor  # noqa: PLC0415 - each command imports only what it runs
        from jess_host.doctor.system import SystemHost  # noqa: PLC0415

        return doctor(root=args.root, project=args.project, host=SystemHost(), as_json=args.json, out=sys.stdout)
    if args.command == "install":
        return _install(args)
    parser.print_help()
    return 0


def _install(args: argparse.Namespace) -> int:
    from jess_host.image_signature import verify_image  # noqa: PLC0415
    from jess_host.install.prompts import ConsoleAsker  # noqa: PLC0415
    from jess_host.install.release import release_from_package  # noqa: PLC0415
    from jess_host.install.run import Options, Session, install  # noqa: PLC0415
    from jess_host.install.system import SystemMachine  # noqa: PLC0415

    version = args.release or release_from_package()
    if version is None:
        sys.stderr.write("jess install: error: name the release to install, such as --release 0.2.0\n")
        return 2
    options = Options(
        root=args.root,
        version=version,
        repository=args.image,
        dry_run=args.dry_run,
        decline_fixes=args.decline_fixes,
        auth_key_file=args.auth_key_file,
    )
    session = Session(
        options=options,
        machine=SystemMachine(),
        asker=ConsoleAsker(sys.stdout, assume_yes=args.yes),
        verify=lambda repository, digest: verify_image(digest, image=repository),
        out=sys.stdout,
    )
    return install(session)
