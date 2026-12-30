"""The `jess` command on the server."""

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from jess_host.arguments import build_parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        from jess_host.doctor.run import doctor  # noqa: PLC0415 - each command imports only what it runs
        from jess_host.doctor.system import SystemHost  # noqa: PLC0415

        return doctor(root=args.root, project=args.project, host=SystemHost(), as_json=args.json, out=sys.stdout)
    if args.command == "layout":
        return _layout(args.root)
    if args.command == "setup-code":
        from jess_host.setup_code import setup_code  # noqa: PLC0415

        return setup_code(args.root, sys.stdout, sys.stderr)
    named = {
        "install": _install,
        "restore": _restore,
        "update": _update,
        "status": _update,
        "go-back": _go_back,
        "home-route": _home_route,
        "recovery-kit": _vault,
        "rotate-key": _vault,
        "new-vault": _vault,
    }
    if args.command in named:
        return named[args.command](args)
    parser.print_help()
    return 0


def _leave_the_folder(root: Path) -> Path:
    """`root`, from `/` on: a rollback replaces folders, and run from one of them, every later command fails."""
    root = root.absolute()
    os.chdir("/")
    return root


def _update(args: argparse.Namespace) -> int:
    from jess_host.update.command import run_status, run_update  # noqa: PLC0415

    if args.command == "status":
        return run_status(args.root, sys.stdout)
    from jess_host.update.flow import How  # noqa: PLC0415

    how = How.CHECK if args.check else How.SCHEDULED if args.scheduled else How.BY_HAND
    return run_update(_leave_the_folder(args.root), retry_rollback=args.rollback, out=sys.stdout, how=how)


def _go_back(args: argparse.Namespace) -> int:
    from jess_host.go_back.command import run_go_back  # noqa: PLC0415

    return run_go_back(_leave_the_folder(args.root), sys.stdout)


def _home_route(args: argparse.Namespace) -> int:
    from jess_host.home_route.command import run_home_route  # noqa: PLC0415

    return run_home_route(_leave_the_folder(args.root), sys.stdout)


def _vault(args: argparse.Namespace) -> int:
    from jess_host.recovery_kit import recovery_kit  # noqa: PLC0415
    from jess_host.rotate_key import new_vault, rotate_key  # noqa: PLC0415

    if os.geteuid() != 0:
        sys.stderr.write(f"jess {args.command}: run it as root, with sudo\n")
        return 1
    run = {"recovery-kit": recovery_kit, "rotate-key": rotate_key, "new-vault": new_vault}[args.command]
    return run(args.root, sys.stdout, sys.stderr)


def _layout(root: Path) -> int:
    from jess_host.install.system import SystemMachine  # noqa: PLC0415
    from jess_host.update.folders import apply_layout  # noqa: PLC0415
    from jess_host.update.ports import UpdateError  # noqa: PLC0415

    try:
        changed = apply_layout(SystemMachine(), root)
    except UpdateError as error:
        sys.stderr.write(f"jess layout: {error}\n")
        return 1
    sys.stdout.writelines(f"{line}\n" for line in changed)
    return 0


def _restore(args: argparse.Namespace) -> int:
    if not args.test:
        return _install(args)
    from jess_host.restore_test.command import run_restore_test  # noqa: PLC0415

    return run_restore_test(args.root, sys.stdout)


def _install(args: argparse.Namespace) -> int:
    from jess_host.image_signature import verify_image  # noqa: PLC0415
    from jess_host.install.prompts import ConsoleAsker  # noqa: PLC0415
    from jess_host.install.release import release_from_package  # noqa: PLC0415
    from jess_host.install.run import Options, Session, install  # noqa: PLC0415
    from jess_host.install.system import SystemMachine  # noqa: PLC0415

    version = args.release or release_from_package()
    if version is None:
        sys.stderr.write(f"jess {args.command}: error: name the release to install, such as --release 0.2.0\n")
        return 2
    options = Options(
        root=args.root,
        version=version,
        repository=args.image,
        dry_run=args.command == "install" and args.dry_run,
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
    if args.command == "install":
        return install(session)
    from jess_host.restore.flow import restore  # noqa: PLC0415
    from jess_host.restore.system import NewServer, read_kit  # noqa: PLC0415

    return restore(session, NewServer(args.root), lambda: read_kit(args.kit, sys.stdout))
