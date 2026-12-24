"""The `jess` command on the server."""

import argparse
import os
import sys
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from jess_host.image_signature import IMAGE

DEFAULT_ROOT = "/srv/jess"
DEFAULT_PROJECT = "jess"


def _version() -> str:
    """The release these host tools are. Their package's version is a placeholder: no release writes into it."""
    from jess_host.install.host_tools import installed_version  # noqa: PLC0415
    from jess_host.install.release import release_from_package  # noqa: PLC0415

    return installed_version(Path(sys.prefix)) or release_from_package() or version("jess-host")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jess", description="Install, update and check Jess on this server.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {_version()}")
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
    _add_update(commands)
    _add_going_back(commands)
    _add_layout(commands)
    setup_code = commands.add_parser(
        "setup-code",
        help="print a code that creates a passkey: the first time, or after losing every passkey",
        description="Print a new setup code. Type it in Jess, under Use a code, to create a passkey on that device. "
        "It works once, for 15 minutes, and stops working after five wrong tries; a new one replaces the last one.",
    )
    setup_code.add_argument(
        "--root",
        type=Path,
        default=Path(os.environ.get("JESS_ROOT", DEFAULT_ROOT)),
        help=f"Jess's folder (default: $JESS_ROOT, or {DEFAULT_ROOT})",
    )
    _add_vault(commands)
    return parser


def _add_vault(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    kit = commands.add_parser(
        "recovery-kit",
        help="print the recovery kit, which brings your vault back on a new server",
        description="Write the current recovery kit to a file only root can read, and print it. It holds the key to "
        "your vault: keep it in your password manager, then type the check code from its last line in Jess.",
    )
    rotate = commands.add_parser(
        "rotate-key",
        help="give the vault a new key, then print the new recovery kit",
        description="Encrypt every value of the vault again with a new master key, then print the new recovery kit. "
        "Jess can't use its connections and keys for a few seconds. If it fails, the old key still opens everything.",
    )
    new = commands.add_parser(
        "new-vault",
        help="start again without a vault that can't be opened",
        description="Start a new, empty vault when Jess can't open the one it has, then bring each key back in Jess, "
        "under Settings, Connections. The old vault is kept beside the new one. It refuses while the vault opens. If "
        "you still have the recovery kit of the old vault, put its key back instead.",
    )
    for command in (kit, rotate, new):
        command.add_argument(
            "--root", type=Path, default=Path(DEFAULT_ROOT), help="Jess's folder (default: %(default)s)"
        )


def _add_going_back(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    going_back = commands.add_parser(
        "go-back",
        help="carry out the going back, or its undoing, that you confirmed in Jess's settings",
        description="Take Jess back to the time you picked and confirmed with your passkey in its settings, under "
        "Backups, or undo it. systemd runs this once you confirm. By hand, it finishes one that was interrupted.",
    )
    going_back.add_argument(
        "--root", type=Path, default=Path(DEFAULT_ROOT), help="Jess's folder (default: %(default)s)"
    )


def _add_layout(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    # Releases before this one call it to update to this one: its name, --root and exit codes stay as they are
    layout = commands.add_parser(
        "layout",
        help="create the folders and secrets this release needs; `jess update` runs it",
        description="Create the folders and secrets this release needs, and fix the owners and modes of those that "
        "differ. It prints each change. An existing secret keeps its value. Safe to run again.",
    )
    layout.add_argument("--root", type=Path, default=Path(DEFAULT_ROOT), help="Jess's folder (default: %(default)s)")


def _add_update(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    root = {"type": Path, "default": Path(DEFAULT_ROOT), "help": "Jess's folder (default: %(default)s)"}
    update = commands.add_parser(
        "update",
        help="install the newest release now, held until healthy, rolled back otherwise",
        description="Finish or roll back an interrupted update, repair the folders' owners and modes, run the "
        "security self-check, then install the newest signed release if there is one. Jess is paused and "
        "snapshotted first; a release that isn't healthy is rolled back with the snapshot, and never tried again.",
    )
    update.add_argument("--root", **root)
    how = update.add_mutually_exclusive_group()
    how.add_argument(
        "--rollback", action="store_true", help="after a failed rollback, once its cause is fixed: try it again"
    )
    how.add_argument(
        "--check",
        action="store_true",
        help="look for a newer release now and, if Jess asks first, offer it on its card; install nothing",
    )
    how.add_argument(
        "--scheduled",
        action="store_true",
        help="as the updater's timer runs it: install only as Jess's update mode allows (automatic, or after a yes)",
    )
    status = commands.add_parser("status", help="the release that runs, the last update and the pause")
    status.add_argument("--root", **root)


def _add_install(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    install = commands.add_parser(
        "install",
        help="review this server, offer to fix its gaps, then install and start Jess",
        description="Review this server, offer to fix each gap (nothing changes without your yes), then install and "
        "start Jess, served over HTTPS on your tailnet only. Safe to run again: it fixes what differs.",
    )
    install.add_argument("--dry-run", action="store_true", help="list what would change, and change nothing")
    restore = commands.add_parser(
        "restore",
        help="bring Jess back on a new server, from your bucket, with your recovery kit",
        description="Review this server and install Jess as `jess install` does, then bring back the last backups in "
        "your bucket: the database, the vault and your files. It asks for your recovery kit, and refuses where Jess "
        "is already. Turn the old server off first. With --test, on the server where Jess runs: restore the last backup "
        "in containers of its own, check it, throw it away and tell Jess. systemd runs that every month.",
    )
    restore.add_argument(
        "--test", action="store_true", help="only test that the last backup in your bucket restores; Jess runs on"
    )
    # Never the kit itself: an argument is visible to every user of the server
    restore.add_argument("--kit", type=Path, help="the file with the recovery kit, instead of pasting it")
    for command in (install, restore):
        _add_server(command)


def _add_server(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--release", help="the version to install, such as 0.2.0 (default: the release uvx installed this command from)"
    )
    command.add_argument("--root", type=Path, default=Path(DEFAULT_ROOT), help="Jess's folder (default: %(default)s)")
    command.add_argument(
        "--image",
        default=IMAGE,
        help="the image's repository (default: %(default)s); a mirror's images must still be signed by the release workflow",
    )
    command.add_argument(
        "--yes", action="store_true", help="answer yes to every question, except closing SSH to the internet"
    )
    command.add_argument("--decline-fixes", action="store_true", help="answer no to every fix the review offers")
    # Never the key itself: an argument is visible to every user of the server
    command.add_argument(
        "--auth-key-file", type=Path, help="sign in to Tailscale with the auth key in this file, instead of asking"
    )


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
