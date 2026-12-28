"""The real `Host`: the file system, /proc and the Docker CLI. Parsing is in pure functions, tested without either."""

import ipaddress
import json
import re
import subprocess
import urllib.error
import urllib.request
from functools import cache
from pathlib import Path
from typing import Any

from jess_host.doctor.facts import (
    ApiRoute,
    Confined,
    Container,
    FactUnavailableError,
    Listener,
    Network,
    PathInfo,
    PublishedPort,
    SendProbe,
)

_PROC_NET = (Path("/proc/net/tcp"), Path("/proc/net/tcp6"))
_LISTEN = "0A"
# Enough for a day of a quiet instance, and quick to read
_LOG_LINES = 5000
_DOCKER_TIMEOUT_SECONDS = 30
# The worker's own: refused to the process it starts, that proves something
_SECRETS_IT_COULD_READ = ("/run/secrets/db_app_password", "/run/secrets/secrets_token")
_BLOCK, _LONGEST_CREDENTIAL = 1024 * 1024, 4096
_HTTP_TIMEOUT_SECONDS = 10


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:  # noqa: ANN401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class SystemHost:
    def path_info(self, path: Path) -> PathInfo | None:
        try:
            info = path.stat()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise FactUnavailableError(str(error)) from error
        return PathInfo(
            uid=info.st_uid, gid=info.st_gid, mode=info.st_mode, is_dir=path.is_dir(), is_link=path.is_symlink()
        )

    def read_text(self, path: Path) -> str | None:
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except UnicodeDecodeError as error:
            msg = f"{path} isn't text"  # never what it holds: it may be a damaged key
            raise FactUnavailableError(msg) from error
        except OSError as error:
            raise FactUnavailableError(str(error)) from error

    def list_files(self, folder: Path) -> list[Path]:
        try:
            return sorted(path for path in folder.iterdir() if path.is_file())
        except FileNotFoundError:
            return []
        except OSError as error:
            raise FactUnavailableError(str(error)) from error

    def texts_with(self, path: Path, pattern: re.Pattern[bytes]) -> list[Path]:
        try:
            files = [path] if path.is_file() else _files_under(path)
            return [file for file in files if file.is_file() and not file.is_symlink() and _text_has(file, pattern)]
        except OSError as error:
            raise FactUnavailableError(str(error)) from error

    @cache  # noqa: B019 - one host per run
    def listeners(self) -> list[Listener]:
        programs = _socket_programs()
        found: list[Listener] = []
        for table in _PROC_NET:
            text = self.read_text(table)
            if text is None:
                continue
            found.extend(Listener(address, port, programs.get(inode)) for address, port, inode in parse_proc_net(text))
        return found

    @cache  # noqa: B019 - one host per run
    def containers(self, project: str) -> list[Container]:
        ids = _docker("ps", "--all", "--quiet", "--filter", f"label=com.docker.compose.project={project}").split()
        if not ids:
            return []
        return parse_inspect(json.loads(_docker("inspect", *ids)))

    def network(self, name: str) -> Network:
        return parse_network(json.loads(_docker("network", "inspect", name)))

    def logs(self, container: str) -> str:
        return _docker("logs", "--tail", str(_LOG_LINES), container, with_errors=True)

    def api_routes(self, container: str) -> list[ApiRoute]:
        return parse_routes(_docker("exec", container, "python", "-m", "jess", "routes"))

    def write_rules(self, container: str) -> dict[str, bool]:
        return parse_rules(_docker("exec", container, "python", "-m", "jess", "secrets", "write-rules"))

    def mail_rules(self, container: str) -> dict[str, bool]:
        return parse_rules(_docker("exec", container, "python", "-m", "jess", "secrets", "mail-rules"))

    def egress_rules(self, container: str) -> dict[str, bool]:
        return parse_rules(_docker("exec", container, "python", "-m", "jess", "secrets", "egress-rules"))

    def push_rules(self, container: str) -> dict[str, bool]:
        return parse_rules(_docker("exec", container, "python", "-m", "jess", "secrets", "push-rules"))

    def send_probes(self, container: str) -> list[SendProbe]:
        return parse_send_probes(_docker("exec", container, "python", "-m", "jess", "send-probe"))

    def confined(self, container: str) -> Confined:
        command = ("exec", container, "python", "-m", "jess", "confined", *_SECRETS_IT_COULD_READ)
        # It exits 1 when something got through, and says what
        return parse_confined(_docker(*command, answers_on_failure=True))

    def http_status(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> int:
        request = urllib.request.Request(url, data=body, headers=headers, method=method)  # noqa: S310 - our own URL
        try:
            with _OPENER.open(request, timeout=_HTTP_TIMEOUT_SECONDS) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code
        except (urllib.error.URLError, OSError) as error:
            msg = f"the API didn't answer {method} {url}: {error}"
            raise FactUnavailableError(msg) from error


def _files_under(folder: Path) -> list[Path]:
    def stop(error: OSError) -> None:
        if not isinstance(error, FileNotFoundError):  # gone since
            raise error

    return sorted(inside / name for inside, _, names in folder.walk(on_error=stop) for name in names)


def _text_has(file: Path, pattern: re.Pattern[bytes]) -> bool:
    """A file with a NUL near its start isn't text: a picture, a recording or an archive, as long as it may be."""
    try:
        with file.open("rb") as content:
            block = content.read(_BLOCK)
            if b"\0" in block:
                return False
            while block:
                if pattern.search(block):
                    return True
                following = content.read(_BLOCK)
                # A match may lie across two blocks
                block = block[-_LONGEST_CREDENTIAL:] + following if following else b""
    except FileNotFoundError:
        pass
    return False


def parse_routes(text: str) -> list[ApiRoute]:
    """The routes `python -m jess routes` prints, as JSON on its last line."""
    lines = text.strip().splitlines()
    try:
        return [ApiRoute(item["method"], item["path"], bool(item["public"])) for item in json.loads(lines[-1])]
    except (IndexError, ValueError, KeyError, TypeError) as error:
        msg = "the API didn't list its routes"
        raise FactUnavailableError(msg) from error


def parse_rules(text: str) -> dict[str, bool]:
    """What `python -m jess secrets write-rules`, `mail-rules`, `egress-rules` or `push-rules` prints, as JSON on its last line. No rule at all is no answer."""
    try:
        rules = {str(name): holds is True for name, holds in json.loads(text.strip().splitlines()[-1]).items()}
    except IndexError, ValueError, AttributeError:
        rules = {}
    if not rules:
        msg = "the secrets container didn't say which of its rules hold"
        raise FactUnavailableError(msg)
    return rules


def parse_send_probes(text: str) -> list[SendProbe]:
    """What `python -m jess send-probe` prints, as JSON on its last line."""
    try:
        found = json.loads(text.strip().splitlines()[-1])
        return [SendProbe(str(each["account"]), each["chosen"] is True, str(each["can_send"])) for each in found]
    except (IndexError, ValueError, KeyError, TypeError) as error:
        msg = "the API didn't say whether a mailbox could send"
        raise FactUnavailableError(msg) from error


def parse_confined(text: str) -> Confined:
    """What `python -m jess confined` prints, as JSON on its last line."""
    try:
        found = json.loads(text.strip().splitlines()[-1])
        return Confined(tuple(map(str, found["through"])), tuple(map(str, found["environment"])))
    except (IndexError, ValueError, KeyError, TypeError) as error:
        msg = "the worker didn't say what the process that reads files could do"
        raise FactUnavailableError(msg) from error


def parse_proc_net(text: str) -> list[tuple[str, int, str]]:
    """The listening sockets of /proc/net/tcp or tcp6, as (address, port, socket inode)."""
    sockets: list[tuple[str, int, str]] = []
    for line in text.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 10 or fields[3] != _LISTEN:  # noqa: PLR2004 - the table's columns
            continue
        address_hex, port_hex = fields[1].split(":")
        sockets.append((_decode_address(address_hex), int(port_hex, 16), fields[9]))
    return sockets


def _decode_address(address_hex: str) -> str:
    # The kernel writes each 32-bit word of the address in the host's byte order: little-endian on Jess's servers
    raw = bytes.fromhex(address_hex)
    words = b"".join(raw[i : i + 4][::-1] for i in range(0, len(raw), 4))
    return str(ipaddress.ip_address(words))


def parse_inspect(inspected: list[dict[str, Any]]) -> list[Container]:
    """Containers from the output of `docker inspect`."""
    containers: list[Container] = []
    for item in inspected:
        environment = dict(entry.partition("=")[::2] for entry in item.get("Config", {}).get("Env") or [])
        ports = tuple(
            PublishedPort(binding.get("HostIp", ""), int(binding["HostPort"]), container_port)
            for container_port, bindings in (item.get("NetworkSettings", {}).get("Ports") or {}).items()
            for binding in bindings or []
        )
        # A volume is Docker's own: Jess keeps none of its files in one
        binds = [each for each in item.get("Mounts") or [] if each.get("Type") == "bind"]
        mounts = tuple(Path(each["Source"]) for each in binds)
        # Writable unless Docker says it isn't
        writable = tuple(Path(each["Source"]) for each in binds if each.get("RW", True))
        networks = tuple(item.get("NetworkSettings", {}).get("Networks") or {})
        containers.append(Container(item["Name"].lstrip("/"), environment, ports, mounts, writable, networks))
    return containers


def parse_network(inspected: list[dict[str, Any]]) -> Network:
    """A network from the output of `docker network inspect`."""
    try:
        [found] = inspected
        on_it = tuple(sorted(each["Name"] for each in (found.get("Containers") or {}).values()))
        return Network(found["Internal"] is True, on_it)
    except (ValueError, KeyError, AttributeError) as error:
        msg = "Docker didn't say what the network is"
        raise FactUnavailableError(msg) from error


def _socket_programs() -> dict[str, str]:
    """Socket inode → program name, for the processes this user may look into. The rest stay unnamed."""
    programs: dict[str, str] = {}
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            name = (process / "comm").read_text(encoding="utf-8").strip()
            for fd in (process / "fd").iterdir():
                target = str(fd.readlink())
                if target.startswith("socket:["):
                    programs[target[8:-1]] = name
        except OSError:
            continue
    return programs


def _docker(*args: str, with_errors: bool = False, answers_on_failure: bool = False) -> str:
    """
    The command's output. `with_errors`: and its standard error, where `docker logs` puts a container's.

    `answers_on_failure`: what it printed counts when it failed too, if it printed anything.
    """
    try:
        completed = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            ["docker", *args],  # noqa: S607 - docker is found on PATH, as the updater finds it
            capture_output=True,
            text=True,
            timeout=_DOCKER_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as error:
        msg = "docker isn't installed, or isn't on PATH"
        raise FactUnavailableError(msg) from error
    except subprocess.TimeoutExpired as error:
        msg = f"`docker {args[0]}` didn't answer within {_DOCKER_TIMEOUT_SECONDS} seconds"
        raise FactUnavailableError(msg) from error
    if completed.returncode != 0 and not (answers_on_failure and completed.stdout.strip()):
        msg = f"`docker {args[0]}` failed: {completed.stderr.strip()}"
        raise FactUnavailableError(msg)
    return completed.stdout + (completed.stderr if with_errors else "")
