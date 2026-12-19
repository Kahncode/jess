"""What the installer changes, as data: listed by `--dry-run`, applied one by one otherwise."""

import hashlib
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from jess_host.install.machine import InstallError, Machine, Owner

# Where the installer writes what it does, one line at a time
Say = Callable[[str], None]


@dataclass(frozen=True)
class Run:
    """Run a command. Never with a secret among its arguments: secrets go through files."""

    summary: str
    argv: tuple[str, ...]
    env: tuple[tuple[str, str], ...] = ()
    cwd: Path | None = None
    interactive: bool = False  # on the terminal, for a command that prints a link or asks something


@dataclass(frozen=True)
class Folder:
    """Create a folder if it's missing, then give it this owner, group and mode."""

    summary: str
    path: Path
    user: Owner
    group: Owner
    mode: int


@dataclass(frozen=True)
class File:
    """Write a file, replacing its content. Never used for a secret."""

    summary: str
    path: Path
    content: bytes
    user: Owner = 0
    group: Owner = 0
    mode: int = 0o644


@dataclass(frozen=True)
class Secret:
    """Create a secret file with a new random value if it's missing, then set its owner and mode. Never replaced."""

    summary: str
    path: Path
    user: Owner
    group: Owner
    mode: int


@dataclass(frozen=True)
class Download:
    """Download a file over HTTPS, checking its SHA-256 when one is known, and write it."""

    summary: str
    url: str
    path: Path
    sha256: str | None = None
    mode: int = 0o644


@dataclass(frozen=True)
class Link:
    summary: str
    path: Path
    target: Path


@dataclass(frozen=True)
class Remove:
    summary: str
    path: Path


Action = Run | Folder | File | Secret | Download | Link | Remove

# URL-safe, so a password goes into a database URL as it is; 43 characters, above the 16 PostgreSQL's first start wants
_SECRET_BYTES = 32


def new_secret() -> str:
    return secrets.token_urlsafe(_SECRET_BYTES)


def apply(action: Action, machine: Machine) -> None:
    """Carry out one action. A command that fails stops the installation, saying which."""
    match action:
        case Run():
            result = machine.run(action.argv, env=dict(action.env), cwd=action.cwd, interactive=action.interactive)
            if result.code != 0:
                detail = (result.stderr or result.stdout).strip().splitlines()[-1:] or ["no message"]
                msg = f"{action.summary}: `{' '.join(action.argv[:3])}` failed ({detail[0]})"
                raise InstallError(msg)
        case Folder():
            machine.ensure_folder(action.path, user=action.user, group=action.group, mode=action.mode)
        case File():
            machine.write_file(action.path, action.content, user=action.user, group=action.group, mode=action.mode)
        case Secret():
            machine.create_secret(action.path, new_secret(), user=action.user, group=action.group, mode=action.mode)
        case Download():
            content = machine.download(action.url)
            if action.sha256 is not None and hashlib.sha256(content).hexdigest() != action.sha256:
                msg = f"{action.url} doesn't have the expected SHA-256: not installed"
                raise InstallError(msg)
            machine.write_file(action.path, content, user=0, group=0, mode=action.mode)
        case Link():
            machine.symlink(action.target, action.path)
        case Remove():
            machine.remove(action.path)


def apply_all(actions: Sequence[Action], machine: Machine, say: Say) -> None:
    for action in actions:
        if isinstance(action, Run) and action.interactive:
            say(f"  {action.summary}:")
        apply(action, machine)
        say(f"  done: {action.summary}")


def describe(actions: Sequence[Action]) -> list[str]:
    """The lines `--dry-run` prints: each change, and the command for those that are one."""
    lines: list[str] = []
    for action in actions:
        lines.append(f"  - {action.summary}")
        if isinstance(action, Run):
            lines.append(f"      $ {' '.join(action.argv)}")
    return lines
