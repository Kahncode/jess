"""The facts the checks read, and the `Host` that gathers them. Only `system.py` talks to Docker and the system."""

import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

# Tailscale's address ranges: a listener there is reachable from the tailnet only
_TAILNET = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))


class FactUnavailableError(Exception):
    """A fact could not be read: the check that needs it fails, saying why (fail closed)."""


class FactTimedOutError(FactUnavailableError):
    """A fact didn't come in time, as on a busy machine: the check that needs it is made again later in the run."""


@dataclass(frozen=True)
class PathInfo:
    uid: int
    gid: int
    mode: int  # st_mode: the type bits and the permission bits
    is_dir: bool
    is_link: bool = False  # the path is a symlink: the rest describes what it points to


@dataclass(frozen=True)
class Listener:
    """A TCP socket listening on the host."""

    address: str  # "0.0.0.0", "::", "127.0.0.1"…
    port: int
    program: str | None = None  # the listening program's name, when the host lets us read it


@dataclass(frozen=True)
class PublishedPort:
    """A container port published on the host."""

    host_ip: str  # "" means all interfaces, as Docker reports it
    host_port: int
    container_port: str  # "8080/tcp"


@dataclass(frozen=True)
class Container:
    name: str
    environment: dict[str, str] = field(default_factory=dict)
    ports: tuple[PublishedPort, ...] = ()
    mounts: tuple[Path, ...] = ()  # the host's files and folders mounted in it
    writable: tuple[Path, ...] = ()  # and those of them it can write
    networks: tuple[str, ...] = ()  # the Docker networks it is on
    volumes: tuple[str, ...] = ()  # Docker's own volumes mounted in it, by name


@dataclass(frozen=True)
class Network:
    """A Docker network."""

    internal: bool  # no way out of the host
    containers: tuple[str, ...]  # those running on it, Jess's or not


@dataclass(frozen=True)
class SendProbe:
    """What `python -m jess send-probe` found of one mailbox."""

    account: str  # "Google, personal account"
    chosen: bool  # you let it send
    can_send: str  # "yes", "no" or "not_verified"


@dataclass(frozen=True)
class Confined:
    """What `python -m jess confined` found of the process that reads the files you add."""

    through: tuple[str, ...]  # what it could do or open: nothing, when it is closed in
    environment: tuple[str, ...]  # the names in its environment


@dataclass(frozen=True)
class ApiRoute:
    """A route of Jess's API under /api, as the app lists it (`python -m jess routes`)."""

    method: str
    path: str  # "/api/spaces/{space_id}"
    public: bool  # declared open without a session


class Host(Protocol):
    """What the checks read. Each method raises `FactUnavailableError` when it can't answer."""

    def path_info(self, path: Path) -> PathInfo | None:
        """The owner, group and mode of a path, or None if it doesn't exist."""
        ...

    def read_text(self, path: Path) -> str | None:
        """A file's content, or None if it doesn't exist."""
        ...

    def list_files(self, folder: Path) -> list[Path]:
        """The files of a folder, or an empty list if it doesn't exist."""
        ...

    def texts_with(self, path: Path, pattern: re.Pattern[bytes]) -> list[Path]:
        """The text files of a folder and those in it, or the file itself, that hold the pattern."""
        ...

    def listeners(self) -> list[Listener]: ...

    def containers(self, project: str) -> list[Container]:
        """The containers of a Compose project, running or not."""
        ...

    def network(self, name: str) -> Network: ...

    def logs(self, container: str) -> str:
        """The last lines a container logged."""
        ...

    def api_routes(self, container: str) -> list[ApiRoute]:
        """The API's routes under /api, from the app in this container."""
        ...

    def write_rules(self, container: str) -> dict[str, bool]:
        """Whether each of the broker's rules for writing to your calendars holds, from the app in this container."""
        ...

    def mail_rules(self, container: str) -> dict[str, bool]:
        """Whether each of the broker's rules for your mailboxes holds, from the app in this container."""
        ...

    def drive_rules(self, container: str) -> dict[str, bool]:
        """Whether each of the broker's rules for your files in Drive holds, from the app in this container."""
        ...

    def egress_rules(self, container: str) -> dict[str, bool]:
        """Whether `secrets` refuses each way out of the sandbox it must, from the app in this container."""
        ...

    def push_rules(self, container: str) -> dict[str, bool]:
        """Whether `secrets` keeps the notifications' key and where they go as it must, from the app in this container."""
        ...

    def send_probes(self, container: str) -> list[SendProbe]:
        """Whether each mailbox's sign-in could send mail, from the app in this container. Nothing is sent."""
        ...

    def sandbox_settings(self, container: str) -> dict[str, str | None]:
        """Each setting the sandbox needs, tried in its container, with what is wrong with it."""
        ...

    def sandbox_rules(self, container: str) -> dict[str, bool]:
        """Whether each rule that keeps a run apart holds, tried by runs the app in this container starts."""
        ...

    def home_rules(self, container: str) -> dict[str, bool]:
        """Whether what must stay out of reach through your home computer does. Empty while pages don't go that way."""
        ...

    def confined(self, container: str) -> Confined:
        """What the process that reads files could do, tried from the app in this container."""
        ...

    def http_status(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> int:
        """The status a request gets, without following a redirect."""
        ...


@dataclass(frozen=True)
class Context:
    root: Path  # the instance's root folder, /srv/jess on a server (tech §1.13)
    project: str  # the Compose project's name
    host: Host

    @property
    def config(self) -> Path:
        return self.root / "config"

    def env_file(self) -> dict[str, str]:
        """The `KEY=value` lines of config/.env, which the installer writes."""
        text = self.host.read_text(self.config / ".env")
        if text is None:
            msg = f"{self.config / '.env'} is missing: the installer writes it"
            raise FactUnavailableError(msg)
        return parse_env_file(text)

    def jess_ids(self) -> tuple[int, int]:
        """The `jess` user's UID and GID, from config/.env."""
        env = self.env_file()
        try:
            return int(env["JESS_UID"]), int(env["JESS_GID"])
        except (KeyError, ValueError) as error:
            msg = f"{self.config / '.env'} has no valid JESS_UID and JESS_GID"
            raise FactUnavailableError(msg) from error

    def jess_containers(self) -> list[Container]:
        """Jess's containers. None at all means Jess isn't running, so what they expose can't be checked."""
        containers = self.host.containers(self.project)
        if not containers:
            msg = f"no container of the Compose project {self.project!r} exists: start Jess first"
            raise FactUnavailableError(msg)
        return containers

    def container_of(self, service: str) -> str:
        """The name of the container of a service that runs for good."""
        found = (each.name for each in self.jess_containers() if re.search(rf"[-_]{service}[-_]\d+$", each.name))
        if (name := next(found, None)) is None:
            msg = f"Jess's {service} container isn't there: start Jess first"
            raise FactUnavailableError(msg)
        return name


def parse_env_file(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def is_loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False  # "" or "*": all interfaces


def is_tailnet(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in _TAILNET)
