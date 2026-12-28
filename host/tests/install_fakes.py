# ruff: noqa: C901, PLR0911 - a fake answers each command in one match
"""A fake server for `jess install`: plain state that each command reads or changes, as the real one would."""

import json
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from jess_host.doctor.facts import Listener, PathInfo
from jess_host.install.machine import Completed, Owner

UBUNTU = 'ID=ubuntu\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\nPRETTY_NAME="Ubuntu 24.04 LTS"\n'
DIGEST = "sha256:" + "d" * 64
REPOSITORY = "ghcr.io/kahncode/jess"
UFW_ON = (
    "Status: active\nDefault: deny (incoming), allow (outgoing), deny (routed)\n\nTo  Action  From\n--  ------  ----\n"
)
IMAGE_FILES = {
    "deploy/compose.yaml": b"name: jess\n",
    "deploy/postgres/pg_hba.conf": b"local all postgres peer\n",
    "host/pyproject.toml": b'[project]\nname = "jess-host"\n',
    "pyproject.toml": b"[tool.uv.workspace]\n",
    "uv.lock": b"version = 1\n",
    ".python-version": b"3.14\n",
}
# Commands that only read: anything else changes the server
READ_ONLY = (
    ("docker", "version"), ("docker", "compose", "version"), ("docker", "image", "inspect"), ("tailscale", "status"),
    ("tailscale", "serve", "status"), ("cosign", "version"), ("ufw", "status"), ("systemctl", "is-active"), ("systemctl", "is-enabled"),
    ("dpkg-query",), ("apt-config", "dump"), ("timedatectl", "show"),
)  # fmt: skip


@dataclass
class File:
    content: bytes
    uid: int
    gid: int
    mode: int


