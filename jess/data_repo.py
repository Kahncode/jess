"""
The data repository (tech §1.13): `data/` is one git repository, and this module and the one built on it alone commit to it.

- `create`: the repository and the areas' folders, at the API's first start.
- `commit`: what changed in one area, tagged with it (`theme: keep the theme`), so each history can be filtered.
- `committed`, `content`, `contents` and `history`: what the commits hold, for the brain's pages (`jess.commands.brain`).
- `go_back`: every file as it was at a time, as a new commit: no history is ever lost, and going back can be undone.
- `write_bundle`: the whole history in one file, for backups (tech §2.8), but for the objects of git LFS (`objects`,
  `jess.data_lfs`), which are copied beside it; `restore` brings both back on a new server.
- The files of projects are saved and read by `jess.data_files`, which builds on this one.

Commits on the whole repository are tagged `data:`. Every function here is blocking, and holds a lock that the API and
the worker share, so git never runs twice at once in it.
"""

import hashlib
import os
import re
import subprocess
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import IO

from jess import data_lfs
from jess.data_lfs import DataRepoError
from jess.data_lock import locked


class Area(StrEnum):
    """What a commit is about: its tag. Scripts live in the skills' folder (tech §4.6)."""

    BRAIN = "brain"
    SKILL = "skill"
    SCRIPT = "script"
    FILES = "files"
    THEME = "theme"
    # How you write (`jess.commands.writing`)
    WRITING = "writing"

    @property
    def folder(self) -> str:
        return "skills" if self in {Area.SKILL, Area.SCRIPT} else self.value


_WHOLE = "data"
_BRANCH = "main"
_COMMIT = re.compile(r"[0-9a-f]{40}")
# Nothing runs from the repository or outlives the lock: no hook, no monitor, no clean-up in the background
_CONFIG = {
    "core.hooksPath": os.devnull,
    "core.fsmonitor": "false",
    "gc.autoDetach": "false",
    "maintenance.autoDetach": "false",
} | data_lfs.CONFIG
# Files are stored and restored byte for byte, whatever a .gitattributes among them says: this file wins over it
_ATTRIBUTES = "* -text -ident -filter !working-tree-encoding\n" + data_lfs.attributes()
# What a git killed half-way leaves, which would refuse every later commit
_STALE_LOCKS = ("index.lock", "HEAD.lock", f"refs/heads/{_BRANCH}.lock")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Commit:
    id: str
    at: datetime
    # With its tag: "brain: outside edit"
    summary: str


