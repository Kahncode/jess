"""The real `Machine`: subprocesses, the file system and the user database. Run as root."""

import contextlib
import grp
import os
import platform
import pwd
import shutil
import subprocess
import tempfile
import urllib.request
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

from jess_host.doctor.facts import Listener, PathInfo
from jess_host.doctor.system import SystemHost
from jess_host.install.machine import Completed, InstallError, Owner

# apt, Docker's pull and the stack's start can be slow; nothing the installer runs should take longer
_COMMAND_TIMEOUT_SECONDS = 1800
_DOWNLOAD_TIMEOUT_SECONDS = 120


class SystemMachine:
    def run(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        cwd: Path | None = None,
        interactive: bool = False,
    ) -> Completed:
        environment = {**os.environ, **(env or {})}
        try:
            completed = subprocess.run(  # noqa: S603 - argument lists the installer builds, no shell
                list(argv),
                env=environment,
                cwd=cwd,
                capture_output=not interactive,
                text=True,
                timeout=_COMMAND_TIMEOUT_SECONDS,
                check=False,
            )
        except FileNotFoundError:
            return Completed(127, "", f"{argv[0]}: not found")
        except subprocess.TimeoutExpired:
            return Completed(124, "", f"{argv[0]} didn't finish within {_COMMAND_TIMEOUT_SECONDS} seconds")
        return Completed(completed.returncode, completed.stdout or "", completed.stderr or "")

    def which(self, name: str) -> str | None:
        return shutil.which(name)

    def read_text(self, path: Path) -> str | None:
        try:
            return path.read_text(encoding="utf-8")
        except OSError, UnicodeDecodeError:
            return None

    def path_info(self, path: Path) -> PathInfo | None:
        try:
            info = path.stat()
        except OSError:
            return None
        return PathInfo(uid=info.st_uid, gid=info.st_gid, mode=info.st_mode, is_dir=path.is_dir())

    def readlink(self, path: Path) -> Path | None:
        return path.readlink() if path.is_symlink() else None

    def list_files(self, folder: Path) -> list[Path]:
        return sorted(path.relative_to(folder) for path in folder.rglob("*") if path.is_file())

    def ensure_folder(self, path: Path, *, user: Owner, group: Owner, mode: int) -> None:
        path.mkdir(parents=True, exist_ok=True)
        os.chown(path, *self._ids(user, group))
        path.chmod(mode)

    def write_file(self, path: Path, content: bytes, *, user: Owner, group: Owner, mode: int) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(descriptor, "wb") as file:
                os.fchown(file.fileno(), *self._ids(user, group))
                os.fchmod(file.fileno(), mode)
                file.write(content)
            Path(name).replace(path)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise

    def create_secret(self, path: Path, value: str, *, user: Owner, group: Owner, mode: int) -> None:
        if not os.path.lexists(path):
            # Written whole under another name first: an interruption never leaves an empty secret, which would be kept
            temporary = path.with_name(f".{path.name}.new")
            temporary.unlink(missing_ok=True)
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(value)
                file.flush()
                os.fsync(file.fileno())
            # A link, not a rename: it fails on an existing secret, even one that appeared since the check
            with contextlib.suppress(FileExistsError):
                os.link(temporary, path)
            temporary.unlink()
        os.chown(path, *self._ids(user, group), follow_symlinks=False)
        path.chmod(mode)

    def symlink(self, target: Path, path: Path) -> None:
        temporary = path.with_name(f".{path.name}.new")
        temporary.unlink(missing_ok=True)
        temporary.symlink_to(target)
        temporary.replace(path)

    def remove(self, path: Path) -> None:
        path.unlink(missing_ok=True)

    def download(self, url: str) -> bytes:
        if not url.startswith("https://"):
            msg = f"Refusing to download over anything but HTTPS: {url}"
            raise InstallError(msg)
        try:
            with urllib.request.urlopen(url, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as response:  # noqa: S310 - HTTPS only
                return response.read()
        except OSError as error:
            msg = f"Can't download {url}: {error}"
            raise InstallError(msg) from error

    @contextlib.contextmanager
    def private_folder(self) -> Iterator[Path]:
        with tempfile.TemporaryDirectory(prefix="jess-install-") as folder:
            yield Path(folder)  # mkdtemp creates it with mode 700

    def user_ids(self, name: str) -> tuple[int, int] | None:
        try:
            entry = pwd.getpwnam(name)
        except KeyError:
            return None
        return entry.pw_uid, entry.pw_gid

    def group_id(self, name: str) -> int | None:
        try:
            return grp.getgrnam(name).gr_gid
        except KeyError:
            return None

    def group_members(self, name: str) -> list[str]:
        try:
            return list(grp.getgrnam(name).gr_mem)
        except KeyError:
            return []

    def disk_usage(self, path: Path) -> tuple[int, int]:
        existing = next(parent for parent in (path, *path.parents) if parent.exists())
        usage = shutil.disk_usage(existing)
        return usage.total, usage.free

    def listeners(self) -> list[Listener]:
        return SystemHost().listeners()

    def architecture(self) -> str:
        return platform.machine()

    def kernel(self) -> str:
        return platform.system()

    def effective_uid(self) -> int:
        return os.geteuid()

    def environ(self, name: str) -> str | None:
        return os.environ.get(name)

    def _ids(self, user: Owner, group: Owner) -> tuple[int, int]:
        uid = user if isinstance(user, int) else pwd.getpwnam(user).pw_uid
        gid = group if isinstance(group, int) else grp.getgrnam(group).gr_gid
        return uid, gid
