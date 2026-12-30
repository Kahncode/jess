"""
Stand-ins for the programs deploy/home-exit/start.sh runs, for tests: `tailscaled`, `tailscale` and busybox's `nc`.

Put `bin/` first in the PATH and run the shipped script. The standard library alone, so any image with Python runs them.
What they do was compared with Tailscale 1.104.7's.

The daemon keeps its state in `--statedir`, answers `tailscale` on `--socket`, and forwards for real: once a computer is
chosen, allowed and on, from "home"; without one, from the server itself, as Tailscale does. From home, a request in
clear gets the header `X-Went-Out-By: home`, and one to this machine comes from the address 127.0.0.2.

The tailnet is a folder, `$FAKE_TAILNET` (default /tmp/tailnet):
- `door-<pid>`: there while that `nc` listens. Written by it.
- `forwarded`: a line of JSON for each request, {"by": "home" | "server", "to": "host:port"}. Written by the daemon.
- `tailnet.json`: written by the test when it wants another tailnet than the one below, at any time.

Keys: `tskey-auth-tagged-…` joins as tag:jess-exit, `tskey-auth-untagged-…` without a tag, any other is refused.
"""

import json
import os
import select
import signal
import socket
import socketserver
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

HOME, SERVER, OWN = "100.64.0.1", "100.64.0.2", "100.64.0.3"
TAILNET: dict[str, Any] = {
    # "wide": Tailscale's default rule, which lets the device reach the others. "narrow": the one the guide gives
    "rule": "narrow",
    # Whether the computer at home answers. Tailscale goes on calling it online
    "computer_on": True,
    # Whether it is allowed to be an exit node
    "allowed": True,
    # Jess's own name in the tailnet
    "server": "jess.tail.example",
    # What names lead to, at home. The others are resolved here
    "hosts": {},
    # Whether it can log out. Never seen of Tailscale: start.sh has a way for it
    "lets_go": True,
    # How long a request that gets no answer waits
    "patience": 30,
    # How many seconds `nc` takes before it listens
    "door_takes": 0,
}
FOLDER = Path(os.environ.get("FAKE_TAILNET", "/tmp/tailnet"))  # noqa: S108 - in a container of its own
_ESTABLISHED = b"HTTP/1.1 200 Connection established\r\n\r\n"
_TLS_ONLY = b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


