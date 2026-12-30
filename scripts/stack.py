"""
Run Jess's production Compose stack (deploy/compose.yaml) on this machine, as a server would. Linux or macOS, Docker.

    uv run scripts/stack.py up        # prepare the folder, build the images, start the stack and wait until healthy
    uv run scripts/stack.py down      # stop it; the folder, its database included, stays
    uv run scripts/stack.py prepare   # only prepare the folder

The folder (`--root`, default .tmp/jess) stands in for /srv/jess (tech §1.13), set up as the installer will: the
shared folders with the setgid bit, index/, vault/ and the master key's folder config/vault-key/ for you alone, random
passwords in config/secrets/, and config/.env with your own UID and GID, so the files Jess writes are yours. An
existing password is kept, so the database keeps working; .env is rewritten, but for its COMPOSE_PROFILES.

Jess's address (`--address`) is http://localhost:8080 by default: passkeys made there work only from that address, and
`jess doctor --security` fails on it, as it isn't HTTPS. CI passes an HTTPS one.
"""

import argparse
import os
import secrets
import shlex
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
COMPOSE_FILE = REPO / "deploy" / "compose.yaml"
DEFAULT_ROOT = REPO / ".tmp" / "jess"
DEFAULT_IMAGE = "jess:local"
# Those deploy/compose.yaml names, until a release puts its own there
BRAIN_IMAGE = "jess-brain:local"
SANDBOX_IMAGE = "jess-sandbox:local"
DEFAULT_ADDRESS = "http://localhost:8080"

# Shared folders: setgid, so new files get the group; owner and group read and write; nothing for others (tech §1.14)
SHARED_FOLDERS = ("data", "backups", "backups/data", "backups/sources", "captures", "sources", "imports", "workspaces")
SHARED_MODE = 0o2770
# db/ belongs to the postgres image's user, which only needs to pass through it to its own data folder
DB_MODE = 0o711
# Written by the same user. You can't give it the folder, as the installer does: backups/ closes it to everyone else
DB_BACKUPS_MODE = 0o2777
CONFIG_MODE = 0o750
SECRETS_MODE = 0o700
# The vault and its master key's folder: only `secrets` opens them, as your UID (tech §1.14, §6.1). Its one-shot
# `secrets-key` writes the key there on the first start
VAULT_FOLDERS = ("vault", "config/vault-key", "backups/vault")
# The keys of the sandbox's way out, which its one-shot `egress-keys` makes (tech §1.4)
EGRESS_FOLDERS = ("config/egress-keys", "config/run-tokens")
# The certificate of the sandbox's way out, which the sandbox reads as a user of its own
SANDBOX_CA, SANDBOX_CA_MODE = "config/sandbox-ca", 0o755
VAULT_MODE = 0o700
# The brain's search index, made again when it is missing (tech §6.2)
INDEX, INDEX_MODE = "index", 0o700
# What `home-exit` keeps of its place in a tailnet (tech §5.5)
STATE, HOME_EXIT, HOME_EXIT_MODE = "state", "state/home-exit", 0o700
# The home route's containers start only while .env says COMPOSE_PROFILES=home-route: write it there, it is kept
HOME_ROUTE, PROFILES = "home-route", "COMPOSE_PROFILES="
# The postgres container reads the database passwords as its own user, and only gets the files it mounts: inside
# config/secrets/ (700), the folder closes them to the other users of the host
SECRETS = {
    "db_owner_password": 0o444,
    "db_app_password": 0o444,
    "updater_token": 0o400,
    "secrets_token": 0o400,
    "brain_token": 0o400,
    # The sandbox reads it as a user of its own
    "sandbox_token": 0o444,
    "egress_token": 0o400,
}
# The sandbox's AppArmor profile, where the server has AppArmor, as `jess layout` writes and loads it. AppArmor's own
# service loads that folder at each boot
PROFILE = REPO / "host" / "jess_host" / "install" / "jess-sandbox.apparmor"
PROFILE_TARGET = Path("/etc/apparmor.d/jess-sandbox")
APPARMOR_ON = Path("/sys/module/apparmor/parameters/enabled")
APPARMOR_LOADED = Path("/sys/kernel/security/apparmor/profiles")


