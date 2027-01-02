"""
The `jess` host user and group, and the instance's folder, its owners and modes (tech §1.13, §1.14).

Each function returns only the changes that make the server match: a second run returns nothing. A secret is created
once and never replaced, and no function here touches what is inside db/, data/ or the other data folders.
"""

import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from jess_host.doctor.facts import parse_env_file
from jess_host.install import apparmor
from jess_host.install.actions import Action, File, Folder, Run, Secret
from jess_host.install.machine import Machine, Owner

USER = GROUP = "jess"
ROOT = "root"
# The official PostgreSQL image's user and group: db/ is theirs (tech §1.14)
POSTGRES_ID = 999
# Never copied into a snapshot (tech §1.10)
VAULT_KEY_FOLDER = "config/vault-key"
# The sandbox's way out (tech §1.4): the proxy's certificate authority, the key `secrets` signs the runs' tokens with, and
# the authority's certificate for the sandbox. Each is mounted by one container, and by the one-shot that makes them
EGRESS_KEYS, RUN_TOKENS, SANDBOX_CA = "config/egress-keys", "config/run-tokens", "config/sandbox-ca"
# The local backups, by who writes them (tech §2.8): PostgreSQL's user, `secrets`, and Jess's worker for the last two
DATABASE_BACKUPS, VAULT_BACKUPS, DATA_BACKUPS = "backups/db", "backups/vault", "backups/data"
# A copy of each file of sources/, which the worker puts back there when one is missing (tech §2.9)
SOURCE_BACKUPS = "backups/sources"
# The large files that the data folder's nightly bundles only point at, in a folder the worker makes (tech §2.8)
OBJECT_BACKUPS = f"{DATA_BACKUPS}/lfs"


# The brain's search index, made again from data/ when it is missing: in no backup and no snapshot (tech §6.2)
INDEX = "index"
# What `home-exit` keeps of its place in your tailnet (tech §5.5): it is that place, so it is in no backup and no snapshot
STATE, HOME_EXIT = "state", "state/home-exit"


@dataclass(frozen=True)
class Spec:
    """What a path should be. `create_only`: created when missing, left as it is otherwise."""

    relative: str
    user: Owner
    group: Owner
    mode: int
    create_only: bool = False


# The instance's folder: the jess user's, entered by its group. Shared folders are setgid and closed to others; db/
# is PostgreSQL's, and only created here, never changed. vault/ and config/vault-key/, where `secrets` writes the
# vault's master key on its first start, are the jess user's alone: only `secrets` mounts them (tech §6.1). In
# backups/, the database's are written by PostgreSQL's user and read by the group: the off-site copy, and you.
# config/secrets/ and updates/ (the updater's state, staged releases and snapshots, which hold the database and the
# secrets) are root's alone
FOLDERS = (
    Spec(".", USER, GROUP, 0o750),
    Spec("data", USER, GROUP, 0o2770),
    Spec("backups", USER, GROUP, 0o2770),
    Spec(DATABASE_BACKUPS, POSTGRES_ID, GROUP, 0o2750),
    Spec(VAULT_BACKUPS, USER, GROUP, 0o700),
    Spec(DATA_BACKUPS, USER, GROUP, 0o2770),
    Spec(SOURCE_BACKUPS, USER, GROUP, 0o2770),
    Spec("captures", USER, GROUP, 0o2770),
    Spec("sources", USER, GROUP, 0o2770),
    # In no backup and no snapshot: its dumps are deleted 30 days after the last answer (tech §4.8)
    Spec("imports", USER, GROUP, 0o2770),
    Spec("workspaces", USER, GROUP, 0o2770),
    Spec("vault", USER, GROUP, 0o700),
    Spec(INDEX, USER, GROUP, 0o700),
    Spec(STATE, USER, GROUP, 0o750),
    Spec(HOME_EXIT, USER, GROUP, 0o700),
    Spec("db", POSTGRES_ID, POSTGRES_ID, 0o700, create_only=True),
    Spec("config", ROOT, GROUP, 0o750),
    Spec(VAULT_KEY_FOLDER, USER, GROUP, 0o700),
    Spec(EGRESS_KEYS, USER, GROUP, 0o700),
    Spec(RUN_TOKENS, USER, GROUP, 0o700),
    # A certificate, which the sandbox reads as a user of its own
    Spec(SANDBOX_CA, USER, GROUP, 0o755),
    Spec("config/secrets", ROOT, ROOT, 0o700),
    Spec("updates", ROOT, ROOT, 0o700),
)
# Compose mounts each secret file into the containers that need it, with the file's own owner and mode. PostgreSQL
# reads both passwords as its own user, the migrations and the API as jess: the folder above closes them to everyone
# else on the server. The updater token is read by the API alone; the service credential by the API, the worker and
# `secrets`; the brain token by the API, the worker and `brain`; the sandbox's by the API, the worker and `sandbox`, which
# has a user of its own; the proxy's credential by `secrets` and `egress`
SECRETS = (
    Spec("config/secrets/db_owner_password", ROOT, ROOT, 0o444),
    Spec("config/secrets/db_app_password", ROOT, ROOT, 0o444),
    Spec("config/secrets/updater_token", USER, GROUP, 0o400),
    Spec("config/secrets/secrets_token", USER, GROUP, 0o400),
    Spec("config/secrets/brain_token", USER, GROUP, 0o400),
    Spec("config/secrets/sandbox_token", ROOT, ROOT, 0o444),
    Spec("config/secrets/egress_token", USER, GROUP, 0o400),
)
ENV_FILE = "config/.env"
ENV_MODE = 0o640