def blob_id(content: bytes) -> str:
    """The id git gives a file holding this: the same content has the same one."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content, usedforsecurity=False).hexdigest()


@dataclass(frozen=True)
class DataRepo:
    root: Path
    clock: Callable[[], datetime] = _utc_now

    def create(self) -> None:
        """Create what is missing: the repository, with an empty first commit, and the areas' folders."""
        with self._open():
            pass

    def commit(self, area: Area, summary: str, *, within: Sequence[str] = ()) -> bool:
        """
        Commit what changed in the area's folder, or only in those paths of it. False when nothing did.

        Other areas' uncommitted changes stay out of it.
        """
        with self._open():
            self._git("add", "--all", "--force", "--", *(f"{area.folder}/{path}" for path in within or (".",)))
            return self._commit(area, summary)

    def committed(self, area: Area) -> dict[str, str]:
        """The files of the area's folder as the last commit has them: each path in it, with its `blob_id`."""
        with self._open():
            listed = self._run("ls-tree", "-r", "-z", "HEAD", "--", area.folder)
        found: dict[str, str] = {}
        for line in filter(None, os.fsdecode(listed).split("\0")):
            about, path = line.split("\t", 1)
            _, kind, blob = about.split(" ")
            if kind == "blob":
                found[path.removeprefix(f"{area.folder}/")] = blob
        return found

    def content(self, blob: str) -> bytes:
        """What a file held in some commit, by its `blob_id`."""
        if not _COMMIT.fullmatch(blob):
            msg = f"Not a file's id: {blob!r}"
            raise DataRepoError(msg)
        with self._open():
            return self._run("cat-file", "blob", blob)

    def contents(self, blobs: Sequence[str]) -> dict[str, bytes]:
        """What each file held, by its `blob_id`, without those that no commit here ever had."""
        if any(not _COMMIT.fullmatch(blob) for blob in blobs):
            msg = "Not a file's id"
            raise DataRepoError(msg)
        if not blobs:
            return {}
        with self._open():
            answer = self._run("cat-file", "--batch", given="".join(f"{blob}\n" for blob in blobs).encode())
        found: dict[str, bytes] = {}
        at = 0
        while at < len(answer):
            end = answer.index(b"\n", at)
            # "<id> blob <size>", then the content and a line break; or "<id> missing"
            blob, *about = answer[at:end].decode().split(" ")
            at = end + 1
            if len(about) > 1:
                size = int(about[1])
                found[blob] = answer[at : at + size]
                at += size + 1
        return found

    def history(self, area: Area, path: str, limit: int) -> list[Commit]:
        """The commits that changed one file of the area, newest first."""
        with self._open():
            form = "--format=%H%x09%ct%x09%s"
            listed = self._git("log", f"--max-count={limit}", form, "HEAD", "--", f"{area.folder}/{path}")
        rows = (line.split("\t", 2) for line in listed.split("\n") if line)
        return [Commit(id, datetime.fromtimestamp(int(at), UTC), summary) for id, at, summary in rows]  # noqa: A001

    def content_at(self, commit: str, area: Area, path: str) -> bytes | None:
        """What one file of the area held in a commit. None: it wasn't there."""
        if not _COMMIT.fullmatch(commit):
            msg = f"Not a commit: {commit!r}"
            raise DataRepoError(msg)
        with self._open():
            if not self._run("ls-tree", commit, "--", f"{area.folder}/{path}"):
                return None
            return self._run("cat-file", "blob", f"{commit}:{area.folder}/{path}")

    def save(self) -> str:
        """Commit what no commit holds yet, such as a theme's draft. The commit that holds everything as it is now."""
        with self._open():
            return self._save()

    def go_back(self, at: datetime) -> None:
        """Make every file as it was at the last commit made by `at`, and remove those that came later."""
        with self._open():
            then = self._git("rev-list", "--max-count=1", f"--min-age={int(at.timestamp())}", "HEAD")
            if not then:
                msg = f"The data repository has nothing as old as {at.isoformat()}"
                raise DataRepoError(msg)
            self._go_to(then, f"go back to {at.astimezone(UTC).isoformat(timespec='seconds')}")

    def return_to(self, commit: str) -> None:
        """Make every file as this commit has it: how going back is undone."""
        if not _COMMIT.fullmatch(commit):
            msg = f"Not a commit: {commit!r}"
            raise DataRepoError(msg)
        with self._open():
            self._go_to(commit, "undo going back")

    def restore(self, bundle: Path, objects: Path | None = None) -> None:
        """
        The whole history from a bundle, on a new server: never over a history there is.

        `objects`: the folder of the backup's LFS objects, which are there before the files that need them.
        """
        with self._open():
            if self._git("rev-list", "--count", "HEAD") != "1" or self._git("ls-files"):
                msg = "The data repository has a history already"
                raise DataRepoError(msg)
            if objects is not None:
                data_lfs.bring_objects(self.root / ".git", objects)
            self._git("fetch", "--quiet", str(bundle.absolute()), f"+refs/heads/{_BRANCH}:refs/restored/{_BRANCH}")
            self._git("reset", "--hard", "--quiet", f"refs/restored/{_BRANCH}")
            self._git("update-ref", "-d", f"refs/restored/{_BRANCH}")
            self._make_folders()

    def _save(self) -> str:
        self._git("add", "--all", "--force", "--", ".")
        self._commit(_WHOLE, "save what was not committed, before going back")
        return self._git("rev-parse", "HEAD")

    def _go_to(self, commit: str, summary: str) -> None:
        """Every file as the commit has it, as a new commit. What no commit holds yet is committed first, never lost."""
        self._save()
        self._git("read-tree", "--reset", "-u", commit)
        self._commit(_WHOLE, summary)
        # git removes a folder with its last file
        self._make_folders()

    def objects(self) -> dict[str, Path]:
        """Each object of git LFS, by its SHA-256. None ever changes or goes."""
        return data_lfs.objects(self.root / ".git")

    def write_bundle(self, path: Path) -> None:
        """Write the whole history to one file, all of it or nothing. It holds what is committed only."""
        with self._open():
            # git's own lock beside the file, which one killed half-way leaves: it would refuse every later bundle
            Path(f"{path.absolute()}.lock").unlink(missing_ok=True)
            self._git("bundle", "create", "--quiet", str(path.absolute()), "--all")

    @contextmanager
    def _open(self) -> Iterator[None]:
        """The repository, created if missing, locked, with nothing staged."""
        git = self.root / ".git"
        (git / "info").mkdir(parents=True, exist_ok=True)
        with locked(git / "jess.lock"):
            for name in _STALE_LOCKS:
                (git / name).unlink(missing_ok=True)
            attributes = git / "info" / "attributes"
            # Only when it isn't this: on a full disk, writing it again would empty it
            if not attributes.is_file() or attributes.read_text(encoding="utf-8") != _ATTRIBUTES:
                attributes.write_text(_ATTRIBUTES, encoding="utf-8")
            if not (git / "HEAD").is_file() or not self._git("for-each-ref", f"refs/heads/{_BRANCH}"):
                self._git("init", "--quiet", "--template=", f"--initial-branch={_BRANCH}")
                self._git("commit", "--quiet", "--allow-empty", f"--message={_WHOLE}: start the history")
            self._make_folders()
            self._git("reset", "--quiet")
            yield

    def _make_folders(self) -> None:
        for area in Area:
            (self.root / area.folder).mkdir(exist_ok=True)

    def _commit(self, tag: str, summary: str, *options: str) -> bool:
        """Commit what is staged, unless it is what the last commit holds."""
        if self._git("write-tree") == self._git("rev-parse", "HEAD^{tree}"):
            return False
        self._git("commit", "--quiet", f"--message={tag}: {summary}", *options)
        return True

    def _git(self, *args: str) -> str:
        return self._run(*args).decode("utf-8", errors="replace").strip()

    def _run(self, *args: str, given: bytes = b"", into: IO[bytes] | int = subprocess.PIPE) -> bytes:
        # The repository is always named: git never looks for one in a parent folder, nor in the environment
        command = ["git", "--git-dir=.git", "--work-tree=.", "--literal-pathspecs"]
        for key, value in _CONFIG.items():
            command += ["-c", f"{key}={value}"]
        now = f"@{int(self.clock().timestamp())} +0000"
        named = {
            "GIT_AUTHOR_NAME": "Jess",
            "GIT_AUTHOR_EMAIL": "jess@localhost",
            "GIT_AUTHOR_DATE": now,
            "GIT_COMMITTER_NAME": "Jess",
            "GIT_COMMITTER_EMAIL": "jess@localhost",
            "GIT_COMMITTER_DATE": now,
        }
        done = subprocess.run(  # noqa: S603 - git, with our own arguments and no shell
            [*command, *args],
            cwd=self.root,
            env=data_lfs.environment(named),
            input=given,
            stdout=into,
            stderr=subprocess.PIPE,
            check=False,
        )
        if done.returncode != 0:
            msg = (
                f"git {args[0]} failed in the data repository: {done.stderr.decode('utf-8', errors='replace').strip()}"
            )
            raise DataRepoError(msg)
        return done.stdout or b""