@dataclass
class FakeMachine:
    os_release: str = UBUNTU
    arch: str = "x86_64"
    uid: int = 0
    env: dict[str, str] = field(default_factory=lambda: {"SUDO_USER": "ana", "UV": "/usr/local/bin/uv"})
    tools: set[str] = field(default_factory=lambda: {"docker", "tailscale", "cosign", "ufw"})
    docker_works: bool = True
    tailscale_state: str = "Running"
    ufw_status: str = UFW_ON
    sockets: list[Listener] = field(default_factory=list)
    security_updates: bool = True
    clock_synced: bool = True
    meminfo: str = "MemTotal: 8000000 kB\nSwapTotal: 2000000 kB\n"
    users: dict[str, tuple[int, int]] = field(default_factory=lambda: {"root": (0, 0), "ana": (1000, 1000)})
    groups: dict[str, int] = field(default_factory=lambda: {"root": 0, "ana": 1000})
    members: dict[str, list[str]] = field(default_factory=dict)
    files: dict[Path, File] = field(default_factory=dict)
    folders: dict[Path, tuple[int, int, int]] = field(default_factory=dict)
    links: dict[Path, Path] = field(default_factory=dict)
    image_present: bool = False
    parts: set[str] = field(default_factory=set)  # the other images pulled
    stack_up: bool = False
    serve: dict[str, object] = field(default_factory=dict)
    commands: list[tuple[str, ...]] = field(default_factory=list)
    writes: list[Path] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)  # what commands printed, which the installer may show

    def mutating_commands(self) -> list[tuple[str, ...]]:
        return [argv for argv in self.commands if not _read_only(argv)]

    # Machine
    def run(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        cwd: Path | None = None,
        interactive: bool = False,  # noqa: ARG002
    ) -> Completed:
        argv = tuple(argv)
        self.commands.append(argv)
        result = self._answer(argv, dict(env or {}), cwd)
        self.outputs.append(result.stdout + result.stderr)
        return result

    def which(self, name: str) -> str | None:
        return f"/usr/bin/{name}" if name in self.tools else None

    def read_text(self, path: Path) -> str | None:
        if path == Path("/etc/os-release"):
            return self.os_release
        if path == Path("/proc/meminfo"):
            return self.meminfo
        file = self.files.get(path)
        return file.content.decode() if file else None

    def path_info(self, path: Path) -> PathInfo | None:
        if path in self.folders:
            uid, gid, mode = self.folders[path]
            return PathInfo(uid, gid, 0o40000 | mode, is_dir=True)
        file = self.files.get(path)
        return PathInfo(file.uid, file.gid, 0o100000 | file.mode, is_dir=False) if file else None

    def readlink(self, path: Path) -> Path | None:
        return self.links.get(path)

    def list_files(self, folder: Path) -> list[Path]:
        return sorted(path.relative_to(folder) for path in self.files if path.is_relative_to(folder))

    def ensure_folder(self, path: Path, *, user: Owner, group: Owner, mode: int) -> None:
        self.writes.append(path)
        self.folders[path] = (*self._ids(user, group), mode)

    def write_file(self, path: Path, content: bytes, *, user: Owner, group: Owner, mode: int) -> None:
        self.writes.append(path)
        self.files[path] = File(content, *self._ids(user, group), mode)

    def create_secret(self, path: Path, value: str, *, user: Owner, group: Owner, mode: int) -> None:
        self.writes.append(path)
        content = self.files[path].content if path in self.files else value.encode()
        self.files[path] = File(content, *self._ids(user, group), mode)

    def symlink(self, target: Path, path: Path) -> None:
        self.writes.append(path)
        self.links[path] = target

    def remove(self, path: Path) -> None:
        self.writes.append(path)
        self.files.pop(path, None)

    def download(self, url: str) -> bytes:
        return f"downloaded {url}".encode()

    @contextmanager
    def private_folder(self) -> Iterator[Path]:
        folder = Path(f"/tmp/jess-install-{len(self.commands)}")  # noqa: S108 - a fake path
        yield folder
        for path in [path for path in self.files if path.is_relative_to(folder)]:
            del self.files[path]

    def user_ids(self, name: str) -> tuple[int, int] | None:
        return self.users.get(name)

    def group_id(self, name: str) -> int | None:
        return self.groups.get(name)

    def group_members(self, name: str) -> list[str]:
        return self.members.get(name, [])

    def disk_usage(self, path: Path) -> tuple[int, int]:  # noqa: ARG002
        return 80 * 1000**3, 60 * 1000**3

    def listeners(self) -> list[Listener]:
        return self.sockets

    def architecture(self) -> str:
        return self.arch

    def kernel(self) -> str:
        return "Linux"

    def effective_uid(self) -> int:
        return self.uid

    def environ(self, name: str) -> str | None:
        return self.env.get(name)

    def _ids(self, user: Owner, group: Owner) -> tuple[int, int]:
        uid = user if isinstance(user, int) else self.users[user][0]
        return uid, group if isinstance(group, int) else self.groups[group]

    def _answer(self, argv: tuple[str, ...], env: dict[str, str], cwd: Path | None) -> Completed:
        if argv[0] == "docker":
            return self._docker(argv[1:])
        if argv[0] == "tailscale":
            return self._tailscale(argv[1:])
        if argv[0] == "apparmor_parser":
            return self._load_profile(Path(argv[-1]))
        return self._system(argv, env, cwd)

    def _docker(self, args: tuple[str, ...]) -> Completed:
        if not self.docker_works:
            return Completed(1, "", "Cannot connect to the Docker daemon")
        match args:
            case ("version", *_):
                return Completed(0, "28.0.0\n")
            case ("compose", "version", *_):
                return Completed(0, "2.40.0\n")
            case ("image", "inspect", *_, image):
                return self._inspect(image)
            case ("pull", image):
                self.parts.add(image)
                self.image_present = True
            case ("create", *_):
                return Completed(0, "container-1\n")
            case ("cp", source, destination):
                name = source.split(":/app/", 1)[1]
                for relative, content in IMAGE_FILES.items():
                    if relative == name or relative.startswith(f"{name}/"):
                        self.files[Path(destination) / PurePosixPath(relative).relative_to(name)] = File(
                            content, 0, 0, 0o644
                        )
            case ("compose", *rest) if "ps" in rest:
                if not self.stack_up:
                    return Completed(0, "")
                lines = [
                    {"Service": name, "State": "running", "Health": "healthy"}
                    for name in ("postgres", "api", "worker", "secrets", "backups", "brain", "sandbox", "egress")
                ]
                return Completed(0, "\n".join(json.dumps(line) for line in lines))
            case ("compose", *rest) if "up" in rest:
                self.stack_up = True
        return Completed(0)

    def _inspect(self, image: str) -> Completed:
        if not image.startswith((f"{REPOSITORY}:", f"{REPOSITORY}@")):
            return Completed(0 if image in self.parts else 1)
        return Completed(0, json.dumps([f"{REPOSITORY}@{DIGEST}"])) if self.image_present else Completed(1)

    def _tailscale(self, args: tuple[str, ...]) -> Completed:
        match args:
            case ("status", "--json"):
                self_node = {"DNSName": "jess-host.example.ts.net.", "TailscaleIPs": ["100.64.0.7"]}
                return Completed(0, json.dumps({"BackendState": self.tailscale_state, "Self": self_node}))
            case ("up", *_):
                self.tailscale_state = "Running"
            case ("serve", "status", "--json"):
                return Completed(0, json.dumps(self.serve))
            case ("serve", "--bg", https, target):
                port = https.removeprefix("--https=")
                self.serve = {
                    "TCP": {port: {"HTTPS": True}},
                    "Web": {f"jess-host.example.ts.net:{port}": {"Handlers": {"/": {"Proxy": target}}}},
                }
        return Completed(0)

    def _load_profile(self, path: Path) -> Completed:
        if "apparmor_parser" not in self.tools:
            return Completed(127, "", "apparmor_parser: not found")
        self.files[Path("/sys/kernel/security/apparmor/profiles")] = File(
            f"{path.name} (enforce)\n".encode(), 0, 0, 0o444
        )
        return Completed(0)

    def _system(self, argv: tuple[str, ...], env: dict[str, str], cwd: Path | None) -> Completed:
        match argv:
            case ("cosign", "version"):
                return Completed(0, "GitVersion:    v3.1.7\n")
            case ("ufw", "status", "verbose"):
                return Completed(0, self.ufw_status)
            case ("systemctl", "is-active", *_):
                return Completed(3)
            case ("dpkg-query", *_):
                return Completed(0, "installed" if self.security_updates else "not-installed")
            case ("apt-config", "dump"):
                return Completed(0, f'APT::Periodic::Unattended-Upgrade "{int(self.security_updates)}";\n')
            case ("timedatectl", "show"):
                return Completed(0, f"NTP={'yes' if self.clock_synced else 'no'}\nCanNTP=yes\n")
            case ("groupadd", "--system", name):
                self.groups[name] = 990
            case ("useradd", *_, name):
                self.users[name] = (990, self.groups["jess"])
            case ("usermod", "--append", "--groups", group, user):
                self.members.setdefault(group, []).append(user)
            case ("cp", "-R", *sources, destination):
                self._copy([Path(source) for source in sources], Path(destination))
            case (_, "sync", *_) if cwd is not None:
                venv = Path(env["UV_PROJECT_ENVIRONMENT"])
                self.files[venv / "bin" / "jess"] = File(b"#!python\n", 0, 0, 0o755)
        return Completed(0)

    def _copy(self, sources: list[Path], destination: Path) -> None:
        for source in sources:
            for path in [path for path in self.files if path == source or path.is_relative_to(source)]:
                self.files[destination / source.name / path.relative_to(source)] = self.files[path]


def _read_only(argv: tuple[str, ...]) -> bool:
    if argv[:2] == ("docker", "compose") and "ps" in argv:
        return True
    return any(argv[: len(prefix)] == prefix for prefix in READ_ONLY) or argv[0].endswith("/jess")