def tailnet() -> dict[str, Any]:
    try:
        return TAILNET | json.loads((FOLDER / "tailnet.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return TAILNET


class Daemon:
    def __init__(self, folder: Path) -> None:
        self._file = folder / "tailscaled.state"
        self._lock = threading.Lock()
        self.joined, self.tags, self.chosen = False, [], None
        if self._file.exists():
            self.joined, self.tags, self.chosen = json.loads(self._file.read_text(encoding="utf-8"))

    def answer(self, command: str, options: dict[str, str], rest: list[str]) -> tuple[int, str]:
        with self._lock:
            code, said = getattr(self, f"_{command}")(options, rest)
            self._file.write_text(json.dumps([self.joined, self.tags, self.chosen]), encoding="utf-8")
        return code, said

    def by_home(self) -> bool:
        return self.joined and self.chosen == HOME and tailnet()["allowed"]

    def _up(self, options: dict[str, str], _rest: list[str]) -> tuple[int, str]:
        assert "--shields-up" in options, "the device could be called"
        key = Path(options["--auth-key"].removeprefix("file:")).read_text(encoding="utf-8").strip()
        if not key.startswith(("tskey-auth-tagged-", "tskey-auth-untagged-")):
            return 1, f"backend error: invalid key: {key}"
        if self.joined:
            # As Tailscale does without --force-reauth
            return 0, ""
        self.joined, self.tags = True, ["tag:jess-exit"] if "-tagged-" in key else []
        return 0, ""

    def _logout(self, _options: dict[str, str], _rest: list[str]) -> tuple[int, str]:
        if not tailnet()["lets_go"]:
            return 1, "no answer"
        self.joined, self.tags, self.chosen = False, [], None
        return 0, ""

    def _set(self, options: dict[str, str], _rest: list[str]) -> tuple[int, str]:
        if options["--exit-node"] != HOME:
            return 1, "no node found in netmap with that address"
        self.chosen = HOME
        return 0, ""

    def _ping(self, _options: dict[str, str], rest: list[str]) -> tuple[int, str]:
        on = self.joined and rest == [HOME] and tailnet()["computer_on"]
        return (0, "pong from home-pc") if on else (1, "no reply")

    def _status(self, _options: dict[str, str], _rest: list[str]) -> tuple[int, str]:
        own = _device("jess-exit", "jess-exit.tail.example", OWN) | ({"Tags": self.tags} if self.tags else {})
        said: dict[str, Any] = {"BackendState": "Running" if self.joined else "NeedsLogin", "Self": own, "Peer": None}
        if self.joined:
            said["Peer"] = {f"nodekey:{each['HostName']}": each for each in self._peers()}
        if self.chosen:
            said["ExitNodeStatus"] = {"ID": "1", "Online": True, "TailscaleIPs": [f"{HOME}/32", "fd7a::1/128"]}
        # Indented and in this order, as start.sh reads it
        return 0, json.dumps(said, indent=2)

    def _peers(self) -> list[dict[str, Any]]:
        now = tailnet()
        home = _device("home-pc", "home-pc.tail.example", HOME, used=self.chosen == HOME, offers=now["allowed"])
        # A device that may not be reached isn't shown
        return [home, *([_device("server", now["server"], SERVER)] if now["rule"] == "wide" else [])]


def _device(host: str, domain: str, address: str, *, used: bool = False, offers: bool = False) -> dict[str, Any]:
    addresses = [address, "fd7a::1"]
    return {"HostName": host, "DNSName": f"{domain}.", "TailscaleIPs": addresses, "Online": True} | {
        "ExitNode": used,
        "ExitNodeOption": offers,
    }


class _Asked(socketserver.StreamRequestHandler):
    """`tailscale`, calling the daemon: a line of JSON each way."""

    def handle(self) -> None:
        self.wfile.write(json.dumps(DAEMON[0].answer(*json.loads(self.rfile.readline()))).encode())


class _Forwarding(socketserver.StreamRequestHandler):
    """The proxy: CONNECT, and a request in clear with its whole address."""

    rbufsize = 0

    def handle(self) -> None:
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            if not (read := self.rfile.read(1)):
                return
            head += read
        method, address, _ = head.split(b"\r\n", 1)[0].decode().split(" ")
        tunnel = method == "CONNECT"
        target, _, path = address.removeprefix("http://").partition("/")
        host, _, port = target.partition(":")
        by_home, now = DAEMON[0].by_home(), tailnet()
        _record("home" if by_home else "server", f"{host}:{port or 80}")
        if by_home and (not now["computer_on"] or (host in {HOME, SERVER} and now["rule"] == "narrow")):
            select.select([self.connection], [], [], now["patience"])
            return
        if by_home and host in {HOME, SERVER}:
            self.wfile.write(_ESTABLISHED if tunnel else _TLS_ONLY)
            return
        with _connected(now["hosts"].get(host, host), int(port or 80), by_home=by_home) as to:
            if tunnel:
                self.wfile.write(_ESTABLISHED)
            else:
                first, rest = head.replace(address.encode(), f"/{path}".encode(), 1).split(b"\r\n", 1)
                mark = b"X-Went-Out-By: home\r\n" if by_home else b""
                to.sendall(first + b"\r\n" + mark + b"Connection: close\r\n" + rest)
            relay(self.connection.fileno(), self.connection.fileno(), to, _from_home if by_home else None)


def _from_home() -> bool:
    """Whether the computer still passes on what an open connection sends: the proxies keep some for the next request."""
    return DAEMON[0].by_home() and tailnet()["computer_on"]


def _connected(host: str, port: int, *, by_home: bool) -> socket.socket:
    address = socket.gethostbyname(host)
    from_home = ("127.0.0.2", 0) if by_home and address.startswith("127.") else None
    return socket.create_connection((address, port), timeout=10, source_address=from_home)


def _record(by: str, to: str) -> None:
    with (FOLDER / "forwarded").open("a", encoding="utf-8") as file:
        file.write(json.dumps({"by": by, "to": to}) + "\n")


def relay(come: int, go: int, to: socket.socket, passes: Callable[[], bool] | None = None) -> None:
    """Both ways, until the other end closes. What comes once nothing `passes` gets no answer."""
    listened = [come, to.fileno()]
    while True:
        ready, _, _ = select.select(listened, [], [])
        if passes and not passes():
            time.sleep(tailnet()["patience"])
            return
        if to.fileno() in ready:
            if not (content := to.recv(65536)):
                return
            while content:
                content = content[os.write(go, content) :]
        if come in ready:
            if content := os.read(come, 65536):
                to.sendall(content)
            else:
                listened.remove(come)
                to.shutdown(socket.SHUT_WR)


class _Local(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


class _Proxy(socketserver.ThreadingTCPServer):
    daemon_threads = allow_reuse_address = True

    def handle_error(self, request: object, client_address: object) -> None:
        """A connection that was cut is no news."""


# The one that runs in this process
DAEMON: list[Daemon] = []


def tailscaled(options: dict[str, str], _rest: list[str]) -> int:
    FOLDER.mkdir(parents=True, exist_ok=True)
    DAEMON.append(Daemon(Path(options["--statedir"])))
    host, _, port = options["--outbound-http-proxy-listen"].rpartition(":")
    Path(options["--socket"]).unlink(missing_ok=True)
    with _Proxy((host, int(port)), _Forwarding) as proxy, _Local(options["--socket"], _Asked) as local:
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        local.serve_forever()
    return 0


def tailscale(options: dict[str, str], rest: list[str]) -> int:
    with socket.socket(socket.AF_UNIX) as to:
        try:
            to.connect(options["--socket"])
        except OSError:
            sys.stderr.write("failed to connect to local tailscaled; it doesn't appear to be running\n")
            return 1
        to.sendall(json.dumps([rest[0], options, rest[1:]]).encode() + b"\n")
        code, said = json.loads(to.makefile().read())
    (sys.stderr if code else sys.stdout).write(f"{said}\n")
    return code


def nc(given: list[str]) -> int:
    """`nc -lk -p PORT -s ADDRESS -e PROGRAM…`, `nc -z HOST PORT`, and `nc HOST PORT` between its input and output."""
    if given[0] == "-z":
        with socket.socket() as to:
            return 1 if to.connect_ex((given[1], int(given[2]))) else 0
    if given[0] != "-lk":
        with socket.create_connection((given[0], int(given[1]))) as to:
            relay(0, 1, to)
        return 0
    port, address, program = int(given[2]), given[4], given[6:]

    class Run(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            for each in (0, 1, 2):
                os.dup2(self.request.fileno(), each)
            os.execvp(program[0], program)  # noqa: S606 - as nc does

    class Listener(socketserver.ForkingTCPServer):
        allow_reuse_address = True
        # What is open stays open without it, as with nc
        block_on_close = False

    door = FOLDER / f"door-{os.getpid()}"
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    time.sleep(tailnet()["door_takes"])
    try:
        with Listener((address, port), Run) as listener:
            door.touch()
            listener.serve_forever()
    finally:
        # Once it is closed
        door.unlink(missing_ok=True)
    return 0


def main(program: str, given: list[str]) -> int:
    if program == "nc":
        return nc(given)
    options = {name: value for name, _, value in (each.partition("=") for each in given) if name.startswith("--")}
    rest = [each for each in given if not each.startswith("--")]
    return {"tailscaled": tailscaled, "tailscale": tailscale}[program](options, rest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
