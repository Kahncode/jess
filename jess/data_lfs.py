"""
Git LFS in the data repository (tech §4.9): in `files/`, git holds a text itself, and only a pointer to anything else.

What a pointer names, by its SHA-256, is an object in the repository's own folder, `.git/lfs/objects/`. There is no
server: what is missing there is missing, and git then leaves the pointer in the file's place, so whoever reads a file
checks for one (`pointer_of`).
"""

import hashlib
import os
import re
import subprocess
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath

from shared.backups import kept_objects
from shared.core.logging import get_logger

FOLDER = "files"
# What git holds as it is, so that a bundle has it: by its name, as git's own attributes go
TEXT_SUFFIXES = [
    "md",
    "markdown",
    "txt",
    "text",
    "csv",
    "tsv",
    "json",
    "jsonl",
    "yaml",
    "yml",
    "toml",
    "ini",
    "xml",
    "html",
    "htm",
    "css",
    "js",
    "ts",
    "tsx",
    "py",
    "sql",
    "sh",
    "rst",
    "tex",
    "ics",
    "vcf",
    "log",
]
# Larger than any pointer
POINTER_BYTES = 1024
_POINTER = re.compile(rb"version https?://[^\n]+\n(?:ext-[^\n]+\n)*oid sha256:(?P<sha256>[0-9a-f]{64})\nsize \d+\n")
# `lfs.url` names nothing, so that no address among the files is ever asked for an object
CONFIG = {
    "filter.lfs.process": "git-lfs filter-process",
    "filter.lfs.required": "true",
    "lfs.url": "file:///nowhere",
    "lfs.skipdownloaderrors": "true",
}
_CHUNK = 1024 * 1024


class DataRepoError(RuntimeError):
    """What git refused, in its words. `jess.data_repo` raises it too."""


def attributes() -> str:
    """The lines of git's attributes for `files/`, whatever the case of a name's end."""
    either = ("".join(f"[{each}{each.upper()}]" if each.isalpha() else each for each in end) for end in TEXT_SUFFIXES)
    return "".join([f"{FOLDER}/** filter=lfs\n", *(f"{FOLDER}/**/*.{each} -filter\n" for each in either)])


def is_text(path: str) -> bool:
    """Whether git holds the file itself."""
    return PurePosixPath(path).suffix.removeprefix(".").lower() in TEXT_SUFFIXES


def pointer_of(path: str, content: bytes) -> str | None:
    """The object that git holds in the place of this file. None: this is the file itself."""
    found = None if is_text(path) or len(content) > POINTER_BYTES else _POINTER.fullmatch(content)
    return found["sha256"].decode() if found else None


def object_path(git: Path, sha256: str) -> Path:
    return git / "lfs" / "objects" / sha256[:2] / sha256[2:4] / sha256


def objects(git: Path) -> dict[str, Path]:
    """Every object of the repository, by its SHA-256."""
    found = (git / "lfs" / "objects").glob("??/??/*")
    return {path.name: path for path in sorted(found) if path.is_file()}


def bring_objects(git: Path, folder: Path) -> None:
    """
    The objects of a backup, in the repository. One that is damaged stays out of it.

    Its file then says that it is missing, and all the others are there: a restore never stops for one.
    """
    for sha256, parts in kept_objects(folder).items():
        to = object_path(git, sha256)
        if not to.is_file() and not _join(parts, to):
            get_logger().error("A file in the backup is damaged, so it is left out", sha256=sha256)


def _join(parts: Sequence[Path], to: Path) -> bool:
    to.parent.mkdir(parents=True, exist_ok=True)
    writing, digest = to.with_name(f".{uuid.uuid4().hex}"), hashlib.sha256()
    try:
        with writing.open("wb") as out:
            for part in parts:
                with part.open("rb") as given:
                    while chunk := given.read(_CHUNK):
                        digest.update(chunk)
                        out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if digest.hexdigest() != to.name:
            return False
        writing.replace(to)
        return True
    finally:
        writing.unlink(missing_ok=True)


def objects_in_bundle(bundle: Path, work: Path) -> set[str]:
    """Every object that the history in a bundle names. `work`: an empty folder, for what is made of it."""
    _git(work, "init", "--quiet", "--bare", "--template=", ".")
    _git(work, "fetch", "--quiet", str(bundle.absolute()), "+refs/heads/*:refs/heads/*")
    listed = _git(work, "rev-list", "--objects", "--all", "--", FOLDER).decode("utf-8", errors="surrogateescape")
    paths = dict(line.split(" ", 1) for line in listed.splitlines() if " " in line)
    asked = "".join(f"{blob}\n" for blob, path in paths.items() if not is_text(path)).encode()
    found: set[str] = set()
    small: list[str] = []
    for line in _git(work, "cat-file", "--batch-check", given=asked).decode().splitlines():
        blob, kind, size = line.split(" ")
        if kind == "blob" and int(size) <= POINTER_BYTES:
            small.append(blob)
    for blob in small:
        if (sha256 := pointer_of(paths[blob], _git(work, "cat-file", "blob", blob))) is not None:
            found.add(sha256)
    return found


def _git(folder: Path, *args: str, given: bytes = b"") -> bytes:
    done = subprocess.run(  # noqa: S603 - git, with our own arguments and no shell
        ["git", *args],  # noqa: S607 - the image's
        cwd=folder,
        env=environment({}),
        input=given,
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        msg = f"git {args[0]} failed on a bundle: {done.stderr.decode('utf-8', errors='replace').strip()}"
        raise DataRepoError(msg)
    return done.stdout


def environment(more: Mapping[str, str]) -> dict[str, str]:
    """What git runs with: nothing of the machine's own settings."""
    return (
        {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
        | {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        | dict(more)
    )