def changes(machine: Machine, root: Path) -> list[Action]:
    """
    All that Jess needs before the stack starts: the account, the folders, the secrets and the sandbox's profile.

    The installer and the updater both apply this list, so what a release adds here reaches new and existing servers.
    """
    known = ids(machine)
    return [
        *account(machine),
        *folders(machine, root, known),
        *secrets(machine, root, known),
        *apparmor.actions(machine),
    ]


def account(machine: Machine) -> list[Action]:
    """The `jess` system group and user, with no login and no home of their own."""
    actions: list[Action] = []
    if machine.group_id(GROUP) is None:
        actions.append(Run(f"Create the {GROUP} group", ("groupadd", "--system", GROUP)))
    if machine.user_ids(USER) is None:
        actions.append(
            Run(
                f"Create the {USER} user",
                (
                    "useradd",
                    "--system",
                    "--gid",
                    GROUP,
                    "--no-create-home",
                    "--home-dir",
                    "/nonexistent",
                    "--shell",
                    "/usr/sbin/nologin",
                    USER,
                ),
            )
        )
    return actions


def folders(machine: Machine, root: Path, ids: Ids) -> list[Action]:
    actions: list[Action] = []
    for spec in FOLDERS:
        path = root / spec.relative
        info = machine.path_info(path)
        if info is not None and (spec.create_only or _matches(info.uid, info.gid, info.mode, spec, ids)):
            continue
        verb = "Create" if info is None else "Fix the owner and mode of"
        actions.append(Folder(f"{verb} {path}", path, spec.user, spec.group, spec.mode))
    return actions


def secrets(machine: Machine, root: Path, ids: Ids) -> list[Action]:
    actions: list[Action] = []
    for spec in SECRETS:
        path = root / spec.relative
        info = machine.path_info(path)
        if info is None:
            actions.append(Secret(f"Generate {path}", path, spec.user, spec.group, spec.mode))
        elif not _matches(info.uid, info.gid, info.mode, spec, ids):
            # The same action: it never replaces the value, only sets the owner and mode
            actions.append(
                Secret(f"Fix the owner and mode of {path}, keeping its value", path, spec.user, spec.group, spec.mode)
            )
    return actions


def env_file(machine: Machine, root: Path, values: Mapping[str, str]) -> list[Action]:
    """config/.env with these values; other lines (JESS_APP_PORT…) stay as they are."""
    path = root / ENV_FILE
    current = machine.read_text(path)
    content = render_env(current or "", values)
    info = machine.path_info(path)
    if content == current and info is not None and stat.S_IMODE(info.mode) == ENV_MODE:
        return []
    return [File(f"Write {path}", path, content.encode(), ROOT, GROUP, ENV_MODE)]


def render_env(current: str, values: Mapping[str, str]) -> str:
    """Replace or add `KEY=value` lines, keeping every other line in its place."""
    lines: list[str] = []
    written: set[str] = set()
    for line in current.splitlines():
        key = line.split("=", 1)[0].strip().removeprefix("export ").strip()
        if "=" in line and key in values:
            if key not in written:
                lines.append(f"{key}={values[key]}")
                written.add(key)
            continue
        lines.append(line)
    if not current:
        lines.append("# Written by `jess install`; it keeps the lines it doesn't own")
    lines.extend(f"{key}={value}" for key, value in values.items() if key not in written)
    return "\n".join(lines) + "\n"


def env_values(machine: Machine, root: Path) -> dict[str, str]:
    return parse_env_file(machine.read_text(root / ENV_FILE) or "")


@dataclass(frozen=True)
class Ids:
    """The numeric IDs of the owners the specs name, for those that exist yet."""

    users: Mapping[str, int]
    groups: Mapping[str, int]

    def uid(self, owner: Owner) -> int | None:
        return owner if isinstance(owner, int) else self.users.get(owner)

    def gid(self, owner: Owner) -> int | None:
        return owner if isinstance(owner, int) else self.groups.get(owner)


def ids(machine: Machine) -> Ids:
    user, group = machine.user_ids(USER), machine.group_id(GROUP)
    return Ids(
        {ROOT: 0, **({USER: user[0]} if user else {})},
        {ROOT: 0, **({GROUP: group} if group is not None else {})},
    )


def _matches(uid: int, gid: int, mode: int, spec: Spec, ids: Ids) -> bool:
    return (uid, gid, stat.S_IMODE(mode)) == (ids.uid(spec.user), ids.gid(spec.group), spec.mode)