def prepare(root: Path, image: str, address: str = DEFAULT_ADDRESS) -> Path:
    """Create what's missing under the root folder, and write config/.env. Returns the .env file."""
    for name, mode in [*((name, SHARED_MODE) for name in SHARED_FOLDERS), ("db", DB_MODE), ("config", CONFIG_MODE)]:
        _folder(root / name, mode)
    _folder(root / "backups" / "db", DB_BACKUPS_MODE)
    _folder(root / "config" / "secrets", SECRETS_MODE)
    _folder(root / INDEX, INDEX_MODE)
    _folder(root / STATE, CONFIG_MODE)
    _folder(root / HOME_EXIT, HOME_EXIT_MODE)
    for name in VAULT_FOLDERS + EGRESS_FOLDERS:
        _folder(root / name, VAULT_MODE)
    _folder(root / SANDBOX_CA, SANDBOX_CA_MODE)
    for name, mode in SECRETS.items():
        path = root / "config" / "secrets" / name
        if not path.exists():
            # URL-safe, so a password goes into a database URL as it is
            path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        path.chmod(mode)
    env_file = root / "config" / ".env"
    before = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    profiles = "".join(f"{line}\n" for line in before if line.startswith(PROFILES))
    env_file.write_text(
        f"JESS_ROOT='{root}'\nJESS_UID={os.getuid()}\nJESS_GID={os.getgid()}\nJESS_IMAGE={image}\n"
        f"JESS_ADDRESS={address}\n{profiles}",
        encoding="utf-8",
    )
    env_file.chmod(0o640)
    load_profile()
    return env_file


def load_profile() -> None:
    """The sandbox doesn't start without its profile where there is AppArmor. Loading it takes root, so it asks sudo."""
    if not APPARMOR_ON.exists() or APPARMOR_ON.read_text(encoding="utf-8").strip() != "Y":
        return
    if PROFILE_TARGET.exists() and PROFILE_TARGET.read_bytes() == PROFILE.read_bytes() and _profile_loaded():
        return
    print(f"Loading the sandbox's AppArmor profile, {PROFILE_TARGET}, with sudo")
    install = ["sudo", "install", "--mode=644", str(PROFILE), str(PROFILE_TARGET)]
    if run(install) or run(["sudo", "apparmor_parser", "--replace", "--write-cache", str(PROFILE_TARGET)]):
        sys.exit("error: the sandbox's AppArmor profile isn't loaded, so the sandbox can't start")


def _profile_loaded() -> bool:
    try:
        return "jess-sandbox (enforce)" in APPARMOR_LOADED.read_text(encoding="utf-8").splitlines()
    except PermissionError:
        return True  # Root alone reads the list. AppArmor's service loaded the file at boot


def _folder(path: Path, mode: int) -> None:
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(mode)


def compose(env_file: Path, *args: str) -> list[str]:
    return ["docker", "compose", "--env-file", str(env_file), "-f", str(COMPOSE_FILE), *args]


def run(command: list[str]) -> int:
    print(f"$ {shlex.join(command)}", flush=True)
    return subprocess.run(command, cwd=REPO, check=False).returncode  # noqa: S603 - our own commands


def build(image: str) -> int:
    """Jess's image, the brain's and the sandbox's. Returns the first failure's exit code."""
    code = 0
    for tag, folder in ((image, "jess"), (BRAIN_IMAGE, "jess_brain"), (SANDBOX_IMAGE, "jess_sandbox")):
        code = code or run(["docker", "build", "-t", tag, "-f", f"{folder}/Dockerfile", "."])
    return code


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        print("error: the stack runs on Linux or macOS, as on a server", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["prepare", "up", "down"])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Jess's folder (default: %(default)s)")
    parser.add_argument("--image", default=DEFAULT_IMAGE, help="the image's tag (default: %(default)s)")
    parser.add_argument("--address", default=DEFAULT_ADDRESS, help="Jess's address (default: %(default)s)")
    parser.add_argument("--no-build", action="store_true", help="use the images as they are, without building them")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.command == "down":
        return run(compose(root / "config" / ".env", "--profile", HOME_ROUTE, "down"))
    env_file = prepare(root, args.image, args.address)
    if args.command == "prepare":
        print(
            f"Prepared {args.root}. Start the stack with:\n  {shlex.join(compose(env_file, 'up', '--detach', '--wait'))}"
        )
        return 0
    if not args.no_build and (code := build(args.image)) != 0:
        return code
    return run(compose(env_file, "up", "--detach", "--wait"))


if __name__ == "__main__":
    sys.exit(main())
